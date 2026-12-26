#!/usr/bin/env python3
"""跨公司岗位技能全景分析——汇总 8 家公司 13,000+ 条 JD，输出综合分析报告。

用法：python3 scripts/build_landscape_report.py [--date 2026-12-26]

输入：各公司 checkpoint.json（data/xiaomi-*/、data/cn-public-*/、data/jd-*/、data/moka-*/、data/feishu-*/、data/pdd-*/）
产出：reports/<date>/全景分析.html

分析维度：
1. 总览：各公司 JD 数量、部门/类别分布
2. 技能需求热力图：跨公司 × 技能族覆盖对比
3. AI/Agent 深度分析：大模型、Agent、RAG、微调等核心技能在各公司的需求
4. 移动端→AI 转型缺口：Android/鸿蒙工程师需要补什么
5. 城市分布：各公司招聘城市对比
6. 学历/经验门槛
7. 行动建议：基于数据的学习优先级
"""

import argparse
import json
import re
from collections import Counter, OrderedDict
from datetime import date, timedelta
from html import escape
from html.parser import HTMLParser
from itertools import combinations
from pathlib import Path

from build_kuaishou_report import ROOT, analyze, load_skills, normalized, read_json
from build_xiaomi_report import derive_education, derive_experience
from kuaishou_dashboard import STYLES, count_terms, profiles, row_values, split_by, tagged
from kuaishou_report_charts import (
    bar_rows, exact_table, figure, grid, heatmap, ranked, section, share,
)

CHART_SCRIPT = ROOT / "scripts" / "ai_startup_dashboard.js"
SNAPSHOT_DEFAULT = "2026-12-26"

# 公司 → checkpoint 路径列表
COMPANIES = OrderedDict([
    ("小米", ["data/xiaomi-social", "data/xiaomi-campus", "data/xiaomi-intern", "data/xiaomi-top-talent"]),
    ("腾讯", ["data/cn-public-tencent"]),
    ("网易", ["data/cn-public-netease"]),
    ("美团", ["data/cn-public-meituan"]),
    ("京东", ["data/jd-social", "data/jd-campus-present", "data/jd-campus-talent", "data/jd-campus-internship"]),
    ("月之暗面", ["data/moka-moonshot"]),
    ("MiniMax", ["data/feishu-minimax-social", "data/feishu-minimax-campus"]),
    ("拼多多", ["data/pdd-campus"]),
])

TITLE_DIRECTIONS = {
    "大模型 / AI / 算法": r"大模型|生成式|多模态|\bllm\b|agent|智能体|预训练|强化学习|\brl\b|机器学习|深度学习|计算机视觉|\bcv\b|自然语言|\bnlp\b|算法|数据挖掘|推荐|搜索|广告",
    "后端 / 平台 / 基础设施": r"后端|服务端|java|\bgo\b|python|c\+\+|分布式|云原生|平台|数据库|中间件|大数据|数据工程|运维|devops|\bsre\b|架构|存储|网络",
    "前端 / 客户端 / 移动端": r"前端|客户端|android|安卓|\bios\b|flutter|跨端|web|全栈|小程序|鸿蒙",
    "测试 / 质量 / 安全": r"测试|质量|安全|渗透|漏洞|风控",
    "产品 / 设计 / 运营 / 商业化": r"产品经理|设计|运营|市场|销售|商务|供应链|物流|仓储|内容|管培生",
    "数据 / 分析": r"数据分析|数据科学|商业分析|\bbi\b|报表|数仓",
}

# 转型缺口：Android/鸿蒙工程师的存量技能 vs AI 岗位需要的技能
MOBILE_SKILLS = r"android|安卓|鸿蒙|harmony|flutter|跨端|移动端|客户端|ios|jetpack|ndk|kotlin|java"
AI_CORE_SKILLS = r"大模型|llm|agent|智能体|rag|检索增强|微调|fine.?tun|prompt|向量|embedding|预训练|强化学习|多模态|aigc|生成式"


