#!/usr/bin/env python3
"""腾讯/网易/美团招聘专题报告 + 双栏 JD 阅读器构建（三家共用）。

用法：
  python3 scripts/build_cn_public_reports.py tencent
  python3 scripts/build_cn_public_reports.py netease
  python3 scripts/build_cn_public_reports.py meituan
  python3 scripts/build_cn_public_reports.py all

输入：data/cn-public-{tencent,netease,meituan}/checkpoint.json
产出：reports/<date>/<公司>招聘专题.html + reports/<date>/<公司>-jd/
"""

import argparse
import json
import re
from collections import Counter, OrderedDict
from datetime import date, timedelta
from html import escape
from html.parser import HTMLParser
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

TITLE_DIRECTIONS = {
    "大模型 / AI / 算法": r"大模型|生成式|多模态|\bllm\b|agent|智能体|预训练|强化学习|\brl\b|机器学习|深度学习|计算机视觉|\bcv\b|自然语言|\bnlp\b|算法|数据挖掘|推荐|搜索|广告|风控模型",
    "后端 / 平台 / 基础设施": r"后端|服务端|java|\bgo\b|python|c\+\+|分布式|云原生|平台|数据库|中间件|大数据|数据工程|数据开发|运维|devops|\bsre\b|架构|基础架构|存储|网络",
    "前端 / 客户端 / 移动端": r"前端|客户端|android|安卓|\bios\b|flutter|跨端|web 开发|全栈|游戏客户端|小程序|鸿蒙",
    "测试 / 质量 / 安全": r"测试|质量|安全|渗透|漏洞|风控|审计",
    "产品 / 设计 / 运营 / 商业化": r"产品经理|产品策划|产品设计|设计师|\bui\b|\bux\b|交互|视觉设计|运营|市场|品牌|销售|商务|\bbd\b|商业化|增长|公关|媒介|供应链|物流|仓储|配送|内容",
    "数据 / 分析": r"数据分析|数据科学|商业分析|\bbi\b|报表|可视化|数据仓库|数仓",
}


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


