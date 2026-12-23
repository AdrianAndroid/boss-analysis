"""Render the standalone Kuaishou report with every view visible in document order."""

from collections import Counter
from datetime import date, timedelta
from html import escape
from itertools import combinations
from pathlib import Path
import re

from kuaishou_report_charts import bar_rows, exact_table, figure, grid, heatmap, ranked, section, share

STYLES = Path(__file__).with_name("kuaishou_dashboard.css")
CHART_SCRIPT = Path(__file__).with_name("kuaishou_dashboard.js")
TECH = {"工程类", "算法类"}
METRICS = (("required", "任职要求"), ("hits", "JD 正文"), ("families", "技能族"))


def count_terms(jobs, key):
    return Counter(term for job in jobs for term in job[key])


def split_by(jobs, key):
    groups = {}
    for job in jobs:
        if value := job[key]:
            groups.setdefault(value, []).append(job)
    return dict(sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])))


def tagged(jobs, tags):
    return {
        label: [job for job in jobs if re.search(pattern, job["title"], re.I)]
        for label, pattern in tags.items()
    }


def row_values(counters, labels):
    return [(label, [counter[label] for counter in counters]) for label in labels]


def compact_terms(jobs, key, limit):
    terms = ranked(count_terms(jobs, key), limit)
    if not terms:
        return '<p class="muted">词表暂无命中</p>'
    return '<ul class="term-list">' + ''.join(
        f'<li>{escape(term)} <span>{count} · {share(count, len(jobs)):.1%}</span></li>'
        for term, count in terms
    ) + '</ul>'


def examples(jobs, limit):
    candidates = sorted(jobs, key=lambda job: (job["date"], job["title"]), reverse=True)
    links = []
    seen = set()
    for job in candidates:
        title = job["title"]
        if title in seen:
            continue
        seen.add(title)
        links.append(f'<li><a href="{escape(job["url"])}">{escape(title)}</a></li>')
        if len(links) == limit:
            break
    return '<ul class="examples">' + ''.join(links) + '</ul>'


def skill_breakdown(jobs, name):
    if not jobs:
        return f'<div class="skill-slice"><h4>{escape(name)}</h4><p class="muted">0 条 JD</p></div>'
    lists = ''.join(f'<h5>{label}</h5>{compact_terms(jobs, key, 15)}' for key, label in METRICS)
    return f'<div class="skill-slice"><h4>{escape(name)} <span>{len(jobs):,} 条</span></h4>{lists}</div>'


def profiles(roles, groups):
    cards = []
    for category, members in roles.items():
        slices = [skill_breakdown(members, "全部入口")]
        for cohort in groups:
            slices.append(skill_breakdown([job for job in members if job["cohort"] == cohort], cohort))
        cards.append(
            f'<article class="profile"><div class="profile-title"><h3>{escape(category)}</h3>'
            f'<span class="muted">{len(members):,} 条 JD</span></div>'
            f'<p class="minor-label">官网岗位示例</p>{examples(members, 3)}'
            f'<div class="skill-grid">{"".join(slices)}</div></article>'
        )
    return section("各岗位分别需要什么技能", ''.join(cards),
                   "覆盖全部官网职位类别。每块列出最多 15 项，数字为命中条数与该块 JD 覆盖率。"
                   "任职要求去除了显式「加分项」之后的内容，行内优先条件仍可能计入。")


