#!/usr/bin/env python3
"""Reconcile public JD bodies with the recruitment site and generate a report."""

import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from html import escape
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from build_kuaishou_report import (
    TITLE_DIRECTIONS, analyze, load_skills, normalized,
)
from build_md_html import render
from fetch_bytedance_snapshot import save_json
from kuaishou_dashboard import CHART_SCRIPT, STYLES, skill_breakdown
from kuaishou_report_charts import columns, exact_table, figure, pairs, ranked

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "tmp/bytedance-social"
SITE = "https://jobs.bytedance.com/experienced/position"
TZ = ZoneInfo("Asia/Shanghai")
BUSINESS = {
    "抖音": r"抖音",
    "电商": r"电商|tiktok shop",
    "TikTok": r"\btiktok\b",
    "商业化": r"商业化|巨量引擎|global business solutions",
    "Seed / 豆包": r"\bseed\b|豆包",
    "火山引擎": r"火山引擎|volcengine",
    "飞书": r"飞书|\blark\b",
    "剪映 / CapCut": r"剪映|\bcapcut\b",
    "游戏": r"游戏",
    "国际化": r"国际化|跨境|海外|global",
}


def metric(count, total):
    return f"{count}（{count / total:.1%}）" if total else "—"


def table(header, rows):
    return "\n".join(["| " + " | ".join(header) + " |",
                      "| " + " | ".join(["---"] * len(header)) + " |",
                      *("| " + " | ".join(map(str, row)) + " |" for row in rows)])


def load_pages(folder, pattern):
    return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(folder.glob(pattern))]


def portal_records(allow_partial=False):
    pages = load_pages(RAW / "web-wide", "[0-9][0-9][0-9][0-9].json")
    if not pages:
        raise ValueError("没有官网职位清单")
    ordered = [job_id for page in pages for job_id in page["ids"]]
    count = pages[0]["total"]
    if (
        len(ordered) != count or len(set(ordered)) != count
        or [page["page"] for page in pages] != list(range(1, len(pages) + 1))
        or any(page["total"] != count for page in pages)
    ):
        raise ValueError("官网分页覆盖或职位 ID 唯一性未验证")
    candidates = {}
    for folder, pattern in [("api", "[0-9][0-9][0-9].json"), ("category", "*-*.json")]:
        for page in load_pages(RAW / folder, pattern):
            for raw in page["jobs"]:
                if raw.get("description") and raw.get("requirement"):
                    candidates[str(raw["id"])] = normalize_query(raw)
    for raw in load_pages(RAW / "detail-pages", "[0-9]*.json"):
        candidates.setdefault(raw["id"], normalize_detail(raw))
    offline = {item["id"]: item for item in load_pages(RAW / "unavailable", "[0-9]*.json")
               if item["status"] == "offline"}
    unresolved = [job_id for job_id in ordered if job_id not in candidates and job_id not in offline]
    if unresolved and not allow_partial:
        raise ValueError(f"尚有 {len(unresolved)} 条官网职位缺少已核对的详情状态")
    records = [candidates[job_id] for job_id in ordered if job_id in candidates]
    unavailable = [offline[job_id] for job_id in ordered if job_id in offline and job_id not in candidates]
    return records, {"expected": count, "pages": len(pages), "missing_ids": unresolved,
                     "unavailable": unavailable, "complete": not unresolved, "official_entrance": SITE}


def category_name(raw):
    node = raw.get("job_category") or {}
    speciality = node.get("name") or "未标注"
    while node.get("parent"):
        node = node["parent"]
    return node.get("name") or "未标注", speciality


def normalize_query(raw):
    category, speciality = category_name(raw)
    cities = raw.get("city_list") or ([raw["city_info"]] if raw.get("city_info") else [])
    stamp = raw.get("publish_time")
    return {
        "id": str(raw["id"]),
        "title": raw["title"],
        "description": raw["description"].strip(),
        "requirements": raw["requirement"].strip(),
        "locations": sorted({city["name"] for city in cities if city.get("name")}),
        "category": category,
        "speciality": speciality if speciality != category else "",
        "employment": (raw.get("recruit_type") or {}).get("name") or "未标注",
        "date": datetime.fromtimestamp(stamp / 1000, TZ).date().isoformat() if stamp else "",
        "url": f"{SITE}/{raw['id']}/detail",
        "source": "公开职位查询",
    }


