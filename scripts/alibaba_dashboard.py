#!/usr/bin/env python3
"""阿里巴巴招聘专题 HTML 渲染。

图表原语、CSS 与前端脚本全部复用快手专题那一套（kuaishou_report_charts +
kuaishou_dashboard 的通用部分），本模块只负责阿里口径的分区、文案与主题色。
job 字典契约见 build_alibaba_report.parse_alibaba。
"""

from collections import Counter
from datetime import date, timedelta
from html import escape
from pathlib import Path

from kuaishou_report_charts import (
    bar_rows,
    exact_table,
    figure,
    grid,
    heatmap,
    ranked,
    section,
    share,
)
from kuaishou_dashboard import (
    STYLES,
    count_terms,
    profiles,
    row_values,
    split_by,
    tagged,
)

CHART_SCRIPT = Path(__file__).with_name("alibaba_dashboard.js")

# 阿里橙主题：覆盖共享 CSS 的墨绿变量与 Hero 配色。
THEME = """
:root{
  --accent:#ff6a00; --accent-strong:#e25600; --accent-soft:#fff0e6; --accent-tint:#ffd2b3;
}
body{
  background:
    radial-gradient(900px 460px at 88% -6%, rgba(255,138,61,.30), transparent 70%),
    radial-gradient(760px 380px at 4% 12%, rgba(255,226,207,.55), transparent 70%),
    var(--canvas);
}
.hero{
  background: linear-gradient(132deg, #2b1206 0%, #7a2e00 52%, #ff6a00 100%);
  box-shadow: 0 26px 60px -34px rgba(16, 42, 120, .85), inset 0 1px 0 rgba(255,255,255,.08);
}
.hero::before{ background: radial-gradient(circle, rgba(150,178,255,.40), transparent 68%); }
.hero::after{ background: radial-gradient(circle, rgba(74,116,255,.52), transparent 70%); }
.eyebrow{ color: #ffd9bf; background: rgba(255,255,255,.09); border-color: rgba(255,255,255,.18); }
.eyebrow::before{ background: #ffc399; box-shadow: 0 0 0 4px rgba(255,154,77,.22); }
h1{ background: linear-gradient(100deg, #ffffff 20%, #d6e0ff 100%); -webkit-background-clip: text; background-clip: text; color: transparent; }
.hero-subtitle{ color: #ffe6d5; }
.kpis{grid-template-columns:repeat(5,minmax(0,1fr));}
@media(max-width:900px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr));}}
.kpis div:first-child{
  background: linear-gradient(140deg, #ffe2cf 0%, #ffb37a 100%);
  border-color: transparent; color: #4a1d05;
}
.findings div::before{ background: linear-gradient(180deg, #ff8a3d, #ff6a00); }
.ks-figure h3::before, .report-section h2 .num, .minor-label{ accent-color: #ff6a00; }
"""


def _joint_pairs(jobs, common):
    from itertools import combinations
    return Counter(pair for job in jobs for pair in combinations(sorted(job["hits"] & common), 2))