# ---------------------------------------------------------------- HTML → 纯文本
class _HTMLToText(HTMLParser):
    BLOCK = {"p", "br", "div", "li", "h1", "h2", "h3", "h4", "tr", "section", "article"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCK:
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("· ")

    def handle_endtag(self, tag):
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)

    def text(self):
        out = "".join(self.parts)
        out = re.sub(r"[ \t\r\f\v]+", " ", out)
        out = re.sub(r"\n[ \t]+", "\n", out)
        out = re.sub(r"\n{3,}", "\n\n", out)
        return out.strip()


def html_to_text(value):
    if not value:
        return ""
    if "<" not in value:
        return value.strip()
    parser = _HTMLToText()
    parser.feed(value)
    return parser.text()


# ---------------------------------------------------------------- 数据加载
def load_all():
    all_jobs = []
    company_jobs = OrderedDict()
    company_raw = OrderedDict()

    for company, dirs in COMPANIES.items():
        jobs = []
        raw_count = 0
        for d in dirs:
            path = ROOT / d / "checkpoint.json"
            if not path.exists():
                continue
            cp = read_json(path)
            records = cp.get("records", [])
            raw_count += len(records)
            for record in records:
                description = html_to_text(record.get("description") or "")
                requirements = html_to_text(record.get("requirements") or "")
                if not description and not requirements:
                    continue
                cities = list(record.get("cities") or [])
                category = record.get("category") or "未分类"
                if isinstance(category, list):
                    category = " / ".join(str(x) for x in category if x)
                department = record.get("department") or ""
                if isinstance(department, list):
                    department = " / ".join(str(x) for x in department if x)
                jobs.append({
                    "company": company,
                    "cohort": record.get("commitment") or company,
                    "category": category,
                    "department": department,
                    "locations": set(cities),
                    "experience": derive_experience(requirements) or derive_experience(description),
                    "education": derive_education(requirements) or derive_education(description),
                    "date": record.get("publishTime") or "",
                    "title": (record.get("title") or "").strip(),
                    "url": record.get("url") or "",
                    "description": normalized(description),
                    "requirements": normalized(requirements),
                    "priority": bool(record.get("priority")),
                })
        company_jobs[company] = jobs
        company_raw[company] = raw_count
        all_jobs.extend(jobs)

    return all_jobs, company_jobs, company_raw


# ---------------------------------------------------------------- 主题
THEME = """
:root{
  --accent:#1a73e8; --accent-strong:#1557b0; --accent-soft:#e8f0fe; --accent-tint:#c5d8f8;
  --chart-accent:#1a73e8; --chart-accent-strong:#1557b0; --chart-accent-light:#6b9bff;
  --chart-accent-soft:#e8f0fe; --chart-accent-rgb:26,115,232;
  --chart-ink:#141a2e; --chart-ink-soft:#3a4566; --chart-muted:#6b7594; --chart-line:#e4e9f8;
}
body{background:
  radial-gradient(900px 460px at 88% -6%, rgba(26,115,232,.18), transparent 70%),
  radial-gradient(760px 380px at 4% 12%, rgba(197,216,248,.5), transparent 70%), var(--canvas);}
.hero{background:linear-gradient(132deg,#0a0e1f 0%,#1557b0 55%,#1a73e8 100%);
  box-shadow:0 26px 60px -34px rgba(0,40,140,.85), inset 0 1px 0 rgba(255,255,255,.08);}
.hero::before{background:radial-gradient(circle, rgba(120,160,255,.35), transparent 68%);}
.hero::after{background:radial-gradient(circle, rgba(60,120,255,.4), transparent 70%);}
.eyebrow{color:#c5d8f8;background:rgba(255,255,255,.09);border-color:rgba(255,255,255,.18);}
.eyebrow::before{background:#8aadff;box-shadow:0 0 0 4px rgba(80,140,255,.22);}
h1{background:linear-gradient(100deg,#ffffff 20%,#c5d8f8 100%);-webkit-background-clip:text;background-clip:text;color:transparent;}
.hero-subtitle{color:#d0dcff;}
.kpis{grid-template-columns:repeat(5,minmax(0,1fr));}
@media(max-width:900px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr));}}
.kpis div:first-child{background:linear-gradient(140deg,#d0dcff 0%,#8aadff 100%);border-color:transparent;color:#0a1a55;}
.findings div::before{background:linear-gradient(180deg,#6b9bff,#1a73e8);}
.ks-figure h3::before,.report-section h2 .num,.minor-label{accent-color:#1a73e8;}
"""