def normalize_detail(raw):
    info = raw["metadata"]
    location, employment, label = (info + ["", "", ""])[:3]
    category, _, speciality = label.partition(" - ")
    return {
        "id": raw["id"],
        "title": raw["title"],
        "description": raw["description"].strip(),
        "requirements": raw["requirement"].strip(),
        "locations": sorted({value.strip() for value in re.split(r"、|，|,", location) if value.strip()}),
        "category": category or "未标注",
        "speciality": speciality,
        "employment": employment or "未标注",
        "date": "",
        "url": raw["url"],
        "source": "官网详情页",
    }


def analysis_records(records):
    return [job | {"description": normalized(job["description"]),
                   "requirements": normalized(job["requirements"])} for job in records]


def counts(jobs, key):
    return Counter(job[key] for job in jobs)


def time_breakdown(jobs, as_of, role_names):
    spans = []
    first = as_of - timedelta(days=27)
    for offset in range(4):
        begin = first + timedelta(days=offset * 7)
        end = begin + timedelta(days=6)
        recent = [job for job in jobs if begin.isoformat() <= job["date"] <= end.isoformat()]
        split = counts(recent, "category")
        row = [split[role] for role in role_names]
        spans.append((f"{begin:%m-%d}—{end:%m-%d}", "", [*row, len(recent) - sum(row)]))
    return spans


def chart_bundle(jobs, as_of, category, cities):
    roles = [label for label, _ in ranked(category, 4)]
    series = [*roles, "其他类别"]
    spans = time_breakdown(jobs, as_of, roles)
    span_names = [label for label, _, _ in spans]
    totals = [sum(values) for _, _, values in spans]
    first = (as_of - timedelta(days=27)).isoformat()
    split = (as_of - timedelta(days=14)).isoformat()
    previous = [j for j in jobs if first <= j["date"] <= split]
    current = [j for j in jobs if split < j["date"] <= as_of.isoformat()]
    charts = [figure(
        "四周发布日分布",
        "按公开查询的 publish_time 落点统计当时仍在官网列表的职位。官网详情补采中缺日期的职位未进入此图。",
        columns(spans, series),
        exact_table(["日期", *series, "合计"],
                    [(name, *values, sum(values)) for name, _, values in spans]),
    )]
    cohorts = (previous, current)
    if all(cohorts):
        denominators = tuple(map(len, cohorts))
        period = (f"此前 14 日 · {denominators[0]} 条", f"最近 14 日 · {denominators[1]} 条")
        splits = [counts(j, "category") for j in cohorts]
        charts.append(figure(
            "前后 14 天的岗位类别对照", "横条是该区间的职位占比。人数、预算与职位条数分别是不同口径。",
            pairs([(name, tuple(item[name] for item in splits)) for name, _ in ranked(category, 7)], denominators, period),
        ))
        skill_splits = [Counter(word for j in group for word in j["hits"]) for group in cohorts]
        charts.append(figure(
            "近期高频技能的变化", "选择最近 14 天提及最多的技能，并显示此前 14 天的同口径覆盖。",
            pairs([(name, tuple(item[name] for item in skill_splits)) for name, _ in ranked(skill_splits[-1], 10)],
                  denominators, period),
        ))
    city_rows = [(name, (n,)) for name, n in ranked(cities)]
    city_chart = pairs(city_rows[:10], (len(jobs),), ("全样本",))
    if len(city_rows) > 10:
        city_chart += (f"<details><summary>展开其余 {len(city_rows)-10} 个城市</summary>"
                       + pairs(city_rows[10:], (len(jobs),), ("全样本",)) + "</details>")
    charts.append(figure("城市覆盖", "多城市 JD 可计入多个城市。每个百分比以纳入分析的全部 JD 为分母。", city_chart))
    return "".join(charts), span_names, totals, previous, current