# ---------------------------------------------------------------- 公司档案
PROFILES = {
    "tencent": {
        "company": "腾讯",
        "short": "腾讯",
        "report_file": "腾讯招聘专题.html",
        "reader_dir": "tencent-jd",
        "reader_title": "腾讯招聘",
        "source_name": "腾讯招聘官网（careers.tencent.com）",
        "official_url": "https://careers.tencent.com/",
        "official_label": "腾讯招聘官网",
        "dir": "cn-public-tencent",
        "theme": """
:root{
  --accent:#0052d9; --accent-strong:#003fa8; --accent-soft:#eef3ff; --accent-tint:#c9d8ff;
  --chart-accent:#0052d9; --chart-accent-strong:#003fa8; --chart-accent-light:#6b9bff;
  --chart-accent-soft:#eef3ff; --chart-accent-rgb:0,82,217;
  --chart-ink:#141a2e; --chart-ink-soft:#3a4566; --chart-muted:#6b7594; --chart-line:#e4e9f8;
}
body{background:
  radial-gradient(900px 460px at 88% -6%, rgba(0,82,217,.2), transparent 70%),
  radial-gradient(760px 380px at 4% 12%, rgba(201,216,255,.5), transparent 70%), var(--canvas);}
.hero{background:linear-gradient(132deg,#0a0e1f 0%,#003fa8 55%,#0052d9 100%);
  box-shadow:0 26px 60px -34px rgba(0,40,140,.85), inset 0 1px 0 rgba(255,255,255,.08);}
.hero::before{background:radial-gradient(circle, rgba(120,160,255,.35), transparent 68%);}
.hero::after{background:radial-gradient(circle, rgba(60,120,255,.4), transparent 70%);}
.eyebrow{color:#c9d8ff;background:rgba(255,255,255,.09);border-color:rgba(255,255,255,.18);}
.eyebrow::before{background:#8aadff;box-shadow:0 0 0 4px rgba(80,140,255,.22);}
h1{background:linear-gradient(100deg,#ffffff 20%,#c9d8ff 100%);-webkit-background-clip:text;background-clip:text;color:transparent;}
.hero-subtitle{color:#d4dfff;}
.kpis{grid-template-columns:repeat(2,minmax(0,1fr));}
.kpis div:first-child{background:linear-gradient(140deg,#d4dfff 0%,#8aadff 100%);border-color:transparent;color:#0a1a55;}
.findings div::before{background:linear-gradient(180deg,#6b9bff,#0052d9);}
.ks-figure h3::before,.report-section h2 .num,.minor-label{accent-color:#0052d9;}
""",
    },
    "netease": {
        "company": "网易",
        "short": "网易",
        "report_file": "网易招聘专题.html",
        "reader_dir": "netease-jd",
        "reader_title": "网易招聘",
        "source_name": "网易招聘官网（hr.163.com）",
        "official_url": "https://hr.163.com/",
        "official_label": "网易招聘官网",
        "dir": "cn-public-netease",
        "theme": """
:root{
  --accent:#d43c33; --accent-strong:#b52e26; --accent-soft:#fdeceb; --accent-tint:#ffc9c5;
  --chart-accent:#d43c33; --chart-accent-strong:#b52e26; --chart-accent-light:#ff8a80;
  --chart-accent-soft:#fdeceb; --chart-accent-rgb:212,60,51;
  --chart-ink:#1f1513; --chart-ink-soft:#4a3835; --chart-muted:#7a6560; --chart-line:#f2e8e6;
}
body{background:
  radial-gradient(900px 460px at 88% -6%, rgba(212,60,51,.18), transparent 70%),
  radial-gradient(760px 380px at 4% 12%, rgba(255,201,197,.5), transparent 70%), var(--canvas);}
.hero{background:linear-gradient(132deg,#1a0a08 0%,#8a2018 55%,#d43c33 100%);
  box-shadow:0 26px 60px -34px rgba(120,20,15,.85), inset 0 1px 0 rgba(255,255,255,.08);}
.hero::before{background:radial-gradient(circle, rgba(255,160,150,.35), transparent 68%);}
.hero::after{background:radial-gradient(circle, rgba(255,100,80,.4), transparent 70%);}
.eyebrow{color:#ffd4d0;background:rgba(255,255,255,.09);border-color:rgba(255,255,255,.18);}
.eyebrow::before{background:#ffb3ad;box-shadow:0 0 0 4px rgba(255,140,130,.22);}
h1{background:linear-gradient(100deg,#ffffff 20%,#ffe0dc 100%);-webkit-background-clip:text;background-clip:text;color:transparent;}
.hero-subtitle{color:#ffe4e1;}
.kpis{grid-template-columns:repeat(2,minmax(0,1fr));}
.kpis div:first-child{background:linear-gradient(140deg,#ffe0dc 0%,#ff9a90 100%);border-color:transparent;color:#5a100a;}
.findings div::before{background:linear-gradient(180deg,#ff6a5e,#d43c33);}
.ks-figure h3::before,.report-section h2 .num,.minor-label{accent-color:#d43c33;}
""",
    },
    "meituan": {
        "company": "美团",
        "short": "美团",
        "report_file": "美团招聘专题.html",
        "reader_dir": "meituan-jd",
        "reader_title": "美团招聘",
        "source_name": "美团招聘官网（zhaopin.meituan.com）",
        "official_url": "https://zhaopin.meituan.com/",
        "official_label": "美团招聘官网",
        "dir": "cn-public-meituan",
        "theme": """
:root{
  --accent:#ffc300; --accent-strong:#e6a800; --accent-soft:#fff8e0; --accent-tint:#ffe899;
  --chart-accent:#ffc300; --chart-accent-strong:#e6a800; --chart-accent-light:#ffe066;
  --chart-accent-soft:#fff8e0; --chart-accent-rgb:255,195,0;
  --chart-ink:#1f1a08; --chart-ink-soft:#4a4020; --chart-muted:#7a7040; --chart-line:#f2eed0;
}
body{background:
  radial-gradient(900px 460px at 88% -6%, rgba(255,195,0,.15), transparent 70%),
  radial-gradient(760px 380px at 4% 12%, rgba(255,232,153,.5), transparent 70%), var(--canvas);}
.hero{background:linear-gradient(132deg,#1a1508 0%,#8a7000 55%,#ffc300 100%);
  box-shadow:0 26px 60px -34px rgba(100,80,0,.85), inset 0 1px 0 rgba(255,255,255,.08);}
.hero::before{background:radial-gradient(circle, rgba(255,230,150,.35), transparent 68%);}
.hero::after{background:radial-gradient(circle, rgba(255,200,50,.4), transparent 70%);}
.eyebrow{color:#fff0c0;background:rgba(255,255,255,.09);border-color:rgba(255,255,255,.18);}
.eyebrow::before{background:#ffe066;box-shadow:0 0 0 4px rgba(255,200,50,.22);}
h1{background:linear-gradient(100deg,#ffffff 20%,#fff0c0 100%);-webkit-background-clip:text;background-clip:text;color:transparent;}
.hero-subtitle{color:#fff4d0;}
.kpis{grid-template-columns:repeat(2,minmax(0,1fr));}
.kpis div:first-child{background:linear-gradient(140deg,#fff0c0 0%,#ffe066 100%);border-color:transparent;color:#4a3a00;}
.findings div::before{background:linear-gradient(180deg,#ffe066,#ffc300);}
.ks-figure h3::before,.report-section h2 .num,.minor-label{accent-color:#ffc300;}
""",
    },
}

