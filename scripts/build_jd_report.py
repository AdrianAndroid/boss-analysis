#!/usr/bin/env python3
"""京东招聘专题报告 + 双栏 JD 阅读器构建。

用法：
  python3 scripts/build_jd_report.py
  python3 scripts/build_jd_report.py --date 2026-12-26

输入：data/jd-{social,campus-present,campus-talent,campus-internship}/checkpoint.json
产出：
  reports/<date>/京东招聘专题.html
  reports/<date>/jd-jd/（index.html + reader.js + site.css + data/*.json）

口径：社招与校招/实习是两个不同源接口（zhaopin.jd.com / campus.jd.com），
按 id 全局去重；社招 id（positionId）与校招 id（publishId）命名空间不同，预期零重叠。
"""

import argparse
import json
import re
from collections import Counter, OrderedDict
from datetime import date, timedelta
from html import escape
from pathlib import Path

from build_kuaishou_report import ROOT, analyze, load_skills, normalized, read_json
from build_xiaomi_report import derive_education, derive_experience
from kuaishou_dashboard import STYLES, count_terms, profiles, row_values, split_by, tagged
from kuaishou_report_charts import (
    bar_rows, exact_table, figure, grid, heatmap, ranked, section, share,
)

CHART_SCRIPT = ROOT / "scripts" / "ai_startup_dashboard.js"
READER_TEMPLATE = ROOT / "scripts" / "bytedance_pages" / "index.html"
SNAPSHOT_DEFAULT = "2026-12-26"
SHARD_SIZE = 100
SOURCE_NAME = "京东招聘官网（zhaopin.jd.com + campus.jd.com）"

# (checkpoint 目录, 渠道名, 是否社招)
CHANNELS = (
    ("jd-social", "社招", True),
    ("jd-campus-present", "应届生", False),
    ("jd-campus-talent", "TGT专项", False),
    ("jd-campus-internship", "实习", False),
)

TITLE_DIRECTIONS = {
    "大模型 / AI / 算法": r"大模型|生成式|多模态|aigc|\bllm\b|agent|智能体|预训练|强化学习|\brl\b|机器学习|深度学习|计算机视觉|\bcv\b|自然语言|\bnlp\b|算法|数据挖掘|推荐|搜索|广告",
    "后端 / 平台 / 基础设施": r"后端|服务端|java|\bgo\b|python|c\+\+|分布式|云原生|平台|数据库|中间件|大数据|数据工程|数据开发|运维|devops|\bsre\b|架构|基础架构|中间件",
    "前端 / 客户端 / 移动端": r"前端|客户端|android|安卓|\bios\b|flutter|跨端|web 开发|全栈|游戏客户端|小程序",
    "测试 / 质量 / 安全": r"测试|质量|安全|渗透|漏洞|风控|审计",
    "产品 / 设计 / 运营 / 商业化": r"产品经理|产品策划|产品设计|设计师|\bui\b|\bux\b|交互|视觉设计|运营|市场|品牌|销售|商务|\bbd\b|商业化|增长|公关|媒介|供应链|采购|物流|仓储|配送",
    "数据 / 分析": r"数据分析|数据科学|商业分析|bi\b|报表|可视化|数据仓库|数仓",
}


# ---------------------------------------------------------------- 数据归并
def load_channel(dirname, cohort, is_social):
    path = ROOT / "data" / dirname / "checkpoint.json"
    snapshot = read_json(path)
    coverage = snapshot.get("coverage", {})
    records = snapshot.get("records", [])
    if not coverage.get("complete"):
        raise ValueError(f"快照尚未采集完成：{path}（{coverage.get('status')}）")
    if len(records) != coverage.get("unique_jds"):
        raise ValueError(f"快照数量与 coverage.unique_jds 不一致：{path}")
    ids = [str(r.get("id") or "") for r in records]
    if not all(ids) or len(set(ids)) != len(ids):
        raise ValueError(f"快照存在空 id 或渠道内重复 id：{path}")
    jobs = []
    for record in records:
        fields = record.get("fields") or {}
        title = (record.get("title") or "").strip()
        description = (record.get("description") or "").strip()
        requirements = (record.get("requirements") or "").strip()
        cities = list(record.get("cities") or [])
        if is_social:
            category = record.get("category") or "未分类"
            department = record.get("department") or ""
            experience = ""
            education = ""
        else:
            category = record.get("category") or fields.get("jobDirection") or "未分类"
            department = record.get("department") or fields.get("positionDept") or ""
            experience = fields.get("workYears") or ""
            education = fields.get("education") or ""
        # 社招接口无结构化学历/年限，从正文提取兜底
        if not education:
            education = derive_education(requirements) or derive_education(description)
        if not experience:
            experience = derive_experience(requirements) or derive_experience(description)
        speciality = " · ".join(x for x in [
            record.get("commitment"),
            "热门" if record.get("priority") else "",
            fields.get("planName", ""),
        ] if x)
        jobs.append({
            "cohort": cohort,
            "category": category,
            "speciality": speciality,
            "locations": set(cities),
            "experience": experience,
            "education": education,
            "date": record.get("publishTime") or "",
            "title": title,
            "url": record.get("url") or "",
            "description": normalized(description),
            "requirements": normalized(requirements),
            "priority": bool(record.get("priority")),
            "org": department,
            "recruit": record.get("commitment") or "",
        })
    return jobs, len(records)


