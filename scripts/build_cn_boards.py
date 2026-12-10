#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""国内大厂岗位分析：关键词 × 公司 × 城市 × 技能频次。

输入 data/external/cn_boards/latest/{jobs.json,meta.json}（由 fetch_cn_boards.py 产出），
技能正则复用 config/external_ats.json 的 skill_keywords，避免两套词表。

用法：
    python3 scripts/build_cn_boards.py [--report-dir reports/<日期>]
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
CFG = os.path.join(ROOT, "config", "cn_company_boards.json")
SKILL_CFG = os.path.join(ROOT, "config", "external_ats.json")
PALETTE = ["#2b6cb0", "#d62728", "#2ca02c", "#e8833a", "#6b46c1"]

FOCUS_SKILLS = {"GraphRAG", "RAG", "Knowledge Graph", "Ontology", "向量库 / Vector DB", "LangChain",
                "LlamaIndex", "LLM", "Agent", "Prompt Engineering", "Embeddings", "Python", "Java",
                "评测 / Evaluation", "MCP"}


def load():
    with open(CFG, encoding="utf-8") as f:
        cfg = json.load(f)
    with open(SKILL_CFG, encoding="utf-8") as f:
        skill_cfg = json.load(f)
    base = os.path.join(ROOT, cfg["outputs"]["latest_dir"])
    with open(os.path.join(base, "jobs.json"), encoding="utf-8") as f:
        jobs = json.load(f)
    with open(os.path.join(base, "meta.json"), encoding="utf-8") as f:
        meta = json.load(f)
    return cfg, skill_cfg, jobs, meta


def analyse(cfg, skill_cfg, jobs):
    companies = [s["label"] for s in cfg["sources"]]
    keywords = [(k["key"], k["label"]) for k in cfg["keywords"]]

    grid = collections.defaultdict(collections.Counter)
    for j in jobs:
        grid[j["keyword"]][j["company"]] += 1
    kw_totals = {key: sum(grid[key].values()) for key, _ in keywords}

    skills = []
    for spec in skill_cfg["skill_keywords"]:
        if spec["label"] not in FOCUS_SKILLS:
            continue
        n = sum(1 for j in jobs if re.search(spec["pattern"], j.get("jd", ""), re.I))
        if n:
            skills.append({"skill": spec["label"], "jobs": n})
    skills.sort(key=lambda r: -r["jobs"])

    cities = collections.Counter()
    for j in jobs:
        loc = (j.get("location") or "").split("、")[0].strip() or "未标注"
        if loc.endswith("市") and len(loc) > 2:
            loc = loc[:-1]
        cities[loc] += 1

    per_company = collections.Counter(j["company"] for j in jobs)
    seen = collections.defaultdict(set)
    for j in jobs:
        seen[j["company"]].add((j["title"], j["location"]))
    kw_effective = {}
    for comp in companies:
        distinct = len(seen[comp])
        total_rows = sum(res_kw for res_kw in (grid[k][comp] for k, _ in keywords))
        kw_effective[comp] = {"distinct": distinct, "rows": total_rows,
                              "effective": total_rows > 0 and distinct / total_rows > 0.5}
    jd_med = sorted(j.get("jd_len", 0) for j in jobs)
    return {
        "grid": grid, "companies": companies, "keywords": keywords, "kw_effective": kw_effective,
        "kw_totals": kw_totals, "skills": skills, "cities": cities,
        "per_company": per_company,
        "jd_median": jd_med[len(jd_med) // 2] if jd_med else 0,
    }


def plot_grid(res, out):
    kw_labels = [lbl for _, lbl in res["keywords"]]
    comps = res["companies"]
    fig, ax = plt.subplots(figsize=(9.4, 5.6))
    bottom = [0] * len(kw_labels)
    for idx, comp in enumerate(comps):
        vals = [res["grid"][key][comp] for key, _ in res["keywords"]]
        ax.bar(kw_labels, vals, bottom=bottom, color=PALETTE[idx % len(PALETTE)], label=comp, edgecolor="white")
        for i, v in enumerate(vals):
            if v:
                ax.text(i, bottom[i] + v / 2, str(v), ha="center", va="center", fontsize=8, color="white")
        bottom = [b + v for b, v in zip(bottom, vals)]
    for i, total in enumerate(bottom):
        ax.text(i, total + max(bottom) * 0.012, str(total), ha="center", fontsize=9, fontweight="bold", color="#222")
    ax.set_ylabel("在招岗位数（去重）")
    ax.set_title("国内大厂各关键词在招岗位数（腾讯 / 网易 / 美团 / 字节）", fontsize=12.5, fontweight="bold")
    ax.legend(fontsize=9, frameon=False)
    ax.grid(axis="y", linestyle="--", alpha=0.25)
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_ylim(0, max(bottom) * 1.15)
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_skills(res, out, total):
    rows = res["skills"][:14][::-1]
    fig, ax = plt.subplots(figsize=(9.2, 5.8))
    labels = [r["skill"] for r in rows]
    vals = [r["jobs"] for r in rows]
    bars = ax.barh(labels, vals, color=["#d62728" if v >= vals[-1] * 0.6 else "#8aa4c8" for v in vals], edgecolor="white")
    for b, v in zip(bars, vals):
        ax.text(b.get_width() + max(vals) * 0.012, b.get_y() + b.get_height() / 2,
                f"{v}（{v / total * 100:.0f}%）", va="center", fontsize=8.3, color="#333")
    ax.set_xlabel(f"要求该技能的岗位数（分母 {total} 个去重岗位）")
    ax.set_title("大厂岗位 JD 技能要求频次", fontsize=12.5, fontweight="bold")
    ax.set_xlim(0, max(vals) * 1.18)
    ax.grid(axis="x", linestyle="--", alpha=0.28)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)


