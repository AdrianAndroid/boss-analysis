#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Analysis of company-owned job boards (Greenhouse / Ashby) for the GraphRAG / Ontology / RAG direction.

Inputs are produced by scripts/fetch_ats_jobs.py:
- data/external/ats/latest/jobs_index.json  (all postings, compact)
- data/external/ats/latest/hits_detail.json (postings that matched a keyword, with JD text)
- data/external/ats/latest/meta.json        (per-company status)

Outputs (default reports/<latest>/):
- chart_ats_skills.png     skill frequency among matched postings
- chart_ats_companies.png  company posting volume vs matched volume
- chart_ats_roles.png      matched postings by role family
- GraphRAG与Ontology岗位.md	(+ .html via scripts/build_md_html.py)

Usage:
    python3 scripts/build_ats_report.py [--report-dir reports/<date>]
"""
import argparse
import collections
import datetime as dt
import glob
import json
import os
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "STHeiti", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "config", "external_ats.json")

CORE_KEYS = ["graphrag", "ontology", "naiverag", "llmwiki"]
UPPER_KEYS = ["knowledge_graph", "rag", "vector_db", "semantic_layer", "cypher", "neo4j", "langchain", "llamaindex"]


def load_latest():
    with open(CONFIG, encoding="utf-8") as f:
        cfg = json.load(f)
    base = os.path.join(ROOT, cfg["outputs"]["latest_dir"])
    with open(os.path.join(base, "jobs_index.json"), encoding="utf-8") as f:
        index = json.load(f)
    with open(os.path.join(base, "hits_detail.json"), encoding="utf-8") as f:
        hits = json.load(f)
    with open(os.path.join(base, "meta.json"), encoding="utf-8") as f:
        meta = json.load(f)
    return cfg, index, hits, meta


def role_of(title, rules):
    low = " " + (title or "").lower()
    for rule in rules:
        if rule["key"] == "other":
            continue
        if re.search(rule["pattern"], low):
            return rule["label"]
    return next(r["label"] for r in rules if r["key"] == "other")


def analyse(cfg, index, hits, meta):
    kw_label = {k["key"]: k["label"] for k in cfg["keywords"]}
    kw_company = collections.defaultdict(set)
    for h in hits:
        for k in h["hits"]:
            kw_company[k].add(h["company"])

    kw_rows = []
    for k in cfg["keywords"]:
        n = sum(1 for h in hits if k["key"] in h["hits"])
        kw_rows.append({
            "key": k["key"],
            "label": kw_label[k["key"]],
            "jobs": n,
            "companies": len(kw_company[k["key"]]),
            "note": k["note"],
            "core": k["key"] in CORE_KEYS,
        })
    kw_rows.sort(key=lambda r: (-r["jobs"], r["core"] is False))

    skills = []
    for spec in cfg["skill_keywords"]:
        n = sum(1 for h in hits if re.search(spec["pattern"], h.get("text", ""), re.I))
        if n:
            skills.append({"skill": spec["label"], "jobs": n})
    skills.sort(key=lambda r: -r["jobs"])

    per_company = collections.Counter()
    per_company_hits = collections.Counter()
    for r in index:
        per_company[r["company"]] += 1
        if r["hits"]:
            per_company_hits[r["company"]] += 1

    roles = collections.Counter(role_of(h["title"], cfg["role_rules"]) for h in hits)
    locs = collections.Counter((h["location"] or "未标注").split(";")[0].strip() for h in hits)

    core_hits = [h for h in hits if any(k in h["hits"] for k in CORE_KEYS)]
    return {
        "kw_rows": kw_rows,
        "skills": skills,
        "per_company": per_company,
        "per_company_hits": per_company_hits,
        "roles": roles,
        "locs": locs,
        "core_hits": core_hits,
    }


def plot_skills(skills, out, total_hits):
    rows = skills[:16][::-1]
    fig, ax = plt.subplots(figsize=(9.6, 6.2))
    labels = [r["skill"] for r in rows]
    vals = [r["jobs"] for r in rows]
    colors = ["#d62728" if v >= max(vals) * 0.66 else "#e8833a" if v >= max(vals) * 0.33 else "#8aa4c8" for v in vals]
    bars = ax.barh(labels, vals, color=colors, edgecolor="white")
    for b, v in zip(bars, vals):
        ax.text(b.get_width() + max(vals) * 0.012, b.get_y() + b.get_height() / 2,
                f"{v}（{v / total_hits * 100:.0f}%）", va="center", fontsize=8.4, color="#333")
    ax.set_xlabel(f"要求该技能的命中岗位数（分母：{total_hits} 个命中岗位）")
    ax.set_title("GraphRAG / Ontology 方向岗位的技能要求频次", fontsize=12.5, fontweight="bold")
    ax.set_xlim(0, max(vals) * 1.18)
    ax.grid(axis="x", linestyle="--", alpha=0.28)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_companies(per_company, per_company_hits, out):
    names = [n for n, _ in sorted(per_company.items(), key=lambda kv: -kv[1])]
    names = [n for n in names if per_company[n] >= 4]
    total = [per_company[n] for n in names]
    matched = [per_company_hits[n] for n in names]
    fig, ax = plt.subplots(figsize=(9.8, 7.0))
    y = list(range(len(names)))[::-1]
    h = 0.4
    ax.barh([i + h / 2 for i in y], total, height=h, color="#c9d4e4", label="在招岗位总数")
    ax.barh([i - h / 2 for i in y], matched, height=h, color="#d62728", label="命中目标词")
    for i, (t, m) in zip(y, zip(total, matched)):
        ax.text(t + max(total) * 0.008, i + h / 2, str(t), va="center", fontsize=8.2, color="#3a5a8c")
        ax.text(m + max(total) * 0.008, i - h / 2, str(m), va="center", fontsize=8.2, color="#a11d1d")
    ax.set_yticks(y)
    ax.set_yticklabels(names, fontsize=9.2)
    ax.set_xlabel("岗位数")
    ax.set_xlim(0, max(total) * 1.14)
    ax.set_title("各公司在招岗位数与 RAG/本体方向命中数", fontsize=12.5, fontweight="bold")
    ax.grid(axis="x", linestyle="--", alpha=0.25)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(fontsize=9, frameon=False, loc="lower right")
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_roles(roles, out):
    labels = list(roles)
    vals = [roles[k] for k in labels]
    fig, ax = plt.subplots(figsize=(8.4, 3.6))
    bars = ax.barh(labels, vals, color=["#d62728", "#e8833a", "#8aa4c8", "#bdbdbd"][:len(labels)], edgecolor="white")
    for b, v in zip(bars, vals):
        ax.text(b.get_width() + max(vals) * 0.015, b.get_y() + b.get_height() / 2, str(v),
                va="center", fontsize=9, color="#333")
    ax.set_xlabel("命中岗位数")
    ax.set_title("命中岗位的职能分布", fontsize=12, fontweight="bold")
    ax.set_xlim(0, max(vals) * 1.12)
    ax.grid(axis="x", linestyle="--", alpha=0.28)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)


def render_md(cfg, meta, res, md_path, charts):
    today = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    core = [r for r in res["kw_rows"] if r["core"]]
    upper = [r for r in res["kw_rows"] if not r["core"]]
    skills = res["skills"]
    core_hits = res["core_hits"]

    lines = [
        "# GraphRAG / Ontology 岗位与技能（公司自有招聘板）",
        "",
        f"抓取时间 {meta['fetched_at']}，来源 Greenhouse / Ashby 公开职位接口，"
        f"**{meta['companies_ok']}/{meta['companies_total']} 家公司可用，{meta['jobs_total']} 个在招岗位**，"
        f"其中 {len(core_hits)} 个命中核心词（GraphRAG / Ontology / NaiveRAG / LLMWiki）。",
        "",
        "## 一、四个核心词的覆盖情况",
        "",
        "| 关键词 | 命中岗位 | 涉及公司 | 说明 |",
        "|---|---|---|---|",
    ]
    for r in core:
        lines.append(f"| {r['label']} | {r['jobs']} | {r['companies']} | {r['note']} |")

    lines += [
        "",
        "结论：**LLMWiki 与 NaiveRAG 在 {n} 个岗位里 0 命中**。这两个词不是招聘用语——LLMWiki 属特定项目名，"
        "NaiveRAG 是论文/博客里的对照基线写法，公司只会写 GraphRAG / knowledge graph / RAG。".format(n=meta["jobs_total"]),
        "",
        "## 二、上位词（真实检索口径）",
        "",
        "| 关键词 | 命中岗位 | 涉及公司 |",
        "|---|---|---|",
    ]
    for r in upper:
        lines.append(f"| {r['label']} | {r['jobs']} | {r['companies']} |")

    lines += [
        "",
        "## 三、命中岗位明细",
        "",
        "| 公司 | 岗位 | 地点 | 命中词 | 链接 |",
        "|---|---|---|---|---|",
    ]
    focus_keys = ["graphrag", "ontology", "naiverag", "llmwiki", "knowledge_graph"]
    label = {k["key"]: k["label"] for k in cfg["keywords"]}
    for h in sorted(core_hits, key=lambda x: (x["company"], x["title"])):
        hits = [label[k] for k in h["hits"] if k in focus_keys] or [label[k] for k in h["hits"]][:2]
        lines.append(f"| {h['company']} | {h['title']} | {h['location'].split(';')[0]} | {'、'.join(hits)} | [JD]({h['url']}) |")

    lines += [
        "",
        "## 四、技能要求",
        "",
        f"![技能频次]({charts['skills']})",
        "",
        "| 技能 | 命中岗位数 | 占比 |",
        "|---|---|---|",
    ]
    base = max(1, meta["hits_total"])
    for s in skills[:18]:
        lines.append(f"| {s['skill']} | {s['jobs']} | {s['jobs'] / base * 100:.1f}% |")

    core_skills = []
    for spec in cfg["skill_keywords"]:
        n = sum(1 for h in core_hits if re.search(spec["pattern"], h.get("text", ""), re.I))
        if n:
            core_skills.append((spec["label"], n))
    core_skills.sort(key=lambda kv: -kv[1])
    lines += [
        "",
        "### 核心岗位（GraphRAG / Ontology）的技能要求",
        "",
        "| 技能 | 岗位数（分母 {}） |".format(len(core_hits)),
        "|---|---|",
    ]
    for label_, n in core_skills:
        lines.append(f"| {label_} | {n} |")

    lines += [
        "",
        "## 五、公司分布",
        "",
        f"![公司分布]({charts['companies']})",
        "",
        "## 六、职能与地点",
        "",
        f"![职能分布]({charts['roles']})",
        "",
        "| 职能 | 命中岗位 |",
        "|---|---|",
    ]
    for k, v in res["roles"].most_common():
        lines.append(f"| {k} | {v} |")

    lines += [
        "",
        "地点 TOP：",
        "",
        "| 地点 | 命中岗位 |",
        "|---|---|",
    ]
    for k, v in res["locs"].most_common(8):
        lines.append(f"| {k or '未标注'} | {v} |")

    lines += [
        "",
        "## 七、口径与局限",
        "",
        "- 公司池固定为配置里的 18 家 AI/数据/图数据库公司，只代表这些公司的在招结构，不是全市场。",
        f"- 命中为 JD 全文正则匹配，{meta['jobs_total']} 个岗位中 {meta['hits_total']} 个至少命中一个词；"
        "宽口径词（RAG、agent、LLM）会命中大量非该方向岗位，已在报告里分核心词/上位词两层展示。",
        "- Greenhouse / Ashby 为公司官方招聘板，正文为英文，因此中文写法（如「本体」「知识图谱」）不在本口径内。",
        "- 原始抓取与逐家状态见 `data/external/ats/latest/meta.json`。",
        "",
        "## 复抓",
        "",
        "```bash",
        "python3 scripts/fetch_ats_jobs.py --force   # 抓取 18 家 ATS 岗位",
        "python3 scripts/build_ats_report.py         # 统计 + 出图 + 生成本页",
        "```",
        "",
        f"_报告生成于 {today}_",
    ]
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report-dir", default=None)
    args = ap.parse_args()

    cfg, index, hits, meta = load_latest()
    res = analyse(cfg, index, hits, meta)

    if args.report_dir:
        report_dir = args.report_dir
    else:
        candidates = sorted(os.path.basename(os.path.dirname(p))
                            for p in glob.glob(os.path.join(ROOT, "reports", "*", "analysis.json")))
        report_dir = os.path.join("reports", candidates[-1])
    out_dir = os.path.join(ROOT, report_dir)
    os.makedirs(out_dir, exist_ok=True)

    outs = cfg["outputs"]
    charts = {"skills": outs["chart_skills"], "companies": outs["chart_companies"], "roles": outs["chart_roles"]}
    plot_skills(res["skills"], os.path.join(out_dir, charts["skills"]), len(hits))
    plot_companies(res["per_company"], res["per_company_hits"], os.path.join(out_dir, charts["companies"]))
    plot_roles(res["roles"], os.path.join(out_dir, charts["roles"]))
    render_md(cfg, meta, res, os.path.join(out_dir, outs["report_md"]), charts)

    print(f"公司 {meta['companies_ok']}/{meta['companies_total']} | 岗位 {meta['jobs_total']} | 命中 {meta['hits_total']} | 核心命中 {len(res['core_hits'])}")
    print("输出：" + os.path.relpath(out_dir, ROOT) + " / " + " / ".join(list(charts.values()) + [outs["report_md"]]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
