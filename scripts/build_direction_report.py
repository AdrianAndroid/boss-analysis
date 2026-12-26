#!/usr/bin/env python3
"""岗位方向 × 技能需求综合分析——饼图看分布，每个方向展开看技术要求。

用法：python3 scripts/build_direction_report.py [--date 2026-12-26]

产出：reports/<date>/岗位方向分析.html

分析结构：
1. 全局饼图：所有公司的岗位方向分布（什么最火）
2. 各公司饼图：每个公司的岗位方向分布
3. 每个方向展开：该方向下所有公司的技能需求（TOP 技能条形图 + 技能热力图）
4. 转型建议：基于数据的学什么优先级
"""

import argparse
import json
import re
from collections import Counter, OrderedDict
from html import escape
from html.parser import HTMLParser
from pathlib import Path

from build_kuaishou_report import ROOT, analyze, load_skills, normalized, read_json
from build_xiaomi_report import derive_education, derive_experience
from kuaishou_dashboard import STYLES, count_terms, row_values, split_by, tagged
from kuaishou_report_charts import (
    bar_rows, exact_table, figure, grid, heatmap, pie_rows, ranked, section, share,
)

CHART_SCRIPT = ROOT / "scripts" / "ai_startup_dashboard.js"
SNAPSHOT_DEFAULT = "2026-12-26"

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

# 统一岗位方向归类（按标题+正文关键词，对齐各家官网筛选大类）
DIRECTIONS = OrderedDict([
    ("算法 / AI / 大模型", r"算法|大模型|llm|agent|智能体|机器学习|深度学习|计算机视觉|\bcv\b|自然语言|\bnlp\b|推荐|搜索|广告|数据挖掘|强化学习|\brl\b|预训练|多模态|aigc|生成式|ai |ai$|ai工|prompt|rag|微调|fine.?tun"),
    ("后端 / 服务端", r"后端|服务端|java|\bgo\b|python|c\+\+|php|ruby|node|分布式|微服务|中间件|数据库|缓存|消息队列|rpc|grpc"),
    ("前端 / 客户端 / 移动端", r"前端|客户端|android|安卓|\bios\b|鸿蒙|harmony|flutter|跨端|移动端|web|小程序|react|vue|uniapp|嵌入式|驱动|固件"),
    ("测试 / 质量 / 安全", r"测试|质量|安全|渗透|漏洞|风控|审计|自动化测试"),
    ("数据 / 大数据", r"数据分析|数据科学|商业分析|\bbi\b|报表|数仓|数据仓库|大数据|etl|数据开发|数据工程|数据平台"),
    ("产品", r"产品经理|产品策划|产品设计|产品运营|产品专家"),
    ("设计 / 创意", r"设计师|视觉设计|交互设计|\bui\b|\bux\b|用户体验|创意|美术|动画|视频制作|音频"),
    ("运营", r"运营|内容运营|用户运营|活动运营|社区运营|增长|投放"),
    ("市场 / 品牌 / 公关", r"市场|品牌|公关|媒介|营销|广告|bd|商务拓展|渠道"),
    ("销售 / 客服", r"销售|客服|商务|客户成功|售前|售后|支持"),
    ("职能 / 支持", r"人力资源|hr|财务|法务|行政|秘书|采购|供应链|审计|税务|公共事务|政府关系"),
    ("游戏", r"游戏|unity|unreal|ue4|ue5|cocos|game"),
    ("硬件 / 芯片 / 机器人", r"芯片|半导体|硬件|电路|\bpcb\b|机器人|具身|人形|fpga|asic|射频|天线|结构|散热|传感器"),
    ("汽车 / 座舱", r"汽车|座舱|车载|自动驾驶|智能驾驶|智驾|车联网|三电|底盘|动力|电池|电机"),
])


def classify_direction(title, description=""):
    text = f"{title} {description}".lower()
    for direction, pattern in DIRECTIONS.items():
        if re.search(pattern, text):
            return direction
    return "其他"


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


