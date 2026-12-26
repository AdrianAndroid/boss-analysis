#!/usr/bin/env python3
"""小米招聘专题 HTML 渲染。

图表原语、CSS 与前端脚本复用快手/阿里专题那一套（kuaishou_report_charts +
kuaishou_dashboard 的通用部分），本模块只负责小米口径的分区、文案与主题色。
job 字典契约见 build_xiaomi_report.parse_xiaomi。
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

CHART_SCRIPT = Path(__file__).with_name("xiaomi_dashboard.js")

# 小米橙主题（品牌色 #FF6900）：覆盖共享 CSS 的墨绿变量与 Hero 配色。
THEME = """
:root{
  --accent:#ff6900; --accent-strong:#e25600; --accent-soft:#fff1e8; --accent-tint:#ffd6bf;
}
body{
  background:
    radial-gradient(900px 460px at 88% -6%, rgba(255,105,0,.26), transparent 70%),
    radial-gradient(760px 380px at 4% 12%, rgba(255,224,205,.55), transparent 70%),
    var(--canvas);
}
.hero{
  background: linear-gradient(132deg, #1c1208 0%, #6b2a06 52%, #ff6900 100%);
  box-shadow: 0 26px 60px -34px rgba(120, 52, 0, .85), inset 0 1px 0 rgba(255,255,255,.08);
}
.hero::before{ background: radial-gradient(circle, rgba(255,190,120,.38), transparent 68%); }
.hero::after{ background: radial-gradient(circle, rgba(255,120,40,.42), transparent 70%); }
.eyebrow{ color: #ffdcc6; background: rgba(255,255,255,.09); border-color: rgba(255,255,255,.18); }
.eyebrow::before{ background: #ffc399; box-shadow: 0 0 0 4px rgba(255,154,77,.22); }
h1{ background: linear-gradient(100deg, #ffffff 20%, #ffe7d6 100%); -webkit-background-clip: text; background-clip: text; color: transparent; }
.hero-subtitle{ color: #ffe8da; }
.kpis{grid-template-columns:repeat(5,minmax(0,1fr));}
@media(max-width:900px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr));}}
.kpis div:first-child{
  background: linear-gradient(140deg, #ffe3d0 0%, #ffb071 100%);
  border-color: transparent; color: #431804;
}
.findings div::before{ background: linear-gradient(180deg, #ff8a3d, #ff6900); }
.ks-figure h3::before, .report-section h2 .num, .minor-label{ accent-color: #ff6900; }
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

    # 小米接口没有职位类别字段，一级部门是最接近的官网分类轴。
    roles = split_by(jobs, "category")
    role_names = list(roles)
    role_counts = [Counter(job["category"] for job in members) for members in samples]
    cities = Counter(city for job in jobs for city in job["locations"])
    top_roles = "、".join(f"{label} {len(roles[label]):,} 条" for label in role_names[:4])
    top_city, city_count = ranked(cities, 1)[0] if cities else ("官网未显示", 0)

    direction_groups = [tagged(sample, directions) for sample in samples]
    direction_order = sorted(directions, key=lambda label: -len(direction_groups[0][label]))
    ai_count = len(direction_groups[0].get("大模型与生成式 AI", []))
    tech_union = set()
    for members in direction_groups[0].values():
        tech_union.update(id(job) for job in members)
    tech_share = share(len(tech_union), total)

    education = Counter(job["education"] for job in jobs if job["education"])
    experience = Counter((job["experience"] or "未标注") for job in cohorts[0])

    kpis = [("纳入分析 JD", total), *zip(labels, bases)]
    kpi_cards = "".join(
        f'<div><strong>{count:,}</strong><span>{escape(name)}</span></div>' for name, count in kpis
    )

    header = (
        f'<header class="hero"><p class="eyebrow">小米官方招聘 · {escape(snapshot)} 快照</p>'
        "<h1>小米招聘专题</h1>"
        '<p class="hero-subtitle">小米社招、校招、实习与顶尖人才在招什么岗位，各岗位需要什么技能</p>'
        f'<div class="kpis">{kpi_cards}</div></header>'
    )

    findings = (
        '<div class="findings">'
        f'<div><strong>需求最大的部门</strong><p>{escape(top_roles)}。</p></div>'
        f'<div><strong>技术方向岗位占比</strong><p>按标题关键词归入任一技术方向的 JD 共 {len(tech_union):,} 条，'
        f"占全样本 {tech_share:.1%}；其中标题命中「大模型/生成式 AI」的岗位 {ai_count:,} 条。</p></div>"
        f'<div><strong>{escape(top_city)}岗位最集中</strong><p>{city_count:,} 条 JD 标注{escape(top_city)}，'
        f"覆盖全部样本的 {share(city_count, total):.1%}；小米岗位常同时标注多个城市。</p></div>"
        "</div>"
    )

    # —— 岗位结构 ——
    role_chart = figure(
        "各一级部门有多少岗位", "条长按 JD 数缩放，比例以全部 JD 为分母。",
        bar_rows([(label, len(members)) for label, members in roles.items()], total),
    )
    cohort_chart = figure(
        "各招聘渠道的部门结构", "颜色按该渠道内的部门占比加深。",
        heatmap("一级部门", labels, row_values(role_counts[1:], role_names), bases),
    )
    direction_rows = [
        (label, [len(sample[label]) for sample in direction_groups]) for label in direction_order
    ]
    direction_chart = figure(
        "岗位标题中的技术方向", "按标题匹配，同一份 JD 可计入多个方向。",
        heatmap("技术方向", all_labels, direction_rows, all_bases),
    )
    demand = section(
        "小米现在需要哪些岗位",
        grid([role_chart, cohort_chart, direction_chart]),
        "部门沿用小米官网一级部门字段（汽车部 / 手机部 / 中国区 / 生态链等）；技术方向由本专题按标题关键词归类。",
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
        "主要部门的技能差异", "取各主要部门任职要求中的前 4 项并集，占比以该部门 JD 为分母。",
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
        "主要招聘城市 · 部门结构", "选取 JD 覆盖最多的六个城市，占比以该城市的 JD 为分母。",
        heatmap(
            "一级部门", [city for city, _ in city_columns],
            [(label, [sum(city in job["locations"] for job in members) for city, _ in city_columns])
             for label, members in roles.items()],
            [count for _, count in city_columns],
        ),
    )
    geography = section(
        "在哪些城市招聘", grid([city_chart, city_role_chart]),
        f"本期覆盖 {len(cities)} 个城市；工作地点为官网字段，部分 JD 同时标注多个城市。",
    )

    # —— 学历与经验（接口无结构化字段，从任职要求文本提取） ——
    eligibility_parts = []
    if education:
        edu_names = [name for name, _ in ranked(education)]
        edu_bar = figure(
            "学历要求分布（文本提取）", "从任职要求中的学历关键词提取最低要求；为空表示未检出明确学历。",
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
        "社招工作年限分布（文本提取）", "从任职要求中的年限表述提取；「未标注」包含未写明年限的 JD。",
        bar_rows(ranked(experience), bases[0]),
    )
    eligibility_parts.append(exp_bar)
    eligibility = section("学历与工作经验要求", grid(eligibility_parts))

    # —— 近 30 天发布 ——
    as_of = date.fromisoformat(snapshot)
    start = (as_of - timedelta(days=29)).isoformat()
    fresh_rows = []
    for label, members in groups.items():
        updated = sum(start <= job["date"] <= snapshot for job in members if job["date"])
        fresh_rows.append((
            label, "官网发布日期",
            f"{updated:,} · {share(updated, len(members)):.1%}",
            f"{len(members):,}",
        ))
    freshness = section(
        "近 30 天发布的岗位",
        figure(
            "各渠道近 30 天仍在列的岗位", f"日期窗口 {start} 至 {snapshot}，按官网 publishTime 统计。",
            exact_table(["渠道", "日期字段", "窗口内 JD", "渠道总量"], fresh_rows),
        ),
        "发布日期由小米官网接口返回；窗口包含采集当天，当天可能尚未结束。",
    )

    # —— 数据口径 ——
    raw_total = sum(raw_counts.values())
    method = section("数据口径与来源", f"""
        <ul class="method">
          <li>四个渠道 checkpoint 原始记录合计 {raw_total:,} 条（社招 {raw_counts.get('社招', 0):,}、
          校招 {raw_counts.get('校招', 0):,}、实习 {raw_counts.get('实习', 0):,}、
          顶尖人才 {raw_counts.get('顶尖人才', 0):,}）；顶尖人才是校招的子集（官网 type=4 过滤，记录自身 type=2），
          按官网职位 id 全局去重后纳入分析 {total:,} 条
          {("；其中 " + str(incomplete) + " 条正文不完整，仅计入计数") if incomplete else ""}。</li>
          <li>数据来自小米招聘官网职位接口 <code>/website/api/agent/searchJobPage</code>（每页 100 条串行翻页，
          社招 type=1、校招 type=2、实习 type=3、顶尖人才 type=4），列表响应已包含完整岗位职责与任职要求，
          无需逐条打开详情；岗位详情页由飞书招聘托管（xiaomi.jobs.f.mioffice.cn）。</li>
          <li>小米官网前置 MiWAF，裸 curl 直接返回 403 拦截页；本次采集在 ego lite 真实浏览器内以同源只读请求完成
          （匿名可访问，未使用登录凭据，未读取或导出 cookie），请求间隔 3–6 秒并随机抖动，逐页原子落盘、支持断点续采；
          遇到风控响应立即停止并交人工确认，不自动重试或绕过。</li>
          <li>小米接口不提供结构化的职位类别、学历与经验字段：本专题以一级部门作为部门分类轴，
          学历与工作年限由任职要求文本正则提取（可能漏标或误判）；职位标题中的技术方向为本专题关键词归类，
          技能按 <code>config/skills_learning.json</code> 词表匹配并合并同义词，比例衡量词的提及，
          可能受同义词遗漏、语义歧义与文案详略影响。职位上架、下架与刷新会改变快照，招聘状态以官网为准。</li>
        </ul>
        <p class="sources">
          <a href="https://hr.xiaomi.com/website/opportunities.html">小米招聘官网 · 全部职位</a>
          <a href="https://xiaomi.jobs.f.mioffice.cn/">飞书招聘 · 小米职位详情域</a>
          <a href="xiaomi-jd/">完整 JD 索引（本专题）</a>
        </p>
    """)

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>小米招聘专题 · {escape(snapshot)}</title>
<meta name="description" content="小米官方招聘 {escape(snapshot)} 快照分析：社招、校招、实习与顶尖人才的岗位结构、技能需求、城市与部门分布。">
<style>{STYLES.read_text(encoding="utf-8")}</style>
<style>{THEME}</style>
<script defer src="../assets/echarts-6.0.0/echarts.min.js"></script>
</head>
<body>
<main class="page">
<a class="back" href="../../index.html">← 招聘分析首页</a>
<a class="back" href="xiaomi-jd/">完整 JD 索引 →</a>
{header}{findings}{demand}{skills}{profiles_block}{geography}{eligibility}{freshness}{method}
<footer class="report-footer">
  <span>小米招聘专题 · {escape(snapshot)} 快照</span>
  <span>数据来源：小米招聘官方网站（飞书招聘托管） · 图表由 ECharts 渲染，离线可看</span>
</footer>
</main>
<script>{CHART_SCRIPT.read_text(encoding="utf-8")}</script>
</body>
</html>
"""
