#!/usr/bin/env python3
"""把已校验的小米四渠道快照发布成共享双栏 JD 阅读器（reports/<date>/xiaomi-jd/）。

用法：python3 scripts/build_xiaomi_jd.py [--date 2026-12-26]
阅读器模板复用 scripts/bytedance_pages/（与字节/快手/百度/阿里同一套）。
"""

import argparse
import json
from pathlib import Path

from build_kuaishou_report import ROOT
from build_xiaomi_report import DEFAULT_DATE, derive_education, derive_experience, load_distinct

READER = ROOT / "scripts" / "bytedance_pages"
SHARD_SIZE = 100
SOURCE_NAME = "小米招聘官网（飞书招聘托管）"

READER_THEME = (
    '<link rel="stylesheet" href="site.css">\n'
    '<style>:root{--bg:#fff8f3;--ink:#221a13;--muted:#8a7466;--line:#f4e5d8;'
    '--accent:#f05a00;--tint:#fff0e6;}'
    '.hero{border-color:#ffd2b3;background:linear-gradient(140deg,#fff0e6 0%,#fff9f4 60%,#ffe8d8 100%);}'
    ':focus-visible{outline-color:#ff6900;}'
    '.job-card[aria-current="true"],.job-card:hover{color:#c2410c;}</style>'
)


def write_json(path, content):
    path.write_text(json.dumps(content, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def build(date_value):
    report_dir = ROOT / "reports" / date_value / "xiaomi-jd"
    groups, raw_counts, items, gate = load_distinct()

    rows, bodies = [], {}
    skipped = []
    seen_keys = set()
    cohort_counts = {name: 0 for name in groups}

    for cohort, record in items:
        title = (record.get("title") or "").strip()
        description = (record.get("description") or "").strip()
        requirements = (record.get("requirements") or "").strip()
        url = record.get("url") or ""
        post_id = record.get("postId") or record.get("id") or ""
        key = f"xm-{record.get('id') or post_id}"

        if not title or not url or not post_id:
            skipped.append((cohort, title or post_id or url, "缺少标题/链接/id"))
            continue
        if not description or not requirements:
            skipped.append((cohort, title, "缺少完整正文"))
            continue
        if key in seen_keys:
            skipped.append((cohort, title, "阅读器键冲突"))
            continue
        seen_keys.add(key)

        cities = list(record.get("cities") or [])
        date_text = record.get("publishTime") or ""
        department = (record.get("department") or "").strip() or "官网未标注部门"
        edu = derive_education(requirements) or derive_education(description)
        exp = derive_experience(requirements) or derive_experience(description)
        details = " · ".join(filter(None, [edu, exp]))
        public_id = record.get("code") or post_id

        part = len(rows) // SHARD_SIZE + 1
        rows.append([
            key, title, department, "",
            cohort, cities, date_text, part, public_id,
        ])
        bodies.setdefault(part, {})[key] = [
            description, requirements, details, SOURCE_NAME, url,
        ]
        cohort_counts[cohort] += 1

    directory = report_dir / "data"
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.glob("jd-*.json"):
        old.unlink()
    for part, shard in bodies.items():
        write_json(directory / f"jd-{part:03d}.json", shard)

    by_cohort = " · ".join(f"{name} {count:,} 条" for name, count in cohort_counts.items() if count)
    raw_note = " · ".join(f"{name}原始 {count:,}" for name, count in raw_counts.items())
    skip_note = f" 另跳过 {len(skipped)} 条正文不完整或测试职位。" if skipped else ""
    write_json(directory / "index.json", {
        "snapshot": date_value,
        "count": len(rows),
        "rows": rows,
        "dateLabel": "官网发布日期",
        "scopeNote": (
            f"快照日期 {date_value} · 四渠道接口共 {sum(raw_counts.values()):,} 条原始记录（{raw_note}），"
            f"按官网职位 id 去重并将顶尖人才（校招子集 {gate['top_subset_size']} 条）归组后发布 {len(rows):,} 条。"
            "列表接口已包含完整岗位职责与任职要求；招聘渠道分为社招、校招、实习、顶尖人才。"
            + skip_note
        ),
    })

    template = (READER / "index.html").read_text(encoding="utf-8")
    replacements = {
        "来源为字节跳动社招官网快照。发布日期为空表示采集源未显示该字段。分析方向是本专题归类，官网类别单独保留。":
            "来源为小米招聘官网快照（ego lite 浏览器内同源只读采集，匿名访问，未导出登录态），岗位详情由飞书招聘托管。"
            "日期取官网 publishTime；招聘渠道是本专题归类（顶尖人才为校招子集），一级部门沿用官网字段。",
        '<link rel="stylesheet" href="site.css">': READER_THEME,
        "字节跳动社招": "小米招聘",
        "__SNAPSHOT__": date_value,
        "__JD_COUNT__": f"{len(rows):,}",
        'href="../字节岗位需求与门槛.html">岗位需求与门槛分析':
            'href="../小米招聘专题.html">小米招聘专题',
        "搜索职位、方向或职位 ID": "搜索职位、部门、渠道或职位 ID",
        "例如：推理、客户端、7719456259843475717": "例如：大模型、座舱、A121431",
        '<label>职位类别<select id="category"><option value="">全部类别</option></select></label>':
            '<label>一级部门<select id="category"><option value="">全部部门</option></select></label>',
        '<label>分析方向<select id="direction"><option value="">全部方向</option></select></label>':
            '<label>招聘渠道<select id="direction"><option value="">全部渠道</option></select></label>',
    }
    for original, replacement in replacements.items():
        if original not in template:
            raise ValueError(f"共享模板缺少预期文本：{original[:60]}")
        template = template.replace(original, replacement)
    if "__SNAPSHOT__" in template or "__JD_COUNT__" in template:
        raise ValueError("模板占位符未被完全替换")

    (report_dir / "index.html").write_text(template, encoding="utf-8")
    for name in ("reader.js", "site.css"):
        (report_dir / name).write_bytes((READER / name).read_bytes())

    print(f"{len(rows):,} 条完整 JD · {by_cohort} · {len(bodies)} 个正文分片 · 跳过 {len(skipped)}")
    for item in skipped[:10]:
        print("  SKIP", item)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=DEFAULT_DATE)
    args = parser.parse_args()
    build(args.date)


if __name__ == "__main__":
    main()
