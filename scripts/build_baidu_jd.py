#!/usr/bin/env python3
"""把已校验的百度三渠道快照发布成共享双栏 JD 阅读器格式（reports/<date>/baidu-jd/）。"""

import json
from pathlib import Path
import re

from build_kuaishou_report import ROOT, read_json

SNAPSHOT = "2026-12-25"
READER = ROOT / "scripts" / "bytedance_pages"
REPORT = ROOT / "reports" / SNAPSHOT / "baidu-jd"
SHARD_SIZE = 100

# checkpoint 渠道键、目录、阅读器渠道名、官网详情路由的 recruitType。
SOURCES = (
    ("social", "baidu-social", "社招", "SOCIAL"),
    ("campus", "baidu-campus", "校招应届", "GRADUATE"),
    ("intern", "baidu-intern", "实习", "INTERN"),
)
J_CODE_RE = re.compile(r"[（(](J\d+)[）)]")


def write_json(path, content):
    path.write_text(json.dumps(content, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def j_code(title, post_id):
    match = J_CODE_RE.search(title or "")
    return match.group(1) if match else (post_id[:8] if post_id else "")


def build():
    rows, bodies = [], {}
    pages = 0
    channel_counts = {}
    skipped = []

    for channel, dirname, cohort, recruit_type in SOURCES:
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
                skipped.append((channel, title or post_id or url, "缺少标题/链接/postId"))
                continue
            if not description or not requirements:
                skipped.append((channel, title, "缺少完整正文"))
                continue
            if "测试职位" in title or "勿投" in title:
                skipped.append((channel, title, "官网测试职位"))
                continue

            fields = record.get("fields") or {}
            cities = sorted({
                part.strip()
                for part in re.split(r"[,、，]", fields.get("workPlace") or "")
                if part.strip()
            })
            date_value = fields.get("updateDate") if channel == "social" else (
                fields.get("publishDate") or fields.get("updateDate") or ""
            )
            date_value = str(date_value).replace(".", "-")
            # 渠道（cohort）已由阅读器作为独立筛选项展示，这里不再重复放入摘要。
            details = " · ".join(filter(None, [
                f"招 {fields['recruitNum']} 人" if fields.get("recruitNum") else "",
                fields.get("education") or "",
                fields.get("workYears") or "",
            ]))

            key = f"{channel}-{post_id}"
            part = len(rows) // SHARD_SIZE + 1
            rows.append([
                key, title, fields.get("postType") or "官网未分类", "",
                cohort, cities, date_value, part, j_code(title, post_id),
            ])
            bodies.setdefault(part, {})[key] = [
                description, requirements, details, "百度招聘官网", url,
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
        "dateLabel": "官网日期",
        "scopeNote": (
            f"快照日期 {SNAPSHOT} · 官网接口分页核对 {pages} 页 · {by_cohort}。"
            "列表接口已包含完整岗位职责与任职要求；社招日期取更新时间，校招/实习取发布日期。"
            + skip_note
        ),
    })

    template = (READER / "index.html").read_text(encoding="utf-8")
    # 注意顺序：长句等精确锚点必须在「字节跳动社招」全局替换之前，否则锚点会先被改写。
    replacements = {
        "来源为字节跳动社招官网快照。发布日期为空表示采集源未显示该字段。分析方向是本专题归类，官网类别单独保留。":
            "来源为百度社招、校招与实习官网快照（ego lite 浏览器内只读采集，未导出登录态）。"
            "社招日期取官网更新时间，校招/实习取发布日期；招聘渠道是本专题归类，官网职位类别单独保留。",
        "字节跳动社招": "百度招聘",
        "__SNAPSHOT__": SNAPSHOT,
        "__JD_COUNT__": f"{len(rows):,}",
        'href="../字节岗位需求与门槛.html">岗位需求与门槛分析':
            'href="../百度招聘专题.html">百度岗位需求与技能全景',
        "搜索职位、方向或职位 ID": "搜索职位、渠道或职位 ID",
        "例如：推理、客户端、7719456259843475717": "例如：大模型、Agent、J108129",
        '<label>分析方向<select id="direction"><option value="">全部方向</option></select></label>':
            '<label>招聘渠道<select id="direction"><option value="">全部渠道</option></select></label>',
        '<link rel="stylesheet" href="site.css">':
            '<link rel="stylesheet" href="site.css">\n'
            '<style>:root{--bg:#f4f7fd;--ink:#161d2e;--muted:#5a657e;--line:#dfe6f5;'
            '--accent:#2456e6;--tint:#e8efff;}'
            '.hero{border-color:#cfddff;background:linear-gradient(140deg,#e7efff 0%,#f3f7ff 60%,#eef3ff 100%);}'
            ':focus-visible{outline-color:#2456e6;}'
            '.job-card[aria-current="true"],.job-card:hover{color:#1b3fb0;}</style>',
    }
    for original, replacement in replacements.items():
        if original not in template:
            raise ValueError(f"共享模板缺少预期文本：{original}")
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
