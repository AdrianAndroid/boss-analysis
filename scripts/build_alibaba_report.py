#!/usr/bin/env python3
"""从 data/alibaba-*/checkpoint.json 构建阿里巴巴招聘专题报告。

用法：python3 scripts/build_alibaba_report.py [--date 2026-12-25]
"""

import argparse
from collections import Counter
from pathlib import Path
import re

from build_kuaishou_report import analyze, load_skills, normalized, read_json
from alibaba_dashboard import build_dashboard

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATE = "2026-12-25"

# checkpoint 目录 → 专题渠道名（同时是 JD 阅读器里的「招聘渠道」）。
CHANNELS = (
    ("alibaba-social", "社招"),
    ("alibaba-campus-graduate", "2027应届"),
    ("alibaba-intern-daily", "日常实习"),
    ("alibaba-intern-research", "研究型实习"),
)

TITLE_DIRECTIONS = {
    "大模型与生成式 AI": r"大模型|生成式|多模态|aigc|\bllm\b|通义|千问|扩散模型|预训练|强化学习",
    "Agent 与智能体": r"\bagent\b|智能体",
    "搜索/推荐/广告算法": r"(推荐|搜索|广告).{0,12}(算法|产品)|算法.{0,12}(推荐|搜索|广告)|搜推",
    "云计算与 AI 基础设施": r"云计算|阿里云|云原生|分布式|数据库|中间件|基础架构|gpu|算力|存储|网络",
    "自动驾驶与机器人": r"自动驾驶|智能驾驶|机器人|具身|座舱|车联网|无人车|高德",
    "电商与本地生活": r"电商|淘宝|天猫|闲鱼|饿了么|本地生活|闪购|盒马|新零售|跨境|速卖通|国际",
    "移动端/前端/跨端": r"android|安卓|\bios\b|鸿蒙|flutter|前端|客户端|web 开发",
    "数据与通用算法": r"数据分析|数据挖掘|算法工程师|机器学习|深度学习|\bnlp\b|计算机视觉|\bcv\b",
}

TEST_TITLE_RE = re.compile(r"测试职位|勿投")


def parse_alibaba(record, channel, cohort):
    fields = record.get("fields") or {}
    title = record.get("title") or ""
    locations = set(fields.get("workLocations") or [])
    circles = fields.get("circleNames")
    # 校招 circleNames 是岗位级 BG 列表，取第一个；社招通常为空，回退标题首段 BU。
    if isinstance(circles, list) and circles and isinstance(circles[0], str) and circles[0].strip():
        org = circles[0].strip()
    elif isinstance(circles, str) and circles.strip():
        org = circles.strip()
    else:
        org = title.split("-")[0].strip()
    # 校招/实习标题首段常是招聘项目名（研究型实习生-…），不是业务 BG。
    if re.search(r"实习生|应届|校招|管培", org):
        org = "官网未标注"
    date_value = (fields.get("publishDate") or fields.get("modifyDate") or "").replace(".", "-")
    return {
        "channel": channel,
        "cohort": cohort,
        "category": (fields.get("categories") or [""])[0] or "官网未分类",
        "speciality": "",
        "locations": locations,
        "experience": fields.get("experience") or "",
        "education": fields.get("degree") or "",
        "date": date_value,
        "title": title,
        "url": record.get("url") or "",
        "description": normalized(record.get("description") or ""),
        "requirements": normalized(record.get("requirements") or ""),
        "priority": False,
        "org": org,
        "recruitNum": "",
    }


def load_channel(dirname, cohort):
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
    jobs = []
    excluded = 0
    for record in records:
        job = parse_alibaba(record, dirname, cohort)
        if TEST_TITLE_RE.search(job["title"]):
            excluded += 1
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
    for dirname, cohort in CHANNELS:
        jobs, raw_count, excluded = load_channel(dirname, cohort)
        groups[cohort] = jobs
        raw_counts[cohort] = raw_count
        excluded_tests += excluded
        print(f"{cohort}: {len(jobs):,} 条（原始 {raw_count:,}，测试职位 {excluded}）")

    all_jobs = [job for members in groups.values() for job in members]
    patterns = load_skills()
    analyze(all_jobs, patterns)

    incomplete = sum(
        1 for job in all_jobs
        if not (job["description"] or "").strip() or not (job["requirements"] or "").strip()
    )

    html = build_dashboard(groups, raw_counts, incomplete, args.date, TITLE_DIRECTIONS)
    out = ROOT / "reports" / args.date / "阿里巴巴招聘专题.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"生成 {out.relative_to(ROOT)} · 纳入分析 {len(all_jobs):,} · 正文不完整 {incomplete}")


if __name__ == "__main__":
    main()