def load_all():
    all_jobs = []
    company_jobs = OrderedDict()
    for company, dirs in COMPANIES.items():
        jobs = []
        for d in dirs:
            path = ROOT / d / "checkpoint.json"
            if not path.exists():
                continue
            cp = read_json(path)
            for record in cp.get("records", []):
                description = html_to_text(record.get("description") or "")
                requirements = html_to_text(record.get("requirements") or "")
                if not description and not requirements:
                    continue
                title = (record.get("title") or "").strip()
                direction = classify_direction(title, description)
                cities = list(record.get("cities") or [])
                jobs.append({
                    "company": company,
                    "direction": direction,
                    "title": title,
                    "locations": set(cities),
                    "education": derive_education(requirements) or derive_education(description),
                    "experience": derive_experience(requirements) or derive_experience(description),
                    "date": record.get("publishTime") or "",
                    "url": record.get("url") or "",
                    "description": normalized(description),
                    "requirements": normalized(requirements),
                })
        company_jobs[company] = jobs
        all_jobs.extend(jobs)
    return all_jobs, company_jobs


THEME = """
:root{
  --accent:#7c3aed; --accent-strong:#6d28d9; --accent-soft:#f3e8ff; --accent-tint:#ddd0ff;
  --chart-accent:#7c3aed; --chart-accent-strong:#6d28d9; --chart-accent-light:#a78bfa;
  --chart-accent-soft:#f3e8ff; --chart-accent-rgb:124,58,237;
  --chart-ink:#1a1030; --chart-ink-soft:#3d2d60; --chart-muted:#6b5b8f; --chart-line:#ece5f8;
}
body{background:
  radial-gradient(900px 460px at 88% -6%, rgba(124,58,237,.18), transparent 70%),
  radial-gradient(760px 380px at 4% 12%, rgba(221,208,255,.5), transparent 70%), var(--canvas);}
.hero{background:linear-gradient(132deg,#120a24 0%,#4c1d95 55%,#7c3aed 100%);
  box-shadow:0 26px 60px -34px rgba(60,20,140,.85), inset 0 1px 0 rgba(255,255,255,.08);}
.hero::before{background:radial-gradient(circle, rgba(180,160,255,.35), transparent 68%);}
.hero::after{background:radial-gradient(circle, rgba(140,100,255,.4), transparent 70%);}
.eyebrow{color:#ddd0ff;background:rgba(255,255,255,.09);border-color:rgba(255,255,255,.18);}
.eyebrow::before{background:#c4b0ff;box-shadow:0 0 0 4px rgba(160,140,255,.22);}
h1{background:linear-gradient(100deg,#ffffff 20%,#ddd0ff 100%);-webkit-background-clip:text;background-clip:text;color:transparent;}
.hero-subtitle{color:#e4dcff;}
.kpis{grid-template-columns:repeat(4,minmax(0,1fr));}
.kpis div:first-child{background:linear-gradient(140deg,#e4dcff 0%,#a78bfa 100%);border-color:transparent;color:#2d1a66;}
.findings div::before{background:linear-gradient(180deg,#a78bfa,#7c3aed);}
.ks-figure h3::before,.report-section h2 .num,.minor-label{accent-color:#7c3aed;}
"""


