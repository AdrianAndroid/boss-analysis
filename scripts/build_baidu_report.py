#!/usr/bin/env python3
"""从 data/baidu-{social,campus,intern}/checkpoint.json 构建百度招聘专题报告。

用法：
  python3 scripts/build_baidu_report.py                 # 默认快照日期 2026-12-25
  python3 scripts/build_baidu_report.py --date 2026-12-25
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

from build_kuaishou_report import analyze, load_skills, normalized, read_json
from baidu_dashboard import build_dashboard

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATE = "2026-12-25"

# checkpoint 目录、渠道名（同时是 JD 阅读器里的「招聘渠道」）、官网日期字段。
CHANNELS = (
    ("social", "baidu-social", "社招", "updateDate"),
    ("campus", "baidu-campus", "校招应届", "publishDate"),
    ("intern", "baidu-intern", "实习", "publishDate"),
)

TITLE_DIRECTIONS = {
    "大模型与生成式 AI": r"大模型|生成式|多模态|aigc|\bllm\b|文心|扩散模型|预训练|强化学习|后训练",
    "Agent 与智能体": r"\bagent\b|智能体",
    "搜索/推荐/广告算法": r"(推荐|搜索|广告).{0,12}算法|算法.{0,12}(推荐|搜索|广告)|搜推",
    "自动驾驶与机器人": r"自动驾驶|智能驾驶|机器人|具身|座舱|车联网|无人车",
    "后端/云/数据平台": r"后端|服务端|\bjava\b|\bgo\b|云原生|分布式|数据库|数据平台|基础架构|devops|\bsre\b",
    "移动端/前端/跨端": r"android|安卓|\bios\b|鸿蒙|flutter|前端|客户端|web 开发",
    "数据与通用算法": r"数据分析|数据挖掘|算法工程师|机器学习|深度学习|\bnlp\b|计算机视觉|\bcv\b",
}

TEST_TITLE_RE = re.compile(r"测试职位|勿投")


def parse_baidu(record, channel, cohort, date_field):
    fields = record.get("fields") or {}
    location_raw = fields.get("workPlace") or ""
    locations = set(filter(None, (part.strip() for part in re.split(r"[,、，]", location_raw))))
    date_value = fields.get(date_field) or fields.get("updateDate") or fields.get("publishDate") or ""
    return {
        "channel": channel,
        "cohort": cohort,
        "category": (fields.get("postType") or "").strip() or "官网未分类",
        "speciality": "",
        "locations": locations,
        "experience": (fields.get("workYears") or "").strip(),
        "education": (fields.get("education") or "").strip(),
        "date": str(date_value).replace(".", "-"),
        "title": record.get("title") or "",
        "url": record.get("url") or "",
        "description": normalized(record.get("description") or ""),
        "requirements": normalized(record.get("requirements") or ""),
        "priority": False,
        "org": (fields.get("bgShortName") or fields.get("orgName") or "").strip(),
        "recruitNum": (fields.get("recruitNum") or "").strip(),
    }


def load_channel(channel, dirname, cohort, date_field):
    path = ROOT / "data" / dirname / "checkpoint.json"
    snapshot = read_json(path)
    coverage = snapshot.get("coverage", {})
    records = snapshot.get("records", [])
    if not coverage.get("complete"):
        raise ValueError(f"快照尚未采集完成：{path}（{coverage.get('status')}）")
    if len(records) != coverage.get("unique_jds"):
        raise ValueError(f"快照数量与 coverage.unique_jds 不一致：{path}")
    urls = [record.get("url") for record in records]
    if len(set(urls)) != len(urls):
        raise ValueError(f"快照包含重复详情链接：{path}")
    jobs, excluded = [], []
    for record in records:
        job = parse_baidu(record, channel, cohort, date_field)
        if TEST_TITLE_RE.search(job["title"]):
            excluded.append(job)
            continue
        jobs.append(job)
    return jobs, len(records), excluded


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=DEFAULT_DATE)
    args = parser.parse_args()

    groups = {}
    raw_counts = Counter()
    excluded_tests = 0
    for channel, dirname, cohort, date_field in CHANNELS:
        jobs, raw_count, excluded = load_channel(channel, dirname, cohort, date_field)
        groups[cohort] = jobs
        raw_counts[cohort] = raw_count
        excluded_tests += len(excluded)
        print(f"{cohort}: {len(jobs):,} 条（原始 {raw_count:,}，测试职位 {len(excluded)}）")

    all_jobs = [job for members in groups.values() for job in members]
    patterns = load_skills()
    analyze(all_jobs, patterns)

    incomplete = sum(
        1 for job in all_jobs
        if not (job["description"] or "").strip() or not (job["requirements"] or "").strip()
    )

    html = build_dashboard(groups, raw_counts, incomplete, args.date, TITLE_DIRECTIONS)
    out = ROOT / "reports" / args.date / "百度招聘专题.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"生成 {out.relative_to(ROOT)} · 纳入分析 {len(all_jobs):,} · 正文不完整 {incomplete}")


if __name__ == "__main__":
    main()