def load_all():
    groups = OrderedDict()
    raw_counts = OrderedDict()
    seen = set()
    cross_duplicates = 0
    incomplete_body = 0

    for dirname, cohort, is_social in CHANNELS:
        jobs, raw_count = load_channel(dirname, cohort, is_social)
        raw_counts[cohort] = raw_count
        # 跨渠道去重（社招 positionId 与校招 publishId 命名空间不同，预期零重叠）
        deduped = []
        for job in jobs:
            key = job["url"] or f"{cohort}:{job['title']}"
            if key in seen:
                cross_duplicates += 1
                continue
            seen.add(key)
            if not job["description"] or not job["requirements"]:
                incomplete_body += 1
            deduped.append(job)
        groups[cohort] = deduped

    total_unique = sum(len(v) for v in groups.values())
    gate = {
        "unique": total_unique,
        "raw_total": sum(raw_counts.values()),
        "raw_counts": raw_counts,
        "cross_duplicates": cross_duplicates,
        "incomplete_body": incomplete_body,
    }
    return groups, gate


# ---------------------------------------------------------------- 报告渲染
THEME = """
:root{
  --accent:#e1251b; --accent-strong:#c41a12; --accent-soft:#fdeceb; --accent-tint:#ffc9c5;
  --chart-accent:#e1251b; --chart-accent-strong:#c41a12; --chart-accent-light:#ff8a80;
  --chart-accent-soft:#fdeceb; --chart-accent-rgb:225,37,27;
  --chart-ink:#1f1513; --chart-ink-soft:#4a3835; --chart-muted:#7a6560; --chart-line:#f2e8e6;
}
body{background:
  radial-gradient(900px 460px at 88% -6%, rgba(225,37,27,.18), transparent 70%),
  radial-gradient(760px 380px at 4% 12%, rgba(255,201,197,.5), transparent 70%), var(--canvas);}
.hero{background:linear-gradient(132deg,#1a0a08 0%,#7a1a12 55%,#e1251b 100%);
  box-shadow:0 26px 60px -34px rgba(120,20,15,.85), inset 0 1px 0 rgba(255,255,255,.08);}
.hero::before{background:radial-gradient(circle, rgba(255,160,150,.35), transparent 68%);}
.hero::after{background:radial-gradient(circle, rgba(255,100,80,.4), transparent 70%);}
.eyebrow{color:#ffd4d0;background:rgba(255,255,255,.09);border-color:rgba(255,255,255,.18);}
.eyebrow::before{background:#ffb3ad;box-shadow:0 0 0 4px rgba(255,140,130,.22);}
h1{background:linear-gradient(100deg,#ffffff 20%,#ffe0dc 100%);-webkit-background-clip:text;background-clip:text;color:transparent;}
.hero-subtitle{color:#ffe4e1;}
.kpis{grid-template-columns:repeat(5,minmax(0,1fr));}
@media(max-width:900px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr));}}
.kpis div:first-child{background:linear-gradient(140deg,#ffe0dc 0%,#ff9a90 100%);border-color:transparent;color:#5a100a;}
.findings div::before{background:linear-gradient(180deg,#ff6a5e,#e1251b);}
.ks-figure h3::before,.report-section h2 .num,.minor-label{accent-color:#e1251b;}
"""


def _joint_pairs(jobs, common):
    from itertools import combinations
    return Counter(pair for job in jobs for pair in combinations(sorted(job["hits"] & common), 2))