def build_report(all_jobs, company_jobs, snapshot):
    total = len(all_jobs)
    companies = list(company_jobs.keys())

    patterns = load_skills()
    analyze(all_jobs, patterns)
    for c in companies:
        analyze(company_jobs[c], patterns)

    # 全局方向分布
    all_directions = Counter(j["direction"] for j in all_jobs)
    dir_order = [d for d, _ in ranked(all_directions)]

    # KPI
    kpis = [
        ("总 JD 数", total),
        ("岗位方向数", len(all_directions)),
        ("最大方向", ranked(all_directions, 1)[0][0] if all_directions else "-"),
        ("最大方向占比", f"{share(ranked(all_directions, 1)[0][1], total):.1%}" if all_directions else "-"),
    ]
    kpi_cards = "".join(f'<div><strong>{escape(str(v))}</strong><span>{escape(k)}</span></div>' for k, v in kpis)
    header = (
        f'<header class="hero"><p class="eyebrow">岗位方向 × 技能需求 · {escape(snapshot)} 快照</p>'
        "<h1>岗位方向分析</h1>"
        '<p class="hero-subtitle">8 家公司 13,000+ 条 JD：什么方向最火，每个方向需要什么技术</p>'
        f'<div class="kpis">{kpi_cards}</div></header>'
    )

    # 1. 全局饼图（方向分布）
    pie_data = [(d, n) for d, n in ranked(all_directions, 14)]
    pie_chart = figure(
        "什么方向最火？", f"全部 {total:,} 条 JD 按岗位方向分布；同一 JD 按标题+正文关键词归入一个方向。",
        pie_rows(pie_data, total),
    )

    # 2. 各公司方向分布热力图
    company_dir_counts = []
    for c in companies:
        cc = Counter(j["direction"] for j in company_jobs[c])
        company_dir_counts.append(cc)
    dir_heatmap = figure(
        "各公司方向分布", "颜色按该方向在该公司内的占比加深；同一方向同一公司只计一次。",
        heatmap("方向", companies,
                row_values(company_dir_counts, dir_order),
                [len(company_jobs[c]) for c in companies]),
    )

    # 3. 每个方向展开：技能需求
    direction_sections = []
    for direction in dir_order:
        dir_jobs = [j for j in all_jobs if j["direction"] == direction]
        if len(dir_jobs) < 20:
            continue
        dir_count = len(dir_jobs)
        dir_companies = Counter(j["company"] for j in dir_jobs)

        # 该方向的高频技能
        skill_counts = count_terms(dir_jobs, "hits")
        top_skills = ranked(skill_counts, 15)

        # 该方向的公司分布饼图
        company_pie = figure(
            f"{direction} · 公司分布", f"{dir_count:,} 条 JD，覆盖 {len(dir_companies)} 家公司。",
            pie_rows(ranked(dir_companies), dir_count),
        )

        # 该方向的技能条形图
        skill_bar = figure(
            f"{direction} · 需要什么技术", f"该方向 {dir_count:,} 条 JD 中的高频技能；占比以该方向 JD 为分母。",
            bar_rows(top_skills, dir_count),
        )

        # 该方向的技能热力图（跨公司）
        dir_by_company = OrderedDict()
        for c in companies:
            cj = [j for j in company_jobs[c] if j["direction"] == direction]
            if cj:
                dir_by_company[c] = cj
        if len(dir_by_company) >= 2:
            dir_skill_counts = [count_terms(cj, "hits") for cj in dir_by_company.values()]
            top8 = [t for t, _ in ranked(dir_skill_counts[0], 8)]
            skill_heat = figure(
                f"{direction} · 技能跨公司对比", "TOP 8 技能在各公司的覆盖率。",
                heatmap("技能", list(dir_by_company.keys()),
                        row_values(dir_skill_counts, top8),
                        [len(cj) for cj in dir_by_company.values()]),
            )
        else:
            skill_heat = ""

        # 代表岗位
        sample_jobs = sorted(dir_jobs, key=lambda j: -len(j.get("hits", set())))[:5]
        sample_rows = [(j["title"][:40], j["company"], ", ".join(list(j.get("hits", set()))[:5])) for j in sample_jobs]
        sample_table = figure(
            f"{direction} · 代表岗位", "技能最多的 5 个岗位示例。",
            exact_table(["岗位", "公司", "命中技能"], sample_rows),
        )

        charts = [company_pie, skill_bar]
        if skill_heat:
            charts.append(skill_heat)
        charts.append(sample_table)

        direction_sections.append(section(
            f"{direction}（{dir_count:,} 条）",
            grid(charts),
            f"覆盖 {len(dir_companies)} 家公司：" + "、".join(f"{c} {n}" for c, n in ranked(dir_companies, 5)),
        ))

    # 4. 转型建议
    mobile_rex = re.compile(r"android|安卓|鸿蒙|harmony|flutter|跨端|移动端|客户端", re.I)
    ai_dir_jobs = [j for j in all_jobs if j["direction"] == "算法 / AI / 大模型"]
    mobile_dir_jobs = [j for j in all_jobs if mobile_rex.search(j["title"] + " " + j["description"])]
    mobile_with_ai = [j for j in mobile_dir_jobs if j["direction"] == "算法 / AI / 大模型"]

    advice_rows = [
        ("算法 / AI / 大模型", len(ai_dir_jobs), share(len(ai_dir_jobs), total)),
        ("移动端岗位", len(mobile_dir_jobs), share(len(mobile_dir_jobs), total)),
        ("移动端 ∩ AI（转型窗口）", len(mobile_with_ai), share(len(mobile_with_ai), total)),
    ]
    advice_chart = figure(
        "转型窗口在哪里", "同时含移动端和 AI 技能的岗位是最佳切入点。",
        exact_table(["类别", "岗位数", "占比"], advice_rows),
    )

    # AI 方向需要补的技能
    ai_skills = ["大模型", "llm", "agent", "rag", "微调", "prompt", "向量", "embedding", "预训练", "强化学习", "多模态"]
    gap_rows = []
    for skill in ai_skills:
        rex = re.compile(re.escape(skill), re.I)
        in_mobile = sum(1 for j in mobile_dir_jobs if rex.search(j["description"] + " " + j["requirements"]))
        in_ai = sum(1 for j in ai_dir_jobs if rex.search(j["description"] + " " + j["requirements"]))
        mobile_rate = share(in_mobile, len(mobile_dir_jobs)) if mobile_dir_jobs else 0
        ai_rate = share(in_ai, len(ai_dir_jobs)) if ai_dir_jobs else 0
        gap_rows.append((skill, f"{in_mobile:,} ({mobile_rate:.1%})", f"{in_ai:,} ({ai_rate:.1%})", f"+{ai_rate - mobile_rate:.1%}"))
    gap_chart = figure(
        "转型需要补的 AI 技能", "在 AI 岗位中出现率高但在移动端岗位中出现率低的技能。",
        exact_table(["技能", "移动端覆盖率", "AI 岗位覆盖率", "缺口"], gap_rows),
    )

    advice_section = section("转型建议", grid([advice_chart, gap_chart]),
        "基于 13,000+ 条 JD 的数据；缺口越大越需要优先学。")

    # 数据口径
    method = section("数据口径", f"""
        <ul class="method">
          <li>8 家公司共 {total:,} 条 JD，按标题+正文关键词归入 {len(all_directions)} 个方向；
          同一 JD 只归入一个方向（按优先级从上到下匹配）。</li>
          <li>技能按 <code>config/skills_learning.json</code> 词表匹配；比例衡量词的提及。</li>
          <li>数据来自各公司官方招聘网站，ego lite 浏览器内同源只读采集。</li>
        </ul>
        <p class="sources"><a href="https://adrianandroid.github.io/boss-analysis/">全部专题报告入口</a></p>
    """)

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>岗位方向分析 · {escape(snapshot)}</title>
<meta name="description" content="8 家公司 13,000+ 条 JD 的岗位方向分布与技能需求分析。">
<style>{STYLES.read_text(encoding="utf-8")}</style>
<style>{THEME}</style>
<script defer src="../assets/echarts-6.0.0/echarts.min.js"></script>
</head>
<body>
<main class="page">
<a class="back" href="../../index.html">← 招聘分析首页</a>
{header}
{section("什么方向最火？", grid([pie_chart, dir_heatmap]),
    "按标题+正文关键词归类；同一 JD 只归入一个方向。")}
{"".join(direction_sections)}
{advice_section}
{method}
<footer class="report-footer">
  <span>岗位方向分析 · {escape(snapshot)} 快照</span>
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
    all_jobs, company_jobs = load_all()
    print(f"共 {len(all_jobs):,} 条 JD，{len(company_jobs)} 家公司")

    print("生成岗位方向分析报告...")
    html = build_report(all_jobs, company_jobs, args.date)
    out = ROOT / "reports" / args.date / "岗位方向分析.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"报告 → {out.relative_to(ROOT)}（{len(html.encode()) // 1024} KB）")


if __name__ == "__main__":
    main()