def report(records, coverage, snapshot):
    jobs = analysis_records(records)
    patterns = load_skills()
    analyze(jobs, patterns)
    denominator = len(jobs)
    category = counts(jobs, "category")
    city = Counter(location for job in jobs for location in job["locations"])
    skills = Counter(word for job in jobs for word in job["hits"])
    requirements = Counter(word for job in jobs for word in job["required"])
    families = Counter(family for job in jobs for family in job["families"])
    as_of = date.fromisoformat(snapshot)
    charts, labels, weekly, previous, current = chart_bundle(jobs, as_of, category, city)
    status = "已完成官网清单逐项对账" if coverage["complete"] else "部分覆盖"
    dated = sum(bool(job["date"]) for job in jobs)
    by_category = defaultdict(list)
    for job in jobs:
        by_category[job["category"]].append(job)
    top_cats = "、".join(f"{k} {metric(v, denominator)}" for k, v in ranked(category, 4))
    top_cities = "、".join(f"{k} {metric(v, denominator)}" for k, v in ranked(city, 5))
    top_skills = "、".join(f"{k} {metric(v, denominator)}" for k, v in ranked(skills, 6))
    cat_shift = [counts(group, "category") for group in (previous, current)]
    movers = sorted(category, key=lambda k: (-abs(cat_shift[1][k] - cat_shift[0][k]), k))[:3]
    changes = "、".join(f"{key} {cat_shift[0][key]} → {cat_shift[1][key]} 条" for key in movers)
    summary = [
        "# 字节跳动社招专题",
        f"字节跳动官方「所有职位」 · {snapshot} 快照",
        f"官网列表共 **{coverage['expected']:,} 条** · {status} · 完整 JD **{denominator:,} 条** · 覆盖 **{len(city)} 个地点**。",
        f"统计范围为字节跳动官网「所有职位」社招入口，共核对 {coverage['pages']} 个分页。",
        "[查看完整 JD 索引](bytedance-jd/)" if coverage["complete"] else "",
        "## 最近岗位需求怎么看",
        f"按公开查询发布字段，最近四个 7 日区间分别覆盖 **{' → '.join(map(str, weekly))} 条**。"
        f"最近 14 天有 **{len(current)} 条**，此前 14 天有 **{len(previous)} 条**。变化较大的类别包括 {changes}。",
        f"发布日可用的职位为 **{dated:,} 条**。日期图反映当前可见职位的发布日分布；含采集日的末段可能尚未结束。",
        '<div id="bd-chart-placeholder"></div>',
        "## 岗位维度",
        f"- 数量最多的类别为 {top_cats}。",
        f"- 城市覆盖最多的是 {top_cities}。多城市职位在各城市计数一次。",
        table(["官网类别", "JD 覆盖"], [(name, metric(n, denominator)) for name, n in ranked(category)]),
        "### 细分职类",
        table(["二级职类", "JD 覆盖"], [(k, metric(n, denominator)) for k, n in ranked(
            Counter(f'{j["category"]} · {j["speciality"]}' for j in jobs if j["speciality"]), 18)]),
        "### 全部地点与职位性质",
        table(["地点", "JD 覆盖"], [(k, metric(n, denominator)) for k, n in ranked(city)] +
              [("官网未显示地点", metric(sum(not j["locations"] for j in jobs), denominator))]),
        table(["职位性质", "JD 覆盖"], [(k, metric(n, denominator))
                                      for k, n in ranked(counts(jobs, "employment"))]),
        "### 职位标题方向与业务标签",
        "以标题中明确出现的词为准。方向和标签可以重叠，覆盖数适合用来定位岗位，不用于估算部门编制。",
        table(["标题方向", "JD 覆盖"], [
            (key, metric(sum(bool(re.search(pattern, job["title"], re.I)) for job in jobs), denominator))
            for key, pattern in TITLE_DIRECTIONS.items()
        ]),
        table(["标题业务标签", "JD 覆盖"], [
            (key, metric(sum(bool(re.search(pattern, job["title"], re.I)) for job in jobs), denominator))
            for key, pattern in BUSINESS.items()
        ]),
        "## 技能维度",
        f"全样本高频提及项包括 {top_skills}。",
        table(["技能族", "JD 覆盖"], [(k, metric(n, denominator)) for k, n in ranked(families)]),
        "### 热门词与任职要求",
        "职责或要求中的同一技能在一条 JD 中只计一次。任职要求列排除显式的「加分项」段，仍可能包含行内的优先条件。",
        table(["技能", "正文提及", "任职要求提及"], [(k, metric(n, denominator), metric(requirements[k], denominator))
                                                    for k, n in ranked(skills, 24)]),
        "### 不同类别的技能侧重",
        table(["职位类别", "样本数", "最常提及的技能"],
              [(k, n, "、".join(f"{word} {metric(v, n)}" for word, v in ranked(Counter(
                  word for j in by_category[k] for word in j["hits"]), 5)))
               for k, n in ranked(category, 10)]),
        "### 按职位类别看技能",
        '<div id="ks-explorer"></div>',
        "## 来源与统计口径",
        f"- 目标范围取自 [字节跳动社招「所有职位」列表]({SITE})。页面数字按查询时快照记录。",
        "- 按官网详情 ID 去重。公开职位查询可取得正文、要求、地点及发布字段，剩余官网职位从详情页补采。未显示发布时间的详情保持缺失。",
        "- 命中规则复用快手专题的通用词表。英文技能使用词边界，中文技能按关键词匹配，合并明确同义项。提及率反映 JD 表述。",
        "- 当前数据未提供一致的薪资或工作年限字段。职位数描述当前官网挂出的 JD，招聘期间的上下架会影响快照。",
    ]
    if coverage["unavailable"]:
        summary.insert(3, f"其中 **{len(coverage['unavailable'])} 条**职位在补采时已被官网下线，未进入岗位和技能统计。")
    if coverage["missing_ids"]:
        summary.insert(3, f"仍有 {len(coverage['missing_ids'])} 条详情未获取，本专题为部分覆盖。")
    explorer = "".join(
        f'<details><summary>{escape(name)} · {len(members)} 条</summary>'
        f'{skill_breakdown(members, name)}</details>'
        for name, members in sorted(by_category.items(), key=lambda item: (-len(item[1]), item[0]))
    )
    return "\n\n".join(summary) + "\n", charts, explorer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", default="2026-12-22")
    parser.add_argument("--allow-partial", action="store_true")
    args = parser.parse_args()
    records, coverage = portal_records(args.allow_partial)
    if not records:
        raise ValueError("没有可分析的完整 JD")
    save_json(RAW / "jobs.json", {"coverage": coverage, "records": records})
    md, charts, explorer = report(records, coverage, args.date)
    directory = ROOT / "reports" / args.date if coverage["complete"] else RAW
    path = directory / "字节跳动社招专题.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(md, encoding="utf-8")
    html = render(path)
    page = html.read_text(encoding="utf-8")
    page = page.replace('<div id="bd-chart-placeholder"></div>', charts, 1)
    page = page.replace('<div id="ks-explorer"></div>', explorer, 1)
    page = page.replace("</head>", f'<style>{STYLES.read_text(encoding="utf-8")}</style>'
                        '<script defer src="../../reports/assets/echarts-6.0.0/echarts.min.js"></script></head>')
    html.write_text(page.replace("</body>", f'<script>{CHART_SCRIPT.read_text(encoding="utf-8")}</script></body>'),
                    encoding="utf-8")
    print(f"{html.relative_to(ROOT)} · {len(records)} / {coverage['expected']} 条完整 JD")


if __name__ == "__main__":
    main()
