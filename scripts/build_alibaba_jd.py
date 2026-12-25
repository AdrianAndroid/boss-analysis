#!/usr/bin/env python3
"""把已校验的阿里巴巴四渠道快照发布成共享双栏 JD 阅读器（reports/<date>/alibaba-jd/）。"""

import json
from pathlib import Path

from build_kuaishou_report import ROOT, read_json

SNAPSHOT = "2026-12-25"
READER = ROOT / "scripts" / "bytedance_pages"
REPORT = ROOT / "reports" / SNAPSHOT / "alibaba-jd"
SHARD_SIZE = 100

# checkpoint 目录、阅读器渠道名、渠道键。
SOURCES = (
    ("alibaba-social", "社招", "social"),
    ("alibaba-campus-graduate", "2027应届", "campus-graduate"),
    ("alibaba-intern-daily", "日常实习", "intern-daily"),
    ("alibaba-intern-research", "研究型实习", "intern-research"),
)

READER_THEME = (
    '<link rel="stylesheet" href="site.css">\n'
    '<style>:root{--bg:#fdf8f4;--ink:#241a14;--muted:#8a7466;--line:#f0e2d6;'
    '--accent:#e25600;--tint:#fff0e6;}'
    '.hero{border-color:#ffd2b3;background:linear-gradient(140deg,#fff0e6 0%,#fff8f2 60%,#ffe9d9 100%);}'
    ':focus-visible{outline-color:#ff6a00;}'
    '.job-card[aria-current="true"],.job-card:hover{color:#c2410c;}</style>'
)


def write_json(path, content):
    path.write_text(json.dumps(content, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def build():
    rows, bodies = [], {}
    pages = 0
    channel_counts = {}
    skipped = []

    for dirname, cohort, channel in SOURCES:
        snapshot = read_json(ROOT / "data" / dirname / "checkpoint.json")
        coverage = snapshot["coverage"]
        records = snapshot["records"]
        if not coverage.get("complete"):
            raise ValueError(f"快照尚未采集完成：{dirname}（{coverage.get('status')}）")
        if len({record["url"] for record in records}) != len(records) or len(records) != coverage["unique_jds"]:
            raise ValueError(f"快照数量或去重校验失败：{dirname}")
        pages += coverage.get("pages_processed", 0)
        kept = 0

        for record in records:
            title = (record.get("title") or "").strip()
            description = (record.get("description") or "").strip()
            requirements = (record.get("requirements") or "").strip()
            url = record.get("url") or ""
            post_id = record.get("postId") or ""
            if not title or not url or not post_id:
                skipped.append((channel, title or post_id or url, "缺少标题/链接/id"))
                continue
            if not description or not requirements:
                skipped.append((channel, title, "缺少完整正文"))
                continue
            if "测试职位" in title or "勿投" in title:
                skipped.append((channel, title, "官网测试职位"))
                continue

            fields = record.get("fields") or {}
            cities = sorted(fields.get("workLocations") or [])
            date_value = fields.get("publishDate") or fields.get("modifyDate") or ""
            details = " · ".join(filter(None, [
                fields.get("degree") or "",
                fields.get("experience") or "",
                "/".join(fields.get("tags") or []),
            ]))
            public_id = record.get("code") or post_id

            key = f"{channel}-{post_id}"
            part = len(rows) // SHARD_SIZE + 1
            rows.append([
                key, title, (fields.get("categories") or ["官网未分类"])[0], "",
                cohort, cities, date_value, part, public_id,
            ])
            bodies.setdefault(part, {})[key] = [
                description, requirements, details, "阿里巴巴招聘官网", url,
            ]
            kept += 1
        channel_counts[cohort] = kept

    directory = REPORT / "data"
    directory.mkdir(parents=True, exist_ok=True)
    for part, shard in bodies.items():
        write_json(directory / f"jd-{part:03d}.json", shard)

    by_cohort = " · ".join(f"{name} {count:,} 条" for name, count in channel_counts.items())
    skip_note = f" 另跳过 {len(skipped)} 条正文不完整或测试职位。" if skipped else ""
    write_json(directory / "index.json", {
        "snapshot": SNAPSHOT,
        "count": len(rows),
        "rows": rows,
        "dateLabel": "官网发布日期",
        "scopeNote": (
            f"快照日期 {SNAPSHOT} · 官网接口分页核对 {pages} 页 · {by_cohort}。"
            "列表接口已包含完整岗位职责与任职要求；渠道分为社招、2027 届应届、日常实习、研究型实习。"
            + skip_note
        ),
    })

    template = (READER / "index.html").read_text(encoding="utf-8")
    # 长句精确锚点必须先于「字节跳动社招」全局替换。
    replacements = {
        "来源为字节跳动社招官网快照。发布日期为空表示采集源未显示该字段。分析方向是本专题归类，官网类别单独保留。":
            "来源为阿里巴巴社招、2027 届应届与两类实习官网快照（ego lite 浏览器内只读采集，匿名访问，未导出登录态）。"
            "日期取官网发布时间；招聘渠道是本专题归类，官网职位类别单独保留。",
        '<link rel="stylesheet" href="site.css">': READER_THEME,
        "字节跳动社招": "阿里巴巴招聘",
        "__SNAPSHOT__": SNAPSHOT,
        "__JD_COUNT__": f"{len(rows):,}",
        'href="../字节岗位需求与门槛.html">岗位需求与门槛分析':
            'href="../阿里巴巴招聘专题.html">阿里巴巴岗位需求与技能全景',
        "搜索职位、方向或职位 ID": "搜索职位、渠道或职位 ID",
        "例如：推理、客户端、7719456259843475717": "例如：大模型、Agent、GP100031660001",
        '<label>分析方向<select id="direction"><option value="">全部方向</option></select></label>':
            '<label>招聘渠道<select id="direction"><option value="">全部渠道</option></select></label>',
    }
    for original, replacement in replacements.items():
        if original not in template:
            raise ValueError(f"共享模板缺少预期文本：{original[:60]}")
        template = template.replace(original, replacement)
    if "__SNAPSHOT__" in template or "__JD_COUNT__" in template:
        raise ValueError("模板占位符未被完全替换")

    (REPORT / "index.html").write_text(template, encoding="utf-8")
    for name in ("reader.js", "site.css"):
        (REPORT / name).write_bytes((READER / name).read_bytes())

    print(f"{len(rows):,} 条完整 JD · {by_cohort} · {len(bodies)} 个正文分片 · 跳过 {len(skipped)}")
    for item in skipped[:10]:
        print("  SKIP", item)


if __name__ == "__main__":
    build()