def build_dashboard(groups, gate, snapshot):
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
    top_roles = "、".join(f"{label} {len(roles[label]):,} 条" for label in role_names[:4]) or "官网未提供分类"
    top_city, city_count = ranked(cities, 1)[0] if cities else ("官网未显示", 0)

    direction_groups = [tagged(sample, TITLE_DIRECTIONS) for sample in samples]
    direction_order = sorted(TITLE_DIRECTIONS, key=lambda label: -len(direction_groups[0][label]))
    ai_count = len(direction_groups[0].get("大模型 / AI / 算法", []))
    tech_union = set()
    for members in direction_groups[0].values():
        tech_union.update(id(job) for job in members)
    tech_share = share(len(tech_union), total)

    education = Counter(job["education"] for job in jobs if job["education"])
    experience = Counter((job["experience"] or "未标注") for job in jobs if job["experience"])

    kpis = [("京东 JD", total), *zip(labels, bases)]
    kpi_cards = "".join(f'<div><strong>{count:,}</strong><span>{escape(name)}</span></div>' for name, count in kpis)
    header = (
        f'<header class="hero"><p class="eyebrow">京东官方招聘 · {escape(snapshot)} 快照</p>'
        "<h1>京东招聘专题</h1>"
        '<p class="hero-subtitle">京东社招、应届生、TGT 顶尖人才与实习在招什么岗位，各岗位需要什么技能</p>'
        f'<div class="kpis">{kpi_cards}</div></header>'
    )

    findings = (
        '<div class="findings">'
        f'<div><strong>最大的职位类别</strong><p>{escape(top_roles)}。</p></div>'
        f'<div><strong>技术方向岗位占比</strong><p>按标题关键词归入任一技术方向的 JD 共 {len(tech_union):,} 条，'
        f"占全样本 {tech_share:.1%}；其中大模型 / AI / 算法方向 {ai_count:,} 条。</p></div>"
        f'<div><strong>{escape(top_city)}岗位最集中</strong><p>{city_count:,} 条 JD 标注{escape(top_city)}，'
        f"覆盖全部样本的 {share(city_count, total):.1%}；京东岗位以省级地点标注为主。</p></div>"
        "</div>"
    )

    role_chart = figure(
        "各类别岗位有多少", "条长按 JD 数缩放，比例以全部 JD 为分母。",
        bar_rows([(label, len(members)) for label, members in roles.items()], total),
    )
    cohort_chart = figure(
        "各招聘渠道的类别结构", "颜色按该渠道内的类别占比加深。",
        heatmap("类别", labels, row_values(role_counts[1:], role_names), bases),
    )
    direction_rows = [(label, [len(sample[label]) for sample in direction_groups]) for label in direction_order]
    direction_chart = figure(
        "岗位标题中的技术方向", "按标题匹配，同一份 JD 可计入多个方向。",
        heatmap("技术方向", all_labels, direction_rows, all_bases),
    )
    demand = section(
        "京东现在需要哪些岗位",
        grid([role_chart, cohort_chart, direction_chart]),
        "类别沿用京东官网字段（社招 jobType 运营类/研发类等；校招 jobDirection 产品方向/技术方向等）；技术方向由本专题按标题关键词归类。",
    )

    skill_counts = [count_terms(members, "hits") for members in samples]
    requirement_counts = count_terms(jobs, "required")
    top_skills = [term for term, _ in ranked(skill_counts[0], 24)]
    requirement_chart = figure(
        "高频技能与任职要求覆盖", "同一技能在同一份 JD 中只计一次。",
        heatmap("技能", ["JD 正文", "任职要求"],
                row_values([skill_counts[0], requirement_counts], top_skills), [total, total]),
    )
    entry_skill_chart = figure(
        "不同招聘渠道的高频技能", "对比相同技能在各渠道正文中的覆盖。",
        heatmap("技能", labels, row_values(skill_counts[1:], top_skills), bases),
    )
    families = [count_terms(members, "families") for members in samples]
    family_chart = figure(
        "技能族覆盖", "命中一个技能族的任一词即计入，同一份 JD 可覆盖多个族。",
        heatmap("技能族", all_labels,
                row_values(families, [name for name, _ in ranked(families[0])]), all_bases),
    )
    common = set(top_skills[:18])
    joint = _joint_pairs(jobs, common)
    joint_chart = figure(
        "经常一起出现的技能", "在全样本高频的 18 项技能中计算同一份 JD 内的共现。",
        bar_rows([(" + ".join(pair), count) for pair, count in ranked(joint, 12)], total),
    )
    role_skill_samples = {key: roles[key] for key in role_names[:6]}
    role_skill_sets = [count_terms(members, "required") for members in role_skill_samples.values()]
    role_skill_names = dict.fromkeys(name for counts in role_skill_sets for name, _ in ranked(counts, 4))
    role_skill_html = figure(
        "主要类别的技能差异", "取各主要类别任职要求中的前 4 项并集，占比以该类别 JD 为分母。",
        heatmap("技能", role_skill_samples, row_values(role_skill_sets, role_skill_names),
                [len(members) for members in role_skill_samples.values()]),
    )
    role_skill_chart = f'<div class="wide">{role_skill_html}</div>'
    direction_skill_rows = []
    for label in direction_order:
        members = direction_groups[0][label]
        terms = "、".join(f"{term}（{count}）" for term, count in ranked(count_terms(members, "required"), 6))
        direction_skill_rows.append((label, len(members), terms or "词表暂无命中"))
    direction_skills = figure(
        "主要技术方向的技能", "从按标题识别的岗位中统计，括号为任职要求命中条数。",
        exact_table(["技术方向", "JD 数", "高频任职要求"], direction_skill_rows),
    )
    skills = section("技能需求总览", grid([
        role_skill_chart, direction_skills, requirement_chart,
        entry_skill_chart, family_chart, joint_chart,
    ]))

    profiles_block = profiles(roles, labels)

    city_rows = row_values(
        [Counter(city for job in sample for city in job["locations"]) for sample in samples],
        [name for name, _ in ranked(cities)],
    )
    city_rows.append(("官网未显示地点", [sum(not job["locations"] for job in sample) for sample in samples]))
    city_chart = figure(
        "各招聘渠道覆盖的城市", "多地点 JD 会计入多个城市；京东以省级地点标注为主。",
        heatmap("城市", all_labels, city_rows, all_bases),
    )
    city_columns = list(ranked(cities, 6))
    city_role_chart = figure(
        "主要招聘城市 · 类别结构", "选取 JD 覆盖最多的六个城市，占比以该城市 JD 为分母。",
        heatmap("类别", [city for city, _ in city_columns],
                [(label, [sum(city in job["locations"] for job in members) for city, _ in city_columns])
                 for label, members in roles.items()],
                [count for _, count in city_columns]),
    )
    geography = section(
        "在哪些城市招聘", grid([city_chart, city_role_chart]),
        f"本期覆盖 {len(cities)} 个城市/省份；工作地点为官网字段，部分 JD 同时标注多个城市。",
    )

    eligibility = []
    if education:
        eligibility.append(figure(
            "学历要求分布", "校招接口返回结构化学历字段；社招从任职要求文本提取。",
            bar_rows(ranked(education), total),
        ))
    if experience:
        eligibility.append(figure(
            "工作年限分布", "校招接口返回结构化年限字段；社招从任职要求文本提取。",
            bar_rows(ranked(experience), bases[0]),
        ))
    eligibility_section = section("学历与工作经验要求", grid(eligibility)) if eligibility else ""

    as_of = date.fromisoformat(snapshot)
    start = (as_of - timedelta(days=29)).isoformat()
    fresh_rows = []
    for label, members in groups.items():
        updated = sum(start <= job["date"] <= snapshot for job in members if job["date"])
        fresh_rows.append((label, "官网发布日期", f"{updated:,} · {share(updated, len(members)):.1%}", f"{len(members):,}"))
    freshness = section(
        "近 30 天发布的岗位",
        figure("各渠道近 30 天仍在列的岗位", f"日期窗口 {start} 至 {snapshot}，按官网发布日期统计。",
               exact_table(["渠道", "日期字段", "窗口内 JD", "渠道总量"], fresh_rows)),
        "发布日期由京东官网返回；窗口包含采集当天，当天可能尚未结束。",
    )

    raw_note = "、".join(f"{name} {count:,}" for name, count in gate["raw_counts"].items())
    method = section("数据口径与来源", f"""
        <ul class="method">
          <li>四个渠道原始记录合计 {gate['raw_total']:,} 条（{escape(raw_note)}），
          跨渠道按职位 id 去重 {gate['cross_duplicates']} 条，纳入分析 <strong>{total:,}</strong> 条；
          正文不完整 {gate['incomplete_body']} 条（报告保留计数，JD 阅读器跳过缺正文条目）。</li>
          <li>社招来自 <code>zhaopin.jd.com/web/job/job_list</code>（form-urlencoded POST，pageSize≤100，响应纯数组），
          校招/实习/TGT 来自 <code>campus.jd.com/api/wx/position/page</code>（JSON POST，body 需 parameter 包裹，pageSize≤40，
          响应 {{success, body:{{totalNumber, items[]}}}}）；两个不同源接口均在 ego lite 真实浏览器页面上下文内同源 fetch，
          匿名可访问，未使用登录凭据，未读取或导出 cookie。列表响应已包含完整岗位职责与任职要求，无需逐条打开详情。</li>
          <li>社招以省级地点标注（如 湖北省），校招以城市标注（如 北京市）；社招无结构化学历/年限字段，从任职要求文本正则提取；
          校招接口返回 education/workYears 结构化字段。技能按 <code>config/skills_learning.json</code> 词表匹配并合并同义词，
          比例衡量词的提及，可能受同义词遗漏、语义歧义与文案详略影响。职位上架、下架与刷新会改变快照，招聘状态以官网为准。</li>
        </ul>
        <p class="sources">
          <a href="https://zhaopin.jd.com/">京东社会招聘</a>
          <a href="https://campus.jd.com/">京东校园招聘</a>
          <a href="jd-jd/">完整 JD 索引（本专题）</a>
        </p>
    """)

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>京东招聘专题 · {escape(snapshot)}</title>
<meta name="description" content="京东官方招聘 {escape(snapshot)} 快照：社招、应届生、TGT 顶尖人才与实习的岗位结构、技能需求、城市与任职要求分析。">
<style>{STYLES.read_text(encoding="utf-8")}</style>
<style>{THEME}</style>
<script defer src="../assets/echarts-6.0.0/echarts.min.js"></script>
</head>
<body>
<main class="page">
<a class="back" href="../../index.html">← 招聘分析首页</a>
<a class="back" href="jd-jd/">完整 JD 索引 →</a>
{header}{findings}{demand}{skills}{profiles_block}{geography}{eligibility_section}{freshness}{method}
<footer class="report-footer">
  <span>京东招聘专题 · {escape(snapshot)} 快照</span>
  <span>数据来源：京东招聘官方网站 · 图表由 ECharts 渲染，离线可看</span>