def render_md(cfg, res, meta, md_path, charts):
    def pct(v, total):
        return f"{v / total * 100:.0f}%" if total else "—"

    total = meta["unique"]
    lines = [
        "# 国内大厂岗位分析（腾讯 / 网易 / 美团 / 字节）",
        "",
        f"抓取时间 {meta['fetched_at']}，来源为四家招聘官网公开接口（无需登录/验证码/签名），"
        f"关键词：{'、'.join(k['label'] for k in cfg['keywords'])}。",
        f"共 {meta['records']} 条，去重后 **{total}** 条，JD 正文中位长度 {res['jd_median']} 字。",
        "",
        "## 一、关键词 × 公司",
        "",
        f"![关键词分布]({charts['sources']})",
        "",
        "| 关键词 | " + " | ".join(res["companies"]) + " | 合计 |",
        "|---|" + "---|" * len(res["companies"]) + "---|",
    ]
    for key, label in res["keywords"]:
        row = [str(res["grid"][key][c]) for c in res["companies"]]
        lines.append(f"| {label} | " + " | ".join(row) + f" | {res['kw_totals'][key]} |")

    lines += [
        "",
        "| 公司 | 岗位数 | 占比 |",
        "|---|---|---|",
    ]
    for comp in res["companies"]:
        n = res["per_company"][comp]
        lines.append(f"| {comp} | {n} | {pct(n, total)} |")

    stale = [c for c in res["companies"] if res["kw_effective"][c]["rows"] and not res["kw_effective"][c]["effective"]]
    lines += [
        "",
        "## 二、关键词是否生效（数据质量）",
        "",
        "| 公司 | 返回行数 | 去重岗位 | 判定 |",
        "|---|---|---|---|",
    ]
    for comp in res["companies"]:
        e = res["kw_effective"][comp]
        verdict = "生效" if e["effective"] else ("keyword 未生效：不同关键词返回同一批岗位" if e["rows"] else "无数据")
        lines.append(f"| {comp} | {e['rows']} | {e['distinct']} | {verdict} |")
    if stale:
        lines += ["", f"**{('、'.join(stale))} 的接口忽略 keyword 参数**，其岗位只能按「首页全量」看，不参与关键词结构对比。"]

    lines += [
        "",
        "## 三、技能要求",
        "",
        f"![技能频次]({charts['skills']})",
        "",
        "| 技能 | 岗位数 | 占比 |",
        "|---|---|---|",
    ]
    for s in res["skills"][:16]:
        lines.append(f"| {s['skill']} | {s['jobs']} | {pct(s['jobs'], total)} |")

    lines += [
        "",
        "## 四、城市分布",
        "",
        "| 城市 | 岗位数 |",
        "|---|---|",
    ]
    for city, n in res["cities"].most_common(10):
        lines.append(f"| {city} | {n} |")

    lines += [
        "",
        "## 五、口径提醒",
        "",
        "- 四家官网接口**不返回薪资**，本文只做岗位量、城市、技能与 JD 长度，薪资仍以 BOSS 快照为准。",
        "- 关键词为单轮搜索的首页结果（每家每词分页 1 页），不等于该方向全量；用于横向对比四家结构，不做市场规模结论。",
        "- 去重键为「公司 + 岗位名 + 地点」，同岗多关键词命中只保留一条。",
        f"- 抓取错误 {len(meta['errors'])} 条，明细见 `data/external/cn_boards/latest/meta.json`。",
        "",
        "## 六、复抓",
        "",
        "```bash",
        "python3 scripts/fetch_cn_boards.py --force    # 四家 × 5 个关键词",
        "python3 scripts/build_cn_boards.py            # 统计 + 出图 + 生成本页",
        "```",
        "",
        f"_报告生成于 {dt.datetime.now().astimezone().strftime('%Y-%m-%d %H:%M')}_",
    ]
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report-dir", default=None)
    args = ap.parse_args()

    cfg, skill_cfg, jobs, meta = load()
    res = analyse(cfg, skill_cfg, jobs)

    if args.report_dir:
        report_dir = args.report_dir
    else:
        candidates = sorted(os.path.basename(os.path.dirname(p))
                            for p in glob.glob(os.path.join(ROOT, "reports", "*", "analysis.json")))
        report_dir = os.path.join("reports", candidates[-1])
    out_dir = os.path.join(ROOT, report_dir)
    os.makedirs(out_dir, exist_ok=True)

    outs = cfg["outputs"]
    charts = {"sources": outs["chart_sources"], "skills": outs["chart_skills"]}
    plot_grid(res, os.path.join(out_dir, charts["sources"]))
    plot_skills(res, os.path.join(out_dir, charts["skills"]), meta["unique"])
    render_md(cfg, res, meta, os.path.join(out_dir, outs["report_md"]), charts)

    print(f"岗位 {meta['records']} 去重 {meta['unique']} | JD 中位 {res['jd_median']} 字")
    print("输出：" + os.path.relpath(out_dir, ROOT) + " / " + " / ".join(list(charts.values()) + [outs["report_md"]]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