READER_THEMES = {
    "tencent": (
        '<link rel="stylesheet" href="site.css">\n'
        '<style>:root{--bg:#f5f7ff;--ink:#141a2e;--muted:#6b7594;--line:#e4e9f8;'
        '--accent:#003fa8;--tint:#eef3ff;}'
        '.hero{border-color:#c9d8ff;background:linear-gradient(140deg,#eef3ff 0%,#f8f9ff 60%,#d4dfff 100%);}'
        ':focus-visible{outline-color:#0052d9;}'
        '.job-card[aria-current="true"],.job-card:hover{color:#003fa8;}</style>'
    ),
    "netease": (
        '<link rel="stylesheet" href="site.css">\n'
        '<style>:root{--bg:#fff7f6;--ink:#1f1513;--muted:#7a6560;--line:#f2e8e6;'
        '--accent:#b52e26;--tint:#fdeceb;}'
        '.hero{border-color:#ffc9c5;background:linear-gradient(140deg,#fdeceb 0%,#fff9f8 60%,#ffe4e1 100%);}'
        ':focus-visible{outline-color:#d43c33;}'
        '.job-card[aria-current="true"],.job-card:hover{color:#b52e26;}</style>'
    ),
    "meituan": (
        '<link rel="stylesheet" href="site.css">\n'
        '<style>:root{--bg:#fffcf0;--ink:#1f1a08;--muted:#7a7040;--line:#f2eed0;'
        '--accent:#e6a800;--tint:#fff8e0;}'
        '.hero{border-color:#ffe899;background:linear-gradient(140deg,#fff8e0 0%,#fffcf0 60%,#fff0c0 100%);}'
        ':focus-visible{outline-color:#ffc300;}'
        '.job-card[aria-current="true"],.job-card:hover{color:#e6a800;}</style>'
    ),
}


# ---------------------------------------------------------------- 数据归并
def load_company(key, allow_partial=False):
    profile = PROFILES[key]
    path = ROOT / "data" / profile["dir"] / "checkpoint.json"
    snapshot = read_json(path)
    coverage = snapshot.get("coverage", {})
    records = snapshot.get("records", [])
    if not coverage.get("complete") and not allow_partial:
        raise ValueError(f"快照尚未采集完成：{path}（{coverage.get('status')}）")
    ids = [str(r.get("id") or "") for r in records]
    if not all(ids) or len(set(ids)) != len(ids):
        raise ValueError(f"快照存在空 id 或重复 id：{path}")

    jobs = []
    incomplete = 0
    for record in records:
        description = html_to_text(record.get("description") or "")
        requirements = html_to_text(record.get("requirements") or "")
        if not description and not requirements:
            incomplete += 1
        cities = list(record.get("cities") or [])
        category = record.get("category") or "未分类"
        department = record.get("department") or ""
        if isinstance(department, list):
            department = " / ".join(str(x) for x in department if x)
        speciality = " · ".join(x for x in [
            record.get("commitment"),
            department,
        ] if x)
        jobs.append({
            "cohort": record.get("commitment") or profile["short"],
            "category": category,
            "speciality": speciality,
            "locations": set(cities),
            "experience": derive_experience(requirements) or derive_experience(description),
            "education": derive_education(requirements) or derive_education(description),
            "date": record.get("publishTime") or "",
            "title": (record.get("title") or "").strip(),
            "url": record.get("url") or "",
            "description": normalized(description),
            "requirements": normalized(requirements),
            "priority": False,
            "org": department if isinstance(department, str) else "",
            "recruit": record.get("commitment") or "",
        })
    gate = {"unique": len(jobs), "raw_total": len(records), "incomplete_body": incomplete}
    return profile, jobs, gate