def build_dashboard(groups, raw_counts, excluded, snapshot, directions, business_tags, recent):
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
    tech_share = [share(sum(job["category"] in TECH for job in sample), len(sample)) for sample in cohorts]
    top_roles = "、".join(f"{label} {len(roles[label]):,} 条" for label in role_names[:4])
    top_city, city_count = ranked(cities, 1)[0]
    kpis = [("纳入分析 JD", total), *zip(labels, bases)]
    kpi_cards = ''.join(f'<div><strong>{count:,}</strong><span>{escape(name)}</span></div>'
                        for name, count in kpis)
    header = (
        f'<header class="hero"><p class="eyebrow">快手官方招聘 · {escape(snapshot)} 快照</p>'
        '<h1>快手招聘专题</h1><p class="hero-subtitle">快手在招什么岗位，各岗位需要什么技能</p>'
        f'<div class="kpis">{kpi_cards}</div></header>'
    )
    findings = (
        '<div class="findings">'
        f'<div><strong>需求最大的岗位</strong><p>{escape(top_roles)}。</p></div>'
        f'<div><strong>校招偏工程与算法</strong><p>两类合计占应届 {tech_share[1]:.1%}、'
        f'留用实习 {tech_share[2]:.1%}、国内社招 {tech_share[0]:.1%}。</p></div>'
        f'<div><strong>{escape(top_city)}岗位最集中</strong><p>{city_count:,} 条 JD 标注{escape(top_city)}，'
        f'覆盖全部样本的 {share(city_count, total):.1%}。</p></div>'
        '</div>'
    )

    role_chart = figure("各类岗位有多少", "条长按 JD 数缩放，比例以全部 JD 为分母。",
                        bar_rows([(label, len(members)) for label, members in roles.items()], total))
    cohort_chart = figure("各招聘入口的岗位结构", "颜色按该入口内的职位类别占比加深。",
                          heatmap("官网类别", labels, row_values(role_counts[1:], role_names), bases))
    specialty = split_by(jobs, "speciality")
    specialty_counts = [Counter(job["speciality"] for job in sample) for sample in cohorts[1:]]
    specialty_chart = figure("校招二级方向", "按官网细分类别统计，占比以各校招入口的全部 JD 为分母。",
                             heatmap("二级方向", labels[1:], row_values(specialty_counts, specialty), bases[1:]))
    direction_groups = [tagged(sample, directions) for sample in samples]
    direction_order = sorted(directions, key=lambda label: -len(direction_groups[0][label]))
    direction_rows = [(label, [len(sample[label]) for sample in direction_groups]) for label in direction_order]
    direction_chart = figure("岗位标题中的技术方向", "按标题匹配，同一份 JD 可计入多个方向。",
                             heatmap("技术方向", all_labels, direction_rows, all_bases))
    demand = section("快手现在需要哪些岗位", grid([role_chart, cohort_chart, specialty_chart, direction_chart]))

    skill_counts = [count_terms(members, "hits") for members in samples]
    requirement_counts = count_terms(jobs, "required")
    top_skills = [term for term, _ in ranked(skill_counts[0], 24)]
    requirement_chart = figure("高频技能与任职要求覆盖", "同一技能在同一份 JD 中只计一次。", heatmap(
        "技能", ["JD 正文", "任职要求"], row_values([skill_counts[0], requirement_counts], top_skills),
        [total, total]))
    entry_skill_chart = figure("不同招聘入口的高频技能", "对比相同技能在各入口正文中的覆盖。",
                               heatmap("技能", labels, row_values(skill_counts[1:], top_skills), bases))
    families = [count_terms(members, "families") for members in samples]
    family_chart = figure("技能族覆盖", "命中一个技能族的任一词即计入，同一份 JD 可覆盖多个族。",
                          heatmap("技能族", all_labels, row_values(families, [name for name, _ in ranked(families[0])]),
                                  all_bases))
    common = set(top_skills[:18])
    joint = Counter(pair for job in jobs for pair in combinations(sorted(job["hits"] & common), 2))
    joint_chart = figure("经常一起出现的技能", "在全样本高频的 18 项技能中计算同一份 JD 内的共现。",
                         bar_rows([(" + ".join(pair), count) for pair, count in ranked(joint, 12)], total))
    role_skill_samples = {key: roles[key] for key in role_names[:6]}
    role_skill_sets = [count_terms(members, "required") for members in role_skill_samples.values()]
    role_skill_names = dict.fromkeys(name for counts in role_skill_sets for name, _ in ranked(counts, 4))
    role_skill_chart = figure("主要岗位的技能差异", "取各主要类别任职要求中的前 4 项并集，占比以该类别 JD 为分母。",
                              heatmap("技能", role_skill_samples, row_values(role_skill_sets, role_skill_names),
                                      [len(members) for members in role_skill_samples.values()]))
    role_skill_chart = f'<div class="wide">{role_skill_chart}</div>'

    specialty_rows = [
        (label, len(members), "、".join(f"{term}（{count}）"
                                      for term, count in ranked(count_terms(members, "required"), 5)) or "词表暂无命中")
        for label, members in specialty.items()
    ]
    specialty_skills = figure("校招细分方向的技能", "括号为该方向任职要求的命中条数。",
                              exact_table(["二级方向", "JD 数", "高频任职要求"], specialty_rows))
    direction_skill_rows = []
    for label in direction_order:
        members = direction_groups[0][label]
        terms = "、".join(f"{term}（{count}）" for term, count in ranked(count_terms(members, "required"), 6))
        direction_skill_rows.append((label, len(members), terms))
    direction_skills = figure("主要技术方向的技能", "从按标题识别的岗位中统计，括号为任职要求命中条数。",
                              exact_table(["技术方向", "JD 数", "高频任职要求"], direction_skill_rows))
    skills = section("技能需求总览", grid([
        role_skill_chart, direction_skills, specialty_skills, requirement_chart, entry_skill_chart, family_chart, joint_chart
    ]))

    city_counts = [Counter(city for job in sample for city in job["locations"]) for sample in samples]
    city_rows = row_values(city_counts, [name for name, _ in ranked(cities)])
    city_rows.append(("官网未显示地点", [sum(not job["locations"] for job in sample) for sample in samples]))
    city_chart = figure("各招聘入口覆盖的城市", "多地点 JD 会计入多个城市。", heatmap(
        "城市", all_labels, city_rows, all_bases))
    city_columns = list(ranked(cities, 6))
    city_roles = [(label, [sum(city in job["locations"] for job in members) for city, _ in city_columns])
                  for label, members in roles.items()]
    city_role_chart = figure("主要招聘城市 · 岗位结构", "选取 JD 覆盖最多的六个城市，占比以该城市的 JD 为分母。",
                             heatmap("官网类别", [city for city, _ in city_columns], city_roles,
                                     [count for _, count in city_columns]))
    campus_cities = {city for cohort in cohorts[1:] for job in cohort for city in job["locations"]}
    geography = section("在哪些城市招聘", grid([city_chart, city_role_chart]),
                        f"本期覆盖 {len(cities)} 个城市，国内社招覆盖 {len(city_counts[1])} 个，"
                        f"两个校招入口合计覆盖 {len(campus_cities)} 个。")

    businesses = tagged(jobs, business_tags)
    business_order = sorted(businesses, key=lambda label: -len(businesses[label]))
    group_counts = [tagged(sample, business_tags) for sample in cohorts]
    business_cohort = figure("各招聘入口的标题业务标签",
                             "标签来自标题，未显式标注的 JD 也保留在占比的分母中。快Star 为招聘项目。",
                             heatmap("业务或项目", all_labels,
                                     [(label, [len(businesses[label]), *[len(counts[label]) for counts in group_counts]])
                                      for label in business_order], all_bases))
    business_roles = [Counter(job["category"] for job in businesses[label]) for label in business_order]
    business_roles_plot = figure("各业务标签的岗位结构", "同一 JD 可以命中多个标签。颜色按该标签内的职位类别占比加深。",
                                 heatmap("官网类别", business_order, row_values(business_roles, role_names),
                                         [len(businesses[key]) for key in business_order]))
    business_skill_rows = [
        (label, len(businesses[label]),
         "、".join(f"{term}（{count}）" for term, count in ranked(count_terms(businesses[label], "required"), 6)))
        for label in business_order
    ]
    business_skills = figure("各业务标签对应的技能", "括号为该标签内任职要求中的命中条数。",
                             exact_table(["业务或项目", "JD 数", "高频任职要求"], business_skill_rows))
    business = section("业务与招聘项目", grid([business_cohort, business_roles_plot, business_skills]))

    def experience_label(job):
        value = job["experience"]
        return "数字原值" if value.isdigit() else value or "未标注"

    experience = Counter(map(experience_label, cohorts[0]))
    experience_chart = figure("社招工作年限分布", "按官网标签统计。仅显示数字的记录计入「数字原值」。",
                              bar_rows(ranked(experience), bases[0]))
    exp_role_names = [name for name in role_names if role_counts[1][name]][:8]
    exp_by_role = {name: Counter(experience_label(job) for job in roles[name] if job["cohort"] == labels[0])
                   for name in exp_role_names}
    experience_role_chart = figure("主要社招岗位 · 经验差异", "按各类别的社招 JD 归一。",
                                   heatmap("工作年限", exp_role_names, row_values(exp_by_role.values(),
                                           [label for label, _ in ranked(experience)]),
                                           [role_counts[1][name] for name in exp_role_names]))
    eligibility = section("社招需要多少工作经验", grid([experience_chart, experience_role_chart]))

    start = (date.fromisoformat(snapshot) - timedelta(days=29)).isoformat()
    fresh_rows = []
    for index, (label, members) in enumerate(groups.items()):
        updated = sum(start <= job["date"] <= snapshot for job in members)
        urgent = sum(job["priority"] for job in members)
        fresh_rows.append((label, "更新时间" if index == 0 else "发布日期", f"{updated} · {share(updated, len(members)):.1%}",
                           f"{urgent} · {share(urgent, len(members)):.1%}" if index else "—"))
    freshness = figure("近 30 天岗位与校招急招", f"日期范围为 {start} 至 {snapshot}。急招标签取自校招页面。",
                       exact_table(["入口", "官网日期字段", "近 30 天", "急招"], fresh_rows))
    finding, reading, scope, trend_charts = recent
    trend_intro = " ".join([finding, reading])
    trend_intro = re.sub(r"\*\*(.*?)\*\*", r"<strong>\1</strong>", escape(trend_intro))
    trend = section("最近哪些岗位更新集中", grid([*trend_charts, freshness]) +
                    f'<p class="section-note">{escape(scope)}</p>', trend_intro)
    method = section("数据口径与来源", f"""
        <ul class="method">
          <li>共采集 {sum(raw_counts.values()):,} 条去重 JD。排除官网标注「测试职位勿投」的 {excluded} 条，
          纳入 {total:,} 条。JD 数按详情链接统计，实际招聘人数未披露。</li>
          <li>社招来自官网「国内」列表；校招覆盖应届与留用实习。职位类别优先采用官网标签，只有内部编码时标为「官网未显示类别名」。</li>
          <li>技能按词表匹配，合并明确同义词。JD 正文覆盖职位描述和任职要求；任职要求覆盖仅匹配要求段落中显式「加分项」之前的文字。
          这些比例衡量词的提及，可能受同义词遗漏、语义歧义和文案详略影响。</li>
          <li>职位的上架、下架与刷新会改变快照。官网薪资字段无法一致比较。</li>
        </ul>
        <p class="sources"><a href="https://zhaopin.kuaishou.cn/#/official/social/?workLocationCode=domestic&amp;pageNum=1">快手国内社招官网</a>
        <a href="https://campus.kuaishou.cn/recruit/campus/e/#/campus/index/">快手校招官网</a></p>
    """)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>快手招聘专题 · {escape(snapshot)}</title>
<meta name="description" content="快手官方招聘 {escape(snapshot)} 快照分析：岗位结构、技能需求、城市与业务分布。">
<style>{STYLES.read_text(encoding="utf-8")}</style>
<script defer src="../assets/echarts-6.0.0/echarts.min.js"></script>
</head>
<body>
<main class="page">
<a class="back" href="../../index.html">← 招聘分析首页</a>
<a class="back" href="kuaishou-jd/">完整 JD 索引 →</a>
{header}{findings}{demand}{skills}{profiles(roles, groups)}{geography}{business}{eligibility}{trend}{method}
<footer class="report-footer">
  <span>快手招聘专题 · {escape(snapshot)} 快照</span>
  <span>数据来源：快手官方招聘官网 · 图表由 ECharts 渲染，离线可看</span>
</footer>
</main>
<script>{CHART_SCRIPT.read_text(encoding="utf-8")}</script>
</body>
</html>
"""