</footer>
</main>
<script>{CHART_SCRIPT.read_text(encoding="utf-8")}</script>
</body>
</html>
"""


# ---------------------------------------------------------------- JD 阅读器
READER_THEME = (
    '<link rel="stylesheet" href="site.css">\n'
    '<style>:root{--bg:#fff7f6;--ink:#1f1513;--muted:#7a6560;--line:#f2e8e6;'
    '--accent:#c41a12;--tint:#fdeceb;}'
    '.hero{border-color:#ffc9c5;background:linear-gradient(140deg,#fdeceb 0%,#fff9f8 60%,#ffe4e1 100%);}'
    ':focus-visible{outline-color:#e1251b;}'
    '.job-card[aria-current="true"],.job-card:hover{color:#c41a12;}</style>'
)


def build_reader(groups, snapshot):
    report_dir = ROOT / "reports" / snapshot
    reader_dir = report_dir / "jd-jd"
    directory = reader_dir / "data"
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.glob("jd-*.json"):
        old.unlink()

    rows, bodies, skipped = [], {}, []
    seen_keys = set()
    cohort_counts = Counter()

    # 重新从 checkpoint 读取（保留 id/url/code 等阅读器需要的字段）
    for dirname, cohort, is_social in CHANNELS:
        path = ROOT / "data" / dirname / "checkpoint.json"
        snapshot_data = read_json(path)
        for record in snapshot_data.get("records", []):
            title = (record.get("title") or "").strip()
            description = (record.get("description") or "").strip()
            requirements = (record.get("requirements") or "").strip()
            url = record.get("url") or ""
            post_id = str(record.get("postId") or record.get("id") or "")
            key = f"jd-{record.get('id') or post_id}"
            if not title or not url or not post_id:
                skipped.append((cohort, title or post_id, "缺少标题/链接/id")); continue
            if not description:
                skipped.append((cohort, title, "缺少正文")); continue
            if key in seen_keys:
                skipped.append((cohort, title, "键冲突")); continue
            seen_keys.add(key)

            fields = record.get("fields") or {}
            cities = list(record.get("cities") or [])
            date_text = record.get("publishTime") or ""
            category = record.get("category") or "未分类"
            commitment = record.get("commitment") or cohort
            priority = bool(record.get("priority"))
            speciality = " · ".join(x for x in [
                commitment, "热门" if priority else None, fields.get("planName") or None,
            ] if x)
            education = fields.get("education") or derive_education(requirements) or derive_education(description)
            experience = fields.get("workYears") or derive_experience(requirements) or derive_experience(description)
            employment = " · ".join(x for x in [education, experience] if x)
            public_id = record.get("code") or post_id

            part = len(rows) // SHARD_SIZE + 1
            rows.append([key, title, category, speciality, cohort, cities, date_text, part, public_id])
            bodies.setdefault(part, {})[key] = [
                description, requirements, employment, SOURCE_NAME, url,
            ]
            cohort_counts[cohort] += 1

    for part, shard in bodies.items():
        (directory / f"jd-{part:03d}.json").write_text(
            json.dumps(shard, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    by_group = " · ".join(f"{name} {count:,} 条" for name, count in cohort_counts.items())
    skip_note = f" 另跳过 {len(skipped)} 条正文不完整记录。" if skipped else ""
    (directory / "index.json").write_text(json.dumps({
        "snapshot": snapshot,
        "count": len(rows),
        "rows": rows,
        "dateLabel": "官网发布日期",
        "scopeNote": (
            f"快照日期 {snapshot} · 社招来自 zhaopin.jd.com、校招/实习/TGT 来自 campus.jd.com，"
            f"按职位 id 去重发布 {len(rows):,} 条（{by_group}）。"
            "列表接口已包含完整岗位职责与任职要求。" + skip_note
        ),
    }, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    template = READER_TEMPLATE.read_text(encoding="utf-8")
    replacements = {
        "来源为字节跳动社招官网快照。发布日期为空表示采集源未显示该字段。分析方向是本专题归类，官网类别单独保留。":
            "来源为京东招聘官网快照（社招 zhaopin.jd.com + 校招/实习/TGT campus.jd.com，"
            "ego lite 浏览器内同源只读采集，匿名访问，未导出登录态）。"
            "日期取官网发布日期；招聘渠道是本专题归类，类别沿用官网字段（社招 jobType / 校招 jobDirection）。",
        '<link rel="stylesheet" href="site.css">': READER_THEME,
        "字节跳动社招": "京东招聘",
        "__SNAPSHOT__": snapshot,
        "__JD_COUNT__": f"{len(rows):,}",
        'href="../字节岗位需求与门槛.html">岗位需求与门槛分析':
            'href="../京东招聘专题.html">京东招聘专题',
        "搜索职位、方向或职位 ID": "搜索职位、类别、渠道或职位 ID",
        "例如：推理、客户端、7719456259843475717": "例如：算法、供应链、JDZP00000000270249",
        '<label>职位类别<select id="category"><option value="">全部类别</option></select></label>':
            '<label>职位类别<select id="category"><option value="">全部类别</option></select></label>',
        '<label>分析方向<select id="direction"><option value="">全部方向</option></select></label>':
            '<label>招聘渠道<select id="direction"><option value="">全部渠道</option></select></label>',
    }
    for original, replacement in replacements.items():
        if original not in template:
            raise ValueError(f"共享模板缺少预期文本：{original[:60]}")
        template = template.replace(original, replacement)
    if "__SNAPSHOT__" in template or "__JD_COUNT__" in template:
        raise ValueError("模板占位符未完全替换")
    reader_dir.mkdir(parents=True, exist_ok=True)
    (reader_dir / "index.html").write_text(template, encoding="utf-8")
    for name in ("reader.js", "site.css"):
        (reader_dir / name).write_bytes((READER_TEMPLATE.parent / name).read_bytes())

    print(f"阅读器 {len(rows):,} 条 · {by_group} · {len(bodies)} 分片 · 跳过 {len(skipped)}")
    for item in skipped[:8]:
        print("  SKIP", item)
    return len(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=SNAPSHOT_DEFAULT)
    args = parser.parse_args()

    groups, gate = load_all()
    print("渠道原始：" + " · ".join(f"{name} {count:,}" for name, count in gate["raw_counts"].items()))
    print(f"去重后 {gate['unique']:,} · 跨渠道重复 {gate['cross_duplicates']} · 正文不完整 {gate['incomplete_body']}")

    all_jobs = [job for members in groups.values() for job in members]
    analyze(all_jobs, load_skills())

    html = build_dashboard(groups, gate, args.date)
    out = ROOT / "reports" / args.date / "京东招聘专题.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"报告 → {out.relative_to(ROOT)}（{len(html.encode()) // 1024} KB）")

    build_reader(groups, args.date)


if __name__ == "__main__":
    main()