# ---------------------------------------------------------------- 报告渲染
def build_dashboard(profile, jobs, gate, snapshot):
    total = len(jobs)
    groups = OrderedDict()
    for job in jobs:
        groups.setdefault(job["cohort"], []).append(job)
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
    top_roles = "、".join(f"{label} {len(roles[label]):,} 条" for label in role_names[:4])
    top_city, city_count = ranked(cities, 1)[0] if cities else ("官网未显示", 0)

    direction_groups = [tagged(sample, TITLE_DIRECTIONS) for sample in samples]
    direction_order = sorted(TITLE_DIRECTIONS, key=lambda label: -len(direction_groups[0][label]))
    ai_count = len(direction_groups[0].get("大模型 / AI / 算法", []))
    tech_union = set()
    for members in direction_groups[0].values():
        tech_union.update(id(job) for job in members)

    education = Counter(job["education"] for job in jobs if job["education"])
    experience = Counter((job["experience"] or "未标注") for job in jobs if job["experience"])

    kpis = [(f"{profile['short']} JD", total), *zip(labels, bases)]
    kpi_cards = "".join(f'<div><strong>{count:,}</strong><span>{escape(name)}</span></div>' for name, count in kpis)
    header = (
        f'<header class="hero"><p class="eyebrow">{escape(profile["company"])}官方招聘 · {escape(snapshot)} 快照</p>'
        f"<h1>{escape(profile['short'])}招聘专题</h1>"
        '<p class="hero-subtitle">在招什么岗位，各岗位需要什么技能</p>'
        f'<div class="kpis">{kpi_cards}</div></header>'
    )

    findings = (
        '<div class="findings">'
        f'<div><strong>最大的职位类别</strong><p>{escape(top_roles)}。</p></div>'
        f'<div><strong>技术方向岗位占比</strong><p>按标题关键词归入任一技术方向的 JD 共 {len(tech_union):,} 条，'
        f"占全样本 {share(len(tech_union), total):.1%}；其中大模型 / AI / 算法方向 {ai_count:,} 条。</p></div>"
        f'<div><strong>{escape(top_city)}岗位最集中</strong><p>{city_count:,} 条 JD 标注{escape(top_city)}，'
        f"覆盖全部样本的 {share(city_count, total):.1%}。</p></div>"
        "</div>"
    )

    role_chart = figure(
        "各类别岗位有多少", "条长按 JD 数缩放，比例以全部 JD 为分母。",
        bar_rows([(label, len(members)) for label, members in roles.items()], total),
    )
    cohort_chart = figure(
        "各招聘类型的类别结构", "颜色按该组内的类别占比加深。",
        heatmap("类别", labels, row_values(role_counts[1:], role_names), bases),
    ) if len(labels) > 1 else ""
    direction_rows = [(label, [len(sample[label]) for sample in direction_groups]) for label in direction_order]
    direction_chart = figure(
        "岗位标题中的技术方向", "按标题匹配，同一份 JD 可计入多个方向。",
        heatmap("技术方向", all_labels, direction_rows, all_bases),
    )
    demand = section(
        "现在需要哪些岗位",
        grid([role_chart, cohort_chart, direction_chart]) if cohort_chart else grid([role_chart, direction_chart]),
        "类别沿用官网字段；技术方向由本专题按标题关键词归类。",
    )

    skill_counts = [count_terms(members, "hits") for members in samples]
    requirement_counts = count_terms(jobs, "required")
    top_skills = [term for term, _ in ranked(skill_counts[0], 24)]
    requirement_chart = figure(
        "高频技能与任职要求覆盖", "同一技能在同一份 JD 中只计一次。",
        heatmap("技能", ["JD 正文", "任职要求"],
                row_values([skill_counts[0], requirement_counts], top_skills), [total, total]),
    )
    families = [count_terms(members, "families") for members in samples]
    family_chart = figure(
        "技能族覆盖", "命中一个技能族的任一词即计入。",
        heatmap("技能族", all_labels,
                row_values(families, [name for name, _ in ranked(families[0])]), all_bases),
    )
    common = set(top_skills[:18])
    from itertools import combinations
    joint = Counter(pair for job in jobs for pair in combinations(sorted(job["hits"] & common), 2))
    joint_chart = figure(
        "经常一起出现的技能", "在全样本高频的 18 项技能中计算共现。",
        bar_rows([(" + ".join(pair), count) for pair, count in ranked(joint, 12)], total),
    )
    direction_skill_rows = []
    for label in direction_order:
        members = direction_groups[0][label]
        terms = "、".join(f"{term}（{count}）" for term, count in ranked(count_terms(members, "required"), 6))
        direction_skill_rows.append((label, len(members), terms or "词表暂无命中"))
    direction_skills = figure(
        "主要技术方向的技能", "括号为任职要求命中条数。",
        exact_table(["技术方向", "JD 数", "高频任职要求"], direction_skill_rows),
    )
    skills = section("技能需求总览", grid([
        requirement_chart, family_chart, joint_chart, direction_skills,
    ]))

    profiles_block = profiles(roles, groups)

    city_rows = row_values(
        [Counter(city for job in sample for city in job["locations"]) for sample in samples],
        [name for name, _ in ranked(cities)],
    )
    city_rows.append(("官网未显示地点", [sum(not job["locations"] for job in sample) for sample in samples]))
    city_chart = figure(
        "覆盖的城市", "多地点 JD 会计入多个城市。",
        heatmap("城市", all_labels, city_rows, all_bases),
    )
    geography = section("在哪些城市招聘", grid([city_chart]),
        f"本期覆盖 {len(cities)} 个城市/地区。")

    eligibility = []
    if education:
        eligibility.append(figure(
            "学历要求分布（文本提取）", "从任职要求文本提取最低学历。",
            bar_rows(ranked(education), total),
        ))
    if experience:
        eligibility.append(figure(
            "工作年限分布（文本提取）", "从任职要求文本提取。",
            bar_rows(ranked(experience), total),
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
        figure("近 30 天仍在列的岗位", f"日期窗口 {start} 至 {snapshot}。",
               exact_table(["分组", "日期字段", "窗口内 JD", "组内总量"], fresh_rows)),
        "发布日期由官网返回；窗口包含采集当天。",
    )

    method = section("数据口径与来源", f"""
        <ul class="method">
          <li>采集时间 {escape(snapshot)}；{escape(profile['short'])}官网在岗 <strong>{total:,}</strong> 条，
          正文不完整 {gate['incomplete_body']} 条。数据来自 {escape(profile['source_name'])} 公开 JSON API，
          ego lite 真实浏览器页面上下文内同源 fetch，匿名可访问，未使用登录凭据。</li>
          <li>技能按 <code>config/skills_learning.json</code> 词表匹配并合并同义词；学历与年限由正文正则提取。
          职位上架、下架与刷新会改变快照，招聘状态以官网为准。</li>
        </ul>
        <p class="sources">
          <a href="{escape(profile['official_url'])}">{escape(profile['official_label'])}</a>
          <a href="{profile['reader_dir']}/">完整 JD 索引（本专题）</a>
        </p>
    """)

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(profile['short'])}招聘专题 · {escape(snapshot)}</title>
<meta name="description" content="{escape(profile['company'])} {escape(snapshot)} 快照：在招岗位的结构、技能、城市与任职要求分析。">
<style>{STYLES.read_text(encoding="utf-8")}</style>
<style>{profile['theme']}</style>
<script defer src="../assets/echarts-6.0.0/echarts.min.js"></script>
</head>
<body>
<main class="page">
<a class="back" href="../../index.html">← 招聘分析首页</a>
<a class="back" href="{profile['reader_dir']}/">完整 JD 索引 →</a>
{header}{findings}{demand}{skills}{profiles_block}{geography}{eligibility_section}{freshness}{method}
<footer class="report-footer">
  <span>{escape(profile['short'])}招聘专题 · {escape(snapshot)} 快照</span>
  <span>数据来源：{escape(profile['source_name'])} · 图表由 ECharts 渲染，离线可看</span>