def build_dashboard(groups, raw_counts, incomplete, snapshot, directions):
    jobs = [job for members in groups.values() for job in members]
    total = len(jobs)
    labels = list(groups)
    cohorts = list(groups.values())
    bases = list(map(len, cohorts))
    all_labels = ["全样本", *labels]
    all_bases = [total, *bases]
    samples = [jobs, *cohorts]

    roles = split_by(jobs, "category")
    role_names = list(roles)
    role_counts = [Counter(job["category"] for job in members) for members in samples]
    cities = Counter(city for job in jobs for city in job["locations"])
    tech_share = [share(sum("技术" in job["category"] for job in sample), len(sample)) for sample in cohorts]
    top_roles = "、".join(f"{label} {len(roles[label]):,} 条" for label in role_names[:4])
    top_city, city_count = ranked(cities, 1)[0] if cities else ("官网未显示", 0)

    direction_groups = [tagged(sample, directions) for sample in samples]
    direction_order = sorted(directions, key=lambda label: -len(direction_groups[0][label]))
    ai_count = len(direction_groups[0].get("大模型与生成式 AI", []))

    bg = Counter(job["org"] for job in jobs if job["org"])
    education = Counter(job["education"] for job in jobs if job["education"])
    experience = Counter((job["experience"] or "未标注") for job in cohorts[0])

    kpis = [("纳入分析 JD", total), *zip(labels, bases)]
    kpi_cards = "".join(
        f'<div><strong>{count:,}</strong><span>{escape(name)}</span></div>' for name, count in kpis
    )

    header = (
        f'<header class="hero"><p class="eyebrow">阿里巴巴官方招聘 · {escape(snapshot)} 快照</p>'
        "<h1>阿里巴巴招聘专题</h1>"
        '<p class="hero-subtitle">阿里社招、2027 届应届与两类实习在招什么岗位，各岗位需要什么技能</p>'
        f'<div class="kpis">{kpi_cards}</div></header>'
    )

    findings = (
        '<div class="findings">'
        f'<div><strong>需求最大的职位类别</strong><p>{escape(top_roles)}。</p></div>'
        f'<div><strong>技术类岗位占比</strong><p>社招 {tech_share[0]:.1%}、'
        f'2027 应届 {tech_share[1]:.1%}、日常实习 {tech_share[2]:.1%}、研究型实习 {tech_share[3]:.1%}。</p></div>'
        f'<div><strong>{escape(top_city)}岗位最集中</strong><p>{city_count:,} 条 JD 标注{escape(top_city)}，'
        f"覆盖全部样本的 {share(city_count, total):.1%}；标题命中「大模型/生成式 AI」的岗位 {ai_count:,} 条。</p></div>"
        "</div>"
    )

    # —— 岗位结构 ——
    role_chart = figure(
        "各类岗位有多少", "条长按 JD 数缩放，比例以全部 JD 为分母。",
        bar_rows([(label, len(members)) for label, members in roles.items()], total),
    )
    cohort_chart = figure(
        "各招聘渠道的岗位结构", "颜色按该渠道内的职位类别占比加深。",
        heatmap("官网类别", labels, row_values(role_counts[1:], role_names), bases),
    )
    direction_rows = [
        (label, [len(sample[label]) for sample in direction_groups]) for label in direction_order
    ]
    direction_chart = figure(
        "岗位标题中的技术方向", "按标题匹配，同一份 JD 可计入多个方向。",
        heatmap("技术方向", all_labels, direction_rows, all_bases),
    )
    demand = section(
        "阿里巴巴现在需要哪些岗位",
        grid([role_chart, cohort_chart, direction_chart]),
        "职位类别沿用阿里官网标签（技术 / 产品 / 运营 / 数据 / 设计 / 销售等）；技术方向由本专题按标题关键词归类。",
    )

    # —— 技能总览 ——
    skill_counts = [count_terms(members, "hits") for members in samples]
    requirement_counts = count_terms(jobs, "required")
    top_skills = [term for term, _ in ranked(skill_counts[0], 24)]
    requirement_chart = figure(
        "高频技能与任职要求覆盖", "同一技能在同一份 JD 中只计一次。",
        heatmap(
            "技能", ["JD 正文", "任职要求"],
            row_values([skill_counts[0], requirement_counts], top_skills), [total, total],
        ),
    )
    entry_skill_chart = figure(
        "不同招聘渠道的高频技能", "对比相同技能在各渠道正文中的覆盖。",
        heatmap("技能", labels, row_values(skill_counts[1:], top_skills), bases),
    )
    families = [count_terms(members, "families") for members in samples]
    family_chart = figure(
        "技能族覆盖", "命中一个技能族的任一词即计入，同一份 JD 可覆盖多个族。",
        heatmap(
            "技能族", all_labels,
            row_values(families, [name for name, _ in ranked(families[0])]), all_bases,
        ),
    )
    common = set(top_skills[:18])
    joint_chart = figure(
        "经常一起出现的技能", "在全样本高频的 18 项技能中计算同一份 JD 内的共现。",
        bar_rows([(" + ".join(pair), count) for pair, count in ranked(_joint_pairs(jobs, common), 12)], total),
    )
    role_skill_samples = {key: roles[key] for key in role_names[:6]}
    role_skill_sets = [count_terms(members, "required") for members in role_skill_samples.values()]
    role_skill_names = dict.fromkeys(name for counts in role_skill_sets for name, _ in ranked(counts, 4))
    role_skill_chart = figure(
        "主要岗位的技能差异", "取各主要类别任职要求中的前 4 项并集，占比以该类别 JD 为分母。",
        heatmap(
            "技能", role_skill_samples, row_values(role_skill_sets, role_skill_names),
            [len(members) for members in role_skill_samples.values()],
        ),
    )
    role_skill_chart = f'<div class="wide">{role_skill_chart}</div>'
    direction_skill_rows = []
    for label in direction_order:
        members = direction_groups[0][label]
        terms = "、".join(
            f"{term}（{count}）" for term, count in ranked(count_terms(members, "required"), 6)
        )
        direction_skill_rows.append((label, len(members), terms or "词表暂无命中"))
    direction_skills = figure(
        "主要技术方向的技能", "从按标题识别的岗位中统计，括号为任职要求命中条数。",
        exact_table(["技术方向", "JD 数", "高频任职要求"], direction_skill_rows),
    )
    skills = section("技能需求总览", grid([
        role_skill_chart, direction_skills, requirement_chart,
        entry_skill_chart, family_chart, joint_chart,
    ]))

    # —— 各岗位技能画像（复用快手专题的通用画像块） ——
    profiles_block = profiles(roles, groups)

    # —— 城市 ——
    city_rows = row_values(
        [Counter(city for job in sample for city in job["locations"]) for sample in samples],
        [name for name, _ in ranked(cities)],
    )
    city_rows.append(("官网未显示地点", [sum(not job["locations"] for job in sample) for sample in samples]))
    city_chart = figure(
        "各招聘渠道覆盖的城市", "多地点 JD 会计入多个城市。",
        heatmap("城市", all_labels, city_rows, all_bases),
    )
    city_columns = list(ranked(cities, 6))
    city_role_chart = figure(
        "主要招聘城市 · 岗位结构", "选取 JD 覆盖最多的六个城市，占比以该城市的 JD 为分母。",
        heatmap(
            "官网类别", [city for city, _ in city_columns],
            [(label, [sum(city in job["locations"] for job in members) for city, _ in city_columns])
             for label, members in roles.items()],
            [count for _, count in city_columns],
        ),
    )
    geography = section(
        "在哪些城市招聘", grid([city_chart, city_role_chart]),
        f"本期覆盖 {len(cities)} 个城市；工作地点为官网字段，部分 JD 同时标注多个城市。",
    )

    # —— 事业群组（BG） ——
    bg_block = ""
    if bg:
        bg_columns = [name for name, _ in ranked(bg, 8)]
        bg_bar = figure(
            "事业群组（BG）岗位量", "取 JD 标题/部门字段中出现最多的前 12 个 BG。",
            bar_rows(ranked(bg, 12), total),
        )
        bg_role_chart = figure(
            "各 BG 的岗位结构", "颜色按该 BG 内职位类别占比加深。",
            heatmap(
                "官网类别", bg_columns,
                [(label, [sum(job["org"] == bg_name for job in members) for bg_name in bg_columns])
                 for label, members in roles.items()],
                [bg[name] for name in bg_columns],
            ),
        )
        bg_skill_rows = []
        for bg_name in bg_columns:
            members = [job for job in jobs if job["org"] == bg_name]
            terms = "、".join(
                f"{term}（{count}）" for term, count in ranked(count_terms(members, "required"), 6)
            )
            bg_skill_rows.append((bg_name, len(members), terms or "词表暂无命中"))
        bg_skills = figure(
            "主要 BG 的高频任职要求", "括号为该 BG 内任职要求命中条数。",
            exact_table(["事业群组", "JD 数", "高频任职要求"], bg_skill_rows),
        )
        bg_block = section("事业群组（BG）分布", grid([bg_bar, bg_role_chart, bg_skills]))

    # —— 学历与经验 ——
    eligibility_parts = []
    if education:
        edu_names = [name for name, _ in ranked(education)]
        edu_bar = figure(
            "学历要求分布", "取官网学历字段；为空表示该 JD 未显式标注。",
            bar_rows(ranked(education), total),
        )
        edu_channel = figure(
            "各渠道的学历要求", "占比以该渠道全部 JD 为分母。",
            heatmap(
                "学历", labels,
                [(name, [sum(job["education"] == name for job in sample) for sample in cohorts])
                 for name in edu_names],
                bases,
            ),
        )
        eligibility_parts.extend([edu_bar, edu_channel])
    exp_bar = figure(
        "社招工作年限分布", "按官网工作年限标签统计；「未标注」包含空字段与不限年限。",
        bar_rows(ranked(experience), bases[0]),
    )
    eligibility_parts.append(exp_bar)
    eligibility = section("学历与工作经验要求", grid(eligibility_parts))

    # —— 近 30 天更新 ——
    as_of = date.fromisoformat(snapshot)
    start = (as_of - timedelta(days=29)).isoformat()
    fresh_rows = []
    date_fields = {"社招": "发布/更新时间", "2027应届": "发布日期", "日常实习": "发布日期", "研究型实习": "发布日期"}
    for label, members in groups.items():
        updated = sum(start <= job["date"] <= snapshot for job in members)
        fresh_rows.append((
            label, date_fields.get(label, "日期"),
            f"{updated:,} · {share(updated, len(members)):.1%}",
            f"{len(members):,}",
        ))
    freshness = section(
        "近 30 天更新的岗位",
        figure(
            "各渠道近 30 天仍在列的岗位", f"日期窗口 {start} 至 {snapshot}，按官网日期字段统计。",
            exact_table(["渠道", "官网日期字段", "窗口内 JD", "渠道总量"], fresh_rows),
        ),
        "更新时间可能由岗位刷新产生；窗口包含采集当天，当天可能尚未结束。",
    )

    # —— 数据口径 ——
    raw_total = sum(raw_counts.values())
    method = section("数据口径与来源", f"""
        <ul class="method">
          <li>共采集 {raw_total:,} 条去重 JD（社招 {raw_counts.get('社招', 0):,}、
          2027 届应届 {raw_counts.get('2027应届', 0):,}、日常实习 {raw_counts.get('日常实习', 0):,}、
          研究型实习 {raw_counts.get('研究型实习', 0):,}），纳入分析 {total:,} 条
          {("；其中 " + str(incomplete) + " 条正文不完整，仅计入计数") if incomplete else ""}。去重键为官网职位 id，链接按渠道区分。</li>
          <li>数据来自阿里巴巴招聘官网列表接口（社招与校招独立子域，每页 50 条串行翻页），列表响应已包含完整岗位职责与任职要求，
          无需逐条打开详情；采集在 ego lite 真实浏览器内以同源只读请求完成（匿名可访问，未使用登录凭据），
          请求间隔 3–6 秒并随机抖动，逐页落盘、支持断点续采；未读取或导出浏览器 cookie。</li>
          <li>四个渠道为社招、2027 届应届生、日常实习生、研究型实习生（阿里星与应届同批次，不单列）；
          日期统一取官网发布时间；职位类别、工作地点、学历、经验、BG/部门均为官网字段，多地点 JD 在城市统计中重复计入。</li>
          <li>技能按词表匹配并合并明确同义词，覆盖 JD 正文与任职要求；比例衡量词的提及，
          可能受同义词遗漏、语义歧义与文案详略影响。职位上架、下架与刷新会改变快照，招聘状态以官网为准。</li>
        </ul>
        <p class="sources">
          <a href="https://talent.alibaba.com/off-campus/position-list?lang=zh">阿里巴巴社招官网</a>
          <a href="https://campus-talent.alibaba.com/campus/index">阿里巴巴校园招聘</a>
          <a href="alibaba-jd/">完整 JD 索引（本专题）</a>
        </p>
    """)

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>阿里巴巴招聘专题 · {escape(snapshot)}</title>
<meta name="description" content="阿里巴巴官方招聘 {escape(snapshot)} 快照分析：社招、校招与实习的岗位结构、技能需求、城市与 BG 分布。">
<style>{STYLES.read_text(encoding="utf-8")}</style>
<style>{THEME}</style>
<script defer src="../assets/echarts-6.0.0/echarts.min.js"></script>
</head>
<body>
<main class="page">
<a class="back" href="../../index.html">← 招聘分析首页</a>
<a class="back" href="alibaba-jd/">完整 JD 索引 →</a>
{header}{findings}{demand}{skills}{profiles_block}{geography}{bg_block}{eligibility}{freshness}{method}
<footer class="report-footer">
  <span>阿里巴巴招聘专题 · {escape(snapshot)} 快照</span>
  <span>数据来源：阿里巴巴招聘官方网站 · 图表由 ECharts 渲染，离线可看</span>
</footer>
</main>
<script>{CHART_SCRIPT.read_text(encoding="utf-8")}</script>
</body>
</html>
"""