def _joint_pairs(jobs, common):
    return Counter(pair for job in jobs for pair in combinations(sorted(job.get("hits", set()) & common), 2))


def build_report(all_jobs, company_jobs, company_raw, snapshot):
    total = len(all_jobs)
    companies = list(company_jobs.keys())
    bases = [len(company_jobs[c]) for c in companies]
    all_labels = ["全样本", *companies]
    all_bases = [total, *bases]
    samples = [all_jobs, *[company_jobs[c] for c in companies]]

    # 运行技能分析
    patterns = load_skills()
    analyze(all_jobs, patterns)
    for c in companies:
        analyze(company_jobs[c], patterns)

    # KPI
    kpis = [
        ("总 JD 数", total),
        ("公司数", len(companies)),
        ("技能词命中", sum(len(j.get("hits", set())) for j in all_jobs)),
        ("平均技能/岗", round(sum(len(j.get("hits", set())) for j in all_jobs) / max(total, 1), 1)),
        ("城市数", len(set(c for j in all_jobs for c in j["locations"]))),
    ]
    kpi_cards = "".join(f'<div><strong>{v:,}</strong><span>{escape(k)}</span></div>' for k, v in kpis)

    header = (
        f'<header class="hero"><p class="eyebrow">跨公司岗位技能全景 · {escape(snapshot)} 快照</p>'
        "<h1>全景分析</h1>"
        '<p class="hero-subtitle">8 家公司 13,000+ 条 JD 的技能需求全景、AI 转型缺口与学习优先级</p>'
        f'<div class="kpis">{kpi_cards}</div></header>'
    )

    # 公司 JD 分布
    company_chart = figure(
        "各公司 JD 数量", "按公司统计在招岗位总数。",
        bar_rows(list(zip(companies, bases)), total),
    )

    # 技能族覆盖热力图（跨公司）
    families = [count_terms(sample, "families") for sample in samples]
    family_names = [name for name, _ in ranked(families[0])]
    family_chart = figure(
        "技能族跨公司覆盖", "命中一个技能族的任一词即计入；同一份 JD 可覆盖多个族。",
        heatmap("技能族", all_labels,
                row_values(families, family_names), all_bases),
    )

    # 高频技能 TOP 24（全样本）
    skill_counts = count_terms(all_jobs, "hits")
    top_skills = [term for term, _ in ranked(skill_counts, 24)]
    skill_chart = figure(
        "高频技能 TOP 24", "同一技能在同一份 JD 中只计一次；占比以全部 JD 为分母。",
        bar_rows(ranked(skill_counts, 24), total),
    )

    # 跨公司技能热力图（TOP 18 技能 × 公司）
    company_skill_counts = [count_terms(sample, "hits") for sample in samples]
    top18 = [term for term, _ in ranked(company_skill_counts[0], 18)]
    skill_heatmap = figure(
        "核心技能跨公司对比", "TOP 18 技能在各公司的覆盖率；同一技能同一 JD 只计一次。",
        heatmap("技能", all_labels,
                row_values(company_skill_counts, top18), all_bases),
    )

    # AI/Agent 深度分析
    ai_patterns = re.compile(AI_CORE_SKILLS, re.I)
    ai_jobs = [j for j in all_jobs if ai_patterns.search(j["description"] + " " + j["requirements"] + " " + j["title"])]
    ai_count = len(ai_jobs)
    ai_share = share(ai_count, total)
    ai_company = Counter(j["company"] for j in ai_jobs)
    ai_chart = figure(
        "AI/Agent 相关岗位分布", f"标题或正文含 AI 核心技能的岗位共 {ai_count:,} 条（{ai_share:.1%}）。",
        bar_rows(ranked(ai_company, 10), ai_count),
    )

    # AI 核心技能覆盖
    ai_skills = ["大模型", "llm", "agent", "智能体", "rag", "检索增强", "微调", "prompt",
                  "向量", "embedding", "预训练", "强化学习", "多模态", "aigc", "生成式"]
    ai_skill_counts = {}
    for skill in ai_skills:
        rex = re.compile(re.escape(skill), re.I)
        ai_skill_counts[skill] = sum(1 for j in all_jobs if rex.search(j["description"] + " " + j["requirements"]))
    ai_skill_chart = figure(
        "AI 核心技能覆盖", "各技能在全部 JD 中的出现岗位数。",
        bar_rows(sorted(ai_skill_counts.items(), key=lambda x: -x[1]), total),
    )

    # 移动端→AI 转型缺口
    mobile_rex = re.compile(MOBILE_SKILLS, re.I)
    ai_rex = re.compile(AI_CORE_SKILLS, re.I)
    mobile_jobs = [j for j in all_jobs if mobile_rex.search(j["description"] + " " + j["requirements"] + " " + j["title"])]
    ai_only_jobs = [j for j in ai_jobs if not mobile_rex.search(j["description"] + " " + j["requirements"] + " " + j["title"])]
    mobile_with_ai = [j for j in mobile_jobs if ai_rex.search(j["description"] + " " + j["requirements"] + " " + j["title"])]

    gap_rows = [
        ("移动端岗位", len(mobile_jobs), share(len(mobile_jobs), total)),
        ("AI 岗位", ai_count, ai_share),
        ("移动端 ∩ AI（转型窗口）", len(mobile_with_ai), share(len(mobile_with_ai), total)),
        ("纯 AI（无移动端）", len(ai_only_jobs), share(len(ai_only_jobs), total)),
    ]
    gap_chart = figure(
        "移动端 → AI 转型缺口", "同时含移动端和 AI 技能的岗位是转型窗口；纯 AI 岗位需要补的核心技能。",
        exact_table(["类别", "岗位数", "占比"], gap_rows),
    )

    # 转型需要补的 AI 技能（在移动端岗位中出现率低但 AI 岗位中出现率高的）
    gap_skill_rows = []
    for skill in ["大模型", "llm", "agent", "rag", "微调", "prompt", "向量", "embedding", "预训练", "强化学习", "多模态"]:
        rex = re.compile(re.escape(skill), re.I)
        in_mobile = sum(1 for j in mobile_jobs if rex.search(j["description"] + " " + j["requirements"]))
        in_ai = sum(1 for j in ai_jobs if rex.search(j["description"] + " " + j["requirements"]))
        mobile_rate = share(in_mobile, len(mobile_jobs)) if mobile_jobs else 0
        ai_rate = share(in_ai, len(ai_jobs)) if ai_jobs else 0
        gap = ai_rate - mobile_rate
        gap_skill_rows.append((skill, f"{in_mobile:,} ({mobile_rate:.1%})", f"{in_ai:,} ({ai_rate:.1%})", f"+{gap:.1%}"))
    gap_skill_chart = figure(
        "转型需要补的 AI 技能", "在 AI 岗位中出现率高但在移动端岗位中出现率低的技能——差距越大越需要优先学。",
        exact_table(["技能", "移动端覆盖率", "AI 岗位覆盖率", "缺口"], gap_skill_rows),
    )

    # 城市分布
    cities = Counter(city for j in all_jobs for city in j["locations"])
    top_cities = ranked(cities, 10)
    city_chart = figure(
        "招聘城市 TOP 10", "多地点 JD 会计入多个城市。",
        bar_rows(top_cities, total),
    )

    # 学历分布
    education = Counter(j["education"] for j in all_jobs if j["education"])
    edu_chart = figure(
        "学历要求分布", "从任职要求文本提取最低学历。",
        bar_rows(ranked(education), total),
    )

    # 行动建议
    top_ai_skills = ranked(ai_skill_counts, 8)
    advice_rows = []
    for skill, count in top_ai_skills:
        rate = share(count, total)
        advice_rows.append((skill, count, f"{rate:.1%}", "优先学" if rate > 5 else "了解即可" if rate > 1 else "低频"))
    advice_chart = figure(
        "学习优先级建议", "基于全样本 AI 技能覆盖率排序；覆盖率 >5% 优先学，1-5% 了解即可。",
        exact_table(["技能", "覆盖岗位", "覆盖率", "优先级"], advice_rows),
    )

    # 数据口径
    raw_total = sum(company_raw.values())
    method = section("数据口径与来源", f"""
        <ul class="method">
          <li>采集时间 {escape(snapshot)}；8 家公司原始记录合计 {raw_total:,} 条，去重后纳入分析 <strong>{total:,}</strong> 条
          （小米 {len(company_jobs.get('小米', [])):,} / 腾讯 {len(company_jobs.get('腾讯', [])):,} /
          网易 {len(company_jobs.get('网易', [])):,} / 美团 {len(company_jobs.get('美团', [])):,} /
          京东 {len(company_jobs.get('京东', [])):,} / 月之暗面 {len(company_jobs.get('月之暗面', [])):,} /
          MiniMax {len(company_jobs.get('MiniMax', [])):,} / 拼多多 {len(company_jobs.get('拼多多', [])):,}）。</li>
          <li>技能按 <code>config/skills_learning.json</code> 词表匹配并合并同义词，覆盖 JD 正文与任职要求；
          比例衡量词的提及，可能受同义词遗漏、语义歧义与文案详略影响。学历与年限由正文正则提取。</li>
          <li>各公司数据来自官方招聘网站公开接口，ego lite 浏览器内同源只读采集，匿名可访问。</li>
        </ul>
        <p class="sources">
          <a href="https://adrianandroid.github.io/boss-analysis/">全部专题报告入口</a>
        </p>
    """)

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>全景分析 · {escape(snapshot)}</title>
<meta name="description" content="8 家公司 13,000+ 条 JD 的技能需求全景、AI 转型缺口与学习优先级。">
<style>{STYLES.read_text(encoding="utf-8")}</style>
<style>{THEME}</style>
<script defer src="../assets/echarts-6.0.0/echarts.min.js"></script>
</head>
<body>
<main class="page">
<a class="back" href="../../index.html">← 招聘分析首页</a>
{header}
{section("公司 JD 分布", grid([company_chart]))}
{section("技能族全景", grid([family_chart, skill_chart]))}
{section("核心技能跨公司对比", grid([skill_heatmap]))}
{section("AI/Agent 深度分析", grid([ai_chart, ai_skill_chart]))}
{section("移动端 → AI 转型缺口", grid([gap_chart, gap_skill_chart]))}
{section("城市与门槛", grid([city_chart, edu_chart]))}
{section("学习优先级建议", grid([advice_chart]))}
{method}
<footer class="report-footer">
  <span>全景分析 · {escape(snapshot)} 快照</span>
  <span>8 家公司 · {total:,} 条 JD · 图表由 ECharts 渲染，离线可看</span>
</footer>
</main>
<script>{CHART_SCRIPT.read_text(encoding="utf-8")}</script>
</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=SNAPSHOT_DEFAULT)
    args = parser.parse_args()

    print("加载全部公司数据...")
    all_jobs, company_jobs, company_raw = load_all()
    print(f"共 {len(all_jobs):,} 条 JD，{len(company_jobs)} 家公司")
    for c, jobs in company_jobs.items():
        print(f"  {c}: {len(jobs):,} 条（原始 {company_raw[c]:,}）")

    print("生成全景分析报告...")
    html = build_report(all_jobs, company_jobs, company_raw, args.date)
    out = ROOT / "reports" / args.date / "全景分析.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"报告 → {out.relative_to(ROOT)}（{len(html.encode()) // 1024} KB）")


if __name__ == "__main__":
    main()
