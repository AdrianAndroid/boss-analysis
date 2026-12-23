#!/usr/bin/env python3
"""Publish the verified Kuaishou snapshot in the shared JD reader format."""

from collections import Counter
import json
import re

from build_kuaishou_report import ROOT, parse_job, read_json

SNAPSHOT = "2026-12-22"
READER = ROOT / "scripts/bytedance_pages"
REPORT = ROOT / "reports" / SNAPSHOT / "kuaishou-jd"
SHARD_SIZE = 100
SOURCES = (
    ("social", "https://zhaopin.kuaishou.cn/#/official/social/job-info/"),
    ("campus", "https://campus.kuaishou.cn/recruit/campus/e/#/campus/job-info/"),
)


def write_json(path, content):
    path.write_text(json.dumps(content, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def build():
    rows, bodies = [], {}
    pages, tests = 0, 0
    counts = Counter()
    for channel, prefix in SOURCES:
        snapshot = read_json(ROOT / f"data/kuaishou-{channel}/checkpoint.json")
        coverage = snapshot["coverage"]
        records = snapshot["records"]
        if (coverage["status"] != "complete"
                or len({record["url"] for record in records}) != len(records)
                or len(records) != coverage["unique_jds"]):
            raise ValueError(f"快照数量或去重校验失败：{channel}")
        pages += coverage["pages_processed"]
        for record in records:
            url = record["url"]
            public_id = url.removeprefix(prefix)
            if not re.fullmatch(r"[0-9]+", public_id):
                raise ValueError(f"无法识别官网职位链接：{url}")
            if not all(record[field].strip() for field in ("title", "description", "requirements")):
                raise ValueError(f"职位正文不完整：{url}")
            if "测试职位勿投" in record["title"]:
                tests += 1
                continue
            key = f"{channel}-{public_id}"
            social = channel == "social"
            job = parse_job(record, social)
            meta = record["metadata"]
            if social:
                employment = meta[meta.index("职位性质：") + 1]
            else:
                employment = {"fulltime": "全职", "intern": "实习"}.get(meta[-4], meta[-4])
            details = [employment, f"工作年限 {job['experience']}" if job["experience"] else "",
                       "急招" if job["priority"] else ""]
            part = len(rows) // SHARD_SIZE + 1
            rows.append([key, record["title"], job["category"], job["speciality"], job["cohort"],
                         sorted(job["locations"]), job["date"], part, public_id])
            bodies.setdefault(part, {})[key] = [
                record["description"], record["requirements"], " · ".join(filter(None, details)),
                "快手招聘官网", url,
            ]
            counts[job["cohort"]] += 1

    directory = REPORT / "data"
    directory.mkdir(parents=True, exist_ok=True)
    for part, shard in bodies.items():
        write_json(directory / f"jd-{part:03d}.json", shard)
    by_cohort = " · ".join(f"{name} {count:,} 条" for name, count in counts.items())
    write_json(directory / "index.json", {
        "snapshot": SNAPSHOT, "count": len(rows), "rows": rows, "dateLabel": "官网日期",
        "scopeNote": f"快照日期 {SNAPSHOT} · 核对 {pages} 页 · {by_cohort} · 排除 {tests} 条官网明确标记的测试职位。",
    })
    template = (READER / "index.html").read_text(encoding="utf-8")
    replacements = {
        "字节跳动社招": "快手招聘",
        "__SNAPSHOT__": SNAPSHOT,
        "__JD_COUNT__": f"{len(rows):,}",
        'href="../字节岗位需求与门槛.html">岗位需求与门槛分析': 'href="../快手招聘专题.html">快手岗位需求与技能全景',
        "搜索职位、方向或职位 ID": "搜索职位、招聘批次或职位 ID",
        "推理、客户端、7719456259843475717": "客户端、留用实习、29437",
        "分析方向": "招聘批次",
        "全部方向": "全部批次",
        "来源为快手招聘官网快照。发布日期为空表示采集源未显示该字段。招聘批次是本专题归类，官网类别单独保留。":
            "来源为快手社招与校招官网快照。社招日期取官网更新时间，校招保留详情页日期。批次分为国内社招、27 届应届和 27 届留用实习。",
    }
    for original, replacement in replacements.items():
        if original not in template:
            raise ValueError(f"共享模板缺少预期文本：{original}")
        template = template.replace(original, replacement)
    (REPORT / "index.html").write_text(template, encoding="utf-8")
    for name in ("reader.js", "site.css"):
        (REPORT / name).write_bytes((READER / name).read_bytes())
    print(f"{len(rows):,} 条完整 JD · {by_cohort} · {len(bodies)} 个正文分片")


if __name__ == "__main__":
    build()