</footer>
</main>
<script>{CHART_SCRIPT.read_text(encoding="utf-8")}</script>
</body>
</html>
"""


# ---------------------------------------------------------------- JD 阅读器
def build_reader(profile, jobs, snapshot):
    report_dir = ROOT / "reports" / snapshot
    reader_dir = report_dir / profile["reader_dir"]
    directory = reader_dir / "data"
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.glob("jd-*.json"):
        old.unlink()

    path = ROOT / "data" / profile["dir"] / "checkpoint.json"
    records = read_json(path).get("records", [])

    rows, bodies, skipped = [], {}, []
    seen_keys = set()
    cohort_counts = Counter()

    for record in records:
        title = (record.get("title") or "").strip()
        description = html_to_text(record.get("description") or "")
        requirements = html_to_text(record.get("requirements") or "")
        url = record.get("url") or ""
        post_id = str(record.get("id") or "")
        prefix = {"tencent":"tx","netease":"ne","meituan":"mt"}[profile["reader_dir"].split("-")[0]]
        key = f"{prefix}-{post_id}"
        if not title or not post_id:
            skipped.append((title or post_id, "缺少标题/id")); continue
        if not description and not requirements:
            skipped.append((title, "缺少正文")); continue
        if key in seen_keys:
            skipped.append((title, "键冲突")); continue
        seen_keys.add(key)

        cities = list(record.get("cities") or [])
        date_text = record.get("publishTime") or ""
        category = record.get("category") or "未分类"
        cohort = record.get("commitment") or profile["short"]
        department = record.get("department") or ""
        if isinstance(department, list):
            department = " / ".join(str(x) for x in department if x)
        speciality = " · ".join(x for x in [department, cohort] if x)
        # URL 为空时生成回退链接（部分官网不返回详情 URL）
        url = record.get("url") or ""
        if not url:
            url = f"{profile['official_url']}job-list.html"
        education = derive_education(requirements) or derive_education(description)
        experience = derive_experience(requirements) or derive_experience(description)
        employment = " · ".join(x for x in [education, experience] if x)
        public_id = record.get("code") or post_id

        part = len(rows) // SHARD_SIZE + 1
        rows.append([key, title, category, speciality, cohort, cities, date_text, part, public_id])
        bodies.setdefault(part, {})[key] = [
            description, requirements, employment, profile["source_name"], url,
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
            f"快照日期 {snapshot} · {profile['reader_intro'] if 'reader_intro' in profile else ''}"
            f"去重发布 {len(rows):,} 条（{by_group}）。{skip_note}"
        ).strip(),
    }, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    template = READER_TEMPLATE.read_text(encoding="utf-8")
    theme = READER_THEMES[profile["reader_dir"].split("-")[0]]
    replacements = {
        "来源为字节跳动社招官网快照。发布日期为空表示采集源未显示该字段。分析方向是本专题归类，官网类别单独保留。":
            f"来源为{profile['short']}招聘官网公开 JSON API 快照（ego lite 浏览器内同源只读采集，匿名访问，未导出登录态）。"
            "日期取官网发布日期；类别沿用官网字段。",
        '<link rel="stylesheet" href="site.css">': theme,
        "字节跳动社招": profile["reader_title"],
        "__SNAPSHOT__": snapshot,
        "__JD_COUNT__": f"{len(rows):,}",
        'href="../字节岗位需求与门槛.html">岗位需求与门槛分析':
            f'href="../{profile["report_file"]}">{profile["short"]}招聘专题',
        "搜索职位、方向或职位 ID": "搜索职位、类别或职位 ID",
        "例如：推理、客户端、7719456259843475717": "例如：算法、后端、产品",
        '<label>分析方向<select id="direction"><option value="">全部方向</option></select></label>':
            '<label>招聘类型<select id="direction"><option value="">全部类型</option></select></label>',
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

    print(f"[{profile['short']}] 阅读器 {len(rows):,} 条 · {by_group} · {len(bodies)} 分片 · 跳过 {len(skipped)}")
    return len(rows)


def build_one(key, snapshot, allow_partial):
    profile, jobs, gate = load_company(key, allow_partial)
    print(f"== {profile['company']} ==")
    print(f"原始 {gate['raw_total']:,} → 纳入 {gate['unique']:,}，正文不完整 {gate['incomplete_body']}")

    analyze(jobs, load_skills())

    html = build_dashboard(profile, jobs, gate, snapshot)
    out = ROOT / "reports" / snapshot / profile["report_file"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"报告 → {out.relative_to(ROOT)}（{len(html.encode()) // 1024} KB）")

    build_reader(profile, jobs, snapshot)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("company", choices=["tencent", "netease", "meituan", "all"])
    parser.add_argument("--date", default=SNAPSHOT_DEFAULT)
    parser.add_argument("--allow-partial", action="store_true")
    args = parser.parse_args()
    keys = ["tencent", "netease", "meituan"] if args.company == "all" else [args.company]
    for key in keys:
        build_one(key, args.date, args.allow_partial)


if __name__ == "__main__":
    main()
