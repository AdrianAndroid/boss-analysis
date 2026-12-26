#!/usr/bin/env python3
"""拼多多校招专题报告 + 双栏 JD 阅读器构建。

用法：python3 scripts/build_pdd_report.py [--date 2026-12-26]
输入：data/pdd-campus/checkpoint.json（列表 + 详情两阶段采集）
产出：reports/<date>/拼多多校招专题.html + reports/<date>/pdd-jd/
"""

import argparse
import json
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
SOURCE_NAME = "拼多多校招官网（careers.pddglobalhr.com）"

TITLE_DIRECTIONS = {
    "大模型 / AI / 算法": r"大模型|生成式|多模态|\bllm\b|agent|智能体|机器学习|深度学习|算法|数据挖掘|推荐|搜索",
    "后端 / 平台 / 基础设施": r"后端|服务端|java|\bgo\b|python|分布式|平台|数据库|大数据|运维|架构",
    "前端 / 客户端 / 移动端": r"前端|客户端|android|ios|flutter|web|全栈|小程序",
    "测试 / 质量 / 安全": r"测试|质量|安全|风控",
    "产品 / 设计 / 运营 / 商业化": r"产品经理|设计|运营|市场|销售|商务|供应链|物流|仓储|配送|管培生|区域业务|消费者服务|策略",
    "数据 / 分析": r"数据分析|数据科学|商业分析|bi|报表|数仓",
}

THEME = """
:root{
  --accent:#e02e24; --accent-strong:#c41a12; --accent-soft:#fdeceb; --accent-tint:#ffc9c5;
  --chart-accent:#e02e24; --chart-accent-strong:#c41a12; --chart-accent-light:#ff8a80;
  --chart-accent-soft:#fdeceb; --chart-accent-rgb:224,46,36;
  --chart-ink:#1f1513; --chart-ink-soft:#4a3835; --chart-muted:#7a6560; --chart-line:#f2e8e6;
}
body{background:
  radial-gradient(900px 460px at 88% -6%, rgba(224,46,36,.18), transparent 70%),
  radial-gradient(760px 380px at 4% 12%, rgba(255,201,197,.5), transparent 70%), var(--canvas);}
.hero{background:linear-gradient(132deg,#1a0a08 0%,#7a1a12 55%,#e02e24 100%);
  box-shadow:0 26px 60px -34px rgba(120,20,15,.85), inset 0 1px 0 rgba(255,255,255,.08);}
.hero::before{background:radial-gradient(circle, rgba(255,160,150,.35), transparent 68%);}
.hero::after{background:radial-gradient(circle, rgba(255,100,80,.4), transparent 70%);}
.eyebrow{color:#ffd4d0;background:rgba(255,255,255,.09);border-color:rgba(255,255,255,.18);}
.eyebrow::before{background:#ffb3ad;box-shadow:0 0 0 4px rgba(255,140,130,.22);}
h1{background:linear-gradient(100deg,#ffffff 20%,#ffe0dc 100%);-webkit-background-clip:text;background-clip:text;color:transparent;}
.hero-subtitle{color:#ffe4e1;}
.kpis{grid-template-columns:repeat(4,minmax(0,1fr));}
@media(max-width:900px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr));}}
.kpis div:first-child{background:linear-gradient(140deg,#ffe0dc 0%,#ff9a90 100%);border-color:transparent;color:#5a100a;}
.findings div::before{background:linear-gradient(180deg,#ff6a5e,#e02e24);}
.ks-figure h3::before,.report-section h2 .num,.minor-label{accent-color:#e02e24;}
"""

READER_THEME = (
    '<link rel="stylesheet" href="site.css">\n'
    '<style>:root{--bg:#fff7f6;--ink:#1f1513;--muted:#7a6560;--line:#f2e8e6;'
    '--accent:#c41a12;--tint:#fdeceb;}'
    '.hero{border-color:#ffc9c5;background:linear-gradient(140deg,#fdeceb 0%,#fff9f8 60%,#ffe4e1 100%);}'
    ':focus-visible{outline-color:#e02e24;}'
    '.job-card[aria-current="true"],.job-card:hover{color:#c41a12;}</style>'
)


def load_data():
    path = ROOT / "data" / "pdd-campus" / "checkpoint.json"
    snapshot = read_json(path)
    coverage = snapshot.get("coverage", {})
    records = snapshot.get("records", [])
    if not coverage.get("complete"):
        raise ValueError(f"快照尚未采集完成：{path}")
    jobs = []
    for record in records:
        description = (record.get("description") or "").strip()
        requirements = (record.get("requirements") or "").strip()
        cities = list(record.get("cities") or [])
        category = record.get("category") or "未分类"
        speciality = " · ".join(x for x in [
            record.get("commitment"),
            record.get("batch") and f"{record['batch']}届",
            "紧缺" if record.get("priority") else "",
        ] if x)
        jobs.append({
            "cohort": record.get("commitment") or "校招",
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
            "priority": bool(record.get("priority")),
            "org": "",
            "recruit": record.get("commitment") or "",
        })
    incomplete = sum(1 for j in jobs if not j["description"] or not j["requirements"])
    return jobs, {"unique": len(jobs), "raw_total": len(records), "incomplete_body": incomplete}


def build_dashboard(jobs, gate, snapshot):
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

    kpis = [("拼多多 JD", total), *zip(labels, bases)]
    kpi_cards = "".join(f'<div><strong>{count:,}</strong><span>{escape(name)}</span></div>' for name, count in kpis)
    header = (
        f'<header class="hero"><p class="eyebrow">拼多多校招 · {escape(snapshot)} 快照</p>'
        "<h1>拼多多校招专题</h1>"
        '<p class="hero-subtitle">拼多多 2027 届校招在招什么岗位，各岗位需要什么技能</p>'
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
    direction_rows = [(label, [len(sample[label]) for sample in direction_groups]) for label in direction_order]
    direction_chart = figure(
        "岗位标题中的技术方向", "按标题匹配，同一份 JD 可计入多个方向。",
        heatmap("技术方向", all_labels, direction_rows, all_bases),
    )
    demand = section(
        "拼多多现在需要哪些岗位",
        grid([role_chart, direction_chart]),
        "类别沿用官网字段（jobName：研发/产品/运营/仓储类等）；技术方向由本专题按标题关键词归类。",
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
    city_chart = figure(
        "覆盖的城市", "多地点 JD 会计入多个城市。",
        heatmap("城市", all_labels, city_rows, all_bases),
    )
    geography = section("在哪些城市招聘", grid([city_chart]),
        f"本期覆盖 {len(cities)} 个城市/地区；拼多多校招以上海为主。")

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
          <li>采集时间 {escape(snapshot)}；拼多多校招官网（careers.pddglobalhr.com）在岗 <strong>{total:,}</strong> 条，
          正文不完整 {gate['incomplete_body']} 条。仅校招渠道（2027 届），无社招（接口需签名，未接入）。</li>
          <li>列表接口 <code>POST /api/careers/api/recruit/position/list</code>（body {{page, size}}，size 固定 10）
          返回职责全文；任职要求由 <code>POST /api/careers/api/recruit/position/detail</code>（body {{id}}）逐条补全，
          含 serveRequirement + jobDuty + bonus。均在 ego lite 真实浏览器页面上下文内同源 fetch，匿名可访问。</li>
          <li>技能按 <code>config/skills_learning.json</code> 词表匹配并合并同义词；学历与年限由正文正则提取。
          职位上架、下架与刷新会改变快照，招聘状态以官网为准。</li>
        </ul>
        <p class="sources">
          <a href="https://careers.pddglobalhr.com/campus">拼多多校招官网</a>
          <a href="pdd-jd/">完整 JD 索引（本专题）</a>
        </p>
    """)

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>拼多多校招专题 · {escape(snapshot)}</title>
<meta name="description" content="拼多多校招 {escape(snapshot)} 快照：2027 届在招岗位的结构、技能、城市与任职要求分析。">
<style>{STYLES.read_text(encoding="utf-8")}</style>
<style>{THEME}</style>
<script defer src="../assets/echarts-6.0.0/echarts.min.js"></script>
</head>
<body>
<main class="page">
<a class="back" href="../../index.html">← 招聘分析首页</a>
<a class="back" href="pdd-jd/">完整 JD 索引 →</a>
{header}{findings}{demand}{skills}{profiles_block}{geography}{eligibility_section}{freshness}{method}
<footer class="report-footer">
  <span>拼多多校招专题 · {escape(snapshot)} 快照</span>
  <span>数据来源：拼多多校招官网 · 图表由 ECharts 渲染，离线可看</span>
</footer>
</main>
<script>{CHART_SCRIPT.read_text(encoding="utf-8")}</script>
</body>
</html>
"""


def build_reader(jobs, snapshot):
    report_dir = ROOT / "reports" / snapshot
    reader_dir = report_dir / "pdd-jd"
    directory = reader_dir / "data"
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.glob("jd-*.json"):
        old.unlink()

    path = ROOT / "data" / "pdd-campus" / "checkpoint.json"
    records = read_json(path).get("records", [])

    rows, bodies, skipped = [], {}, []
    seen_keys = set()
    cohort_counts = Counter()

    for record in records:
        title = (record.get("title") or "").strip()
        description = (record.get("description") or "").strip()
        requirements = (record.get("requirements") or "").strip()
        url = record.get("url") or ""
        post_id = str(record.get("id") or "")
        key = f"pdd-{post_id}"
        if not title or not url or not post_id:
            skipped.append((title or post_id, "缺少标题/链接/id")); continue
        if not description:
            skipped.append((title, "缺少正文")); continue
        if key in seen_keys:
            skipped.append((title, "键冲突")); continue
        seen_keys.add(key)

        cities = list(record.get("cities") or [])
        date_text = record.get("publishTime") or ""
        category = record.get("category") or "未分类"
        cohort = record.get("commitment") or "校招"
        speciality = " · ".join(x for x in [
            cohort, record.get("batch") and f"{record['batch']}届",
            "紧缺" if record.get("priority") else None,
        ] if x)
        education = derive_education(requirements) or derive_education(description)
        experience = derive_experience(requirements) or derive_experience(description)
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
            f"快照日期 {snapshot} · 拼多多校招官网（careers.pddglobalhr.com）2027 届全量在岗 "
            f"{len(rows):,} 条（{by_group}）。列表接口含职责全文，任职要求由详情接口逐条补全。" + skip_note
        ),
    }, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    template = READER_TEMPLATE.read_text(encoding="utf-8")
    replacements = {
        "来源为字节跳动社招官网快照。发布日期为空表示采集源未显示该字段。分析方向是本专题归类，官网类别单独保留。":
            "来源为拼多多校招官网快照（careers.pddglobalhr.com，ego lite 浏览器内同源只读采集，匿名访问，未导出登录态）。"
            "日期取官网发布日期；招聘类型（管培生/研发专场等）与职位类别沿用官网字段，任职要求由详情接口补全。",
        '<link rel="stylesheet" href="site.css">': READER_THEME,
        "字节跳动社招": "拼多多校招",
        "__SNAPSHOT__": snapshot,
        "__JD_COUNT__": f"{len(rows):,}",
        'href="../字节岗位需求与门槛.html">岗位需求与门槛分析':
            'href="../拼多多校招专题.html">拼多多校招专题',
        "搜索职位、方向或职位 ID": "搜索职位、类别或职位 ID",
        "例如：推理、客户端、7719456259843475717": "例如：研发、仓储、XZ0000660",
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

    print(f"阅读器 {len(rows):,} 条 · {by_group} · {len(bodies)} 分片 · 跳过 {len(skipped)}")
    return len(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=SNAPSHOT_DEFAULT)
    args = parser.parse_args()

    jobs, gate = load_data()
    print(f"拼多多校招 {gate['unique']} 条 · 正文不完整 {gate['incomplete_body']}")

    analyze(jobs, load_skills())

    html = build_dashboard(jobs, gate, args.date)
    out = ROOT / "reports" / args.date / "拼多多校招专题.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"报告 → {out.relative_to(ROOT)}（{len(html.encode()) // 1024} KB）")

    build_reader(jobs, args.date)


if __name__ == "__main__":
    main()
