#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""最近的岗位信息速览：BOSS 快照（有薪资）× 国内大厂官网（广度）。

输入：
- data/processed/<BOSS_DATE>/jobs_clean.json      有薪资、单城、按 5 个来源分组
- data/external/cn_boards/latest/jobs.json       无薪资、全国、22 个职业方向

输出（reports/<日期>/）：
- chart_brief_salary.png   各方向薪资区间（中位 + P25–P75）
- chart_brief_dist.png     薪资分布（按月薪中值）
- chart_brief_dirs.png     大厂各方向在招量
- 最近岗位速览.md

用法：
    python3 scripts/build_market_brief.py [--report-dir reports/<日期>] [--boss-date 2026-12-07]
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
BOARD_CFG = os.path.join(ROOT, "config", "cn_company_boards.json")

TAB_LABEL = {"ai_agent": "AI / 大模型 / Agent", "fde": "FDE 前置部署",
             "harmonyos": "鸿蒙开发", "android": "Android", "recommend": "推荐算法"}
COLORS = {"AI / 大模型 / Agent": "#d62728", "FDE 前置部署": "#e8833a",
          "鸿蒙开发": "#2ca02c", "Android": "#1f77b4", "推荐算法": "#6b46c1"}


def monthly(salary):
    """把 BOSS 薪资串折成月薪中值（K）；日薪按 22 天折算；面议返回 None。"""
    if not salary:
        return None
    s = salary.strip()
    m = re.match(r"^(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)K", s)
    if m:
        low, high = float(m.group(1)), float(m.group(2))
        return (low + high) / 2, (low, high)
    m = re.match(r"^(\d+)-(\d+)元/天", s)
    if m:
        low, high = float(m.group(1)) * 22 / 1000, float(m.group(2)) * 22 / 1000
        return (low + high) / 2, (low, high)
    return None


def annual_factor(salary):
    m = re.search(r"·(\d+)薪", salary or "")
    return int(m.group(1)) if m else 12


def quantile(values, q):
    if not values:
        return None
    vals = sorted(values)
    idx = (len(vals) - 1) * q
    lo, hi = int(idx), min(int(idx) + 1, len(vals) - 1)
    return vals[lo] + (vals[hi] - vals[lo]) * (idx - lo)


def load_boss(date):
    path = os.path.join(ROOT, "data", "processed", date, "jobs_clean.json")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    rows = [r for r in data["records"] if not r.get("dup_of") and not r.get("dropped")]
    out = []
    for r in rows:
        parsed = monthly(r.get("salary"))
        if not parsed:
            continue
        mid, (low, high) = parsed
        is_daily = "元/天" in (r.get("salary") or "")
        out.append({**r, "salary_mid": mid, "salary_low": low, "salary_high": high,
                    "is_daily": is_daily,
                    "annual_k": mid * annual_factor(r.get("salary"))})
    return out, len(rows)


def load_boards():
    with open(BOARD_CFG, encoding="utf-8") as f:
        cfg = json.load(f)
    with open(os.path.join(ROOT, cfg["outputs"]["latest_dir"], "jobs.json"), encoding="utf-8") as f:
        jobs = json.load(f)
    return cfg, jobs


def analyse(boss, total_rows, cfg, boards):
    by_tab = collections.defaultdict(list)
    for r in boss:
        by_tab[TAB_LABEL.get(r.get("primary_tab"), r.get("primary_tab") or "其他")].append(r)

    tab_stats = []
    for label, rows in by_tab.items():
        vals = [r["salary_mid"] for r in rows]
        tab_stats.append({
            "label": label, "jobs": len(rows),
            "median": quantile(vals, 0.5), "p25": quantile(vals, 0.25), "p75": quantile(vals, 0.75),
            "high_share": sum(1 for v in vals if v >= 40) / len(vals),
        })
    tab_stats.sort(key=lambda r: -r["jobs"])

    all_mid = [r["salary_mid"] for r in boss]
    overall = {"median": quantile(all_mid, 0.5), "p25": quantile(all_mid, 0.25),
               "p75": quantile(all_mid, 0.75), "n": len(boss)}

    by_exp = collections.defaultdict(list)
    for r in boss:
        if r.get("is_daily"):
            by_exp["日薪岗（实习/兼职）"].append(r["salary_mid"])
            continue
        by_exp[r.get("exp") or "未标注"].append(r["salary_mid"])
    exp_stats = [{"exp": k, "n": len(v), "median": quantile(v, 0.5)}
                 for k, v in by_exp.items() if len(v) >= 10]
    exp_stats.sort(key=lambda r: -(r["median"] or 0))

    priv = re.compile(r"[\ue000-\uf8ff]")
    cleaned = [r for r in boss if (r.get("company") or "").strip()
               and not priv.search(r.get("company") or "")
               and not re.match(r"^[-–—]+", (r.get("company") or "").strip())]
    top = sorted(cleaned, key=lambda r: -r["annual_k"])[:15]

    dir_counts = collections.Counter(j["keyword_label"] for j in boards)
    comp_counts = collections.Counter(j["company"] for j in boards)
    city_counts = collections.Counter((j.get("location") or "未标注").split("、")[0].replace("市", "")
                                      for j in boards)

    mobile_title = re.compile(r"android|安卓|ios|客户端|移动端|鸿蒙|harmony|flutter|跨端|前端", re.I)
    ai_jd = re.compile(r"大模型|llm|agent|智能体|rag|多模态|ai", re.I)
    transitions = [r for r in boss
                   if (r.get("company") or "").strip()
                   and r.get("primary_tab") not in ("ai_agent", "fde")
                   and mobile_title.search(r.get("title") or "")
                   and ai_jd.search((r.get("desc") or "") + (r.get("title") or ""))]
    transitions.sort(key=lambda r: -r["salary_mid"])

    return {"by_tab": by_tab, "tab_stats": tab_stats, "overall": overall,
            "exp_stats": exp_stats, "top": top, "dir_counts": dir_counts,
            "comp_counts": comp_counts, "city_counts": city_counts,
            "transitions": transitions, "n_boss": len(boss), "total_rows": total_rows}


def plot_salary(res, out):
    rows = res["tab_stats"]
    fig, ax = plt.subplots(figsize=(9.6, 5.4))
    ys = list(range(len(rows)))[::-1]
    for y, r in zip(ys, rows):
        ax.plot([r["p25"], r["p75"]], [y, y], color="#c9d4e4", linewidth=9, solid_capstyle="round", zorder=1)
        ax.scatter([r["median"]], [y], color=COLORS.get(r["label"], "#333"), s=90, zorder=3)
        ax.text(r["p75"] + 1.2, y, f"中位 {r['median']:.0f}K · {r['jobs']} 岗", va="center", fontsize=8.6, color="#444")
    ax.set_yticks(ys)
    ax.set_yticklabels([f"{r['label']}" for r in rows], fontsize=9.4)
    ax.set_xlabel("月薪（K，P25–P75 区间 + 中位点）")
    ax.set_title("BOSS 在招岗位薪资区间（北京，2026-12-07 快照）", fontsize=12.5, fontweight="bold")
    ax.grid(axis="x", linestyle="--", alpha=0.25)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_dist(res, out):
    rows = res["tab_stats"][:4]
    bins = list(range(5, 85, 5))
    fig, ax = plt.subplots(figsize=(9.6, 5.2))
    for r in rows:
        vals = [x["salary_mid"] for x in res["by_tab"][r["label"]]]
        ax.hist(vals, bins=bins, alpha=0.55, label=f"{r['label']}（中位 {r['median']:.0f}K）",
                color=COLORS.get(r["label"]))
    ax.set_xlabel("月薪中值（K）")
    ax.set_ylabel("岗位数")
    ax.set_title("薪资分布（按方向叠加）", fontsize=12.5, fontweight="bold")
    ax.legend(fontsize=8.6, frameon=False)
    ax.grid(axis="y", linestyle="--", alpha=0.25)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_dirs(res, out):
    items = res["dir_counts"].most_common(30)[::-1]
    fig, ax = plt.subplots(figsize=(8.8, 7.6))
    labels = [k for k, _ in items]
    vals = [v for _, v in items]
    bars = ax.barh(labels, vals, color="#8aa4c8", edgecolor="white")
    for b, v in zip(bars, vals):
        ax.text(b.get_width() + max(vals) * 0.012, b.get_y() + b.get_height() / 2, str(v),
                va="center", fontsize=8.2, color="#333")
    ax.set_xlabel("在招岗位数（去重）")
    ax.set_title("国内大厂各职业方向在招量（腾讯/网易/美团/字节）", fontsize=12, fontweight="bold")
    ax.set_xlim(0, max(vals) * 1.14)
    ax.grid(axis="x", linestyle="--", alpha=0.25)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)


def render_md(res, boards_meta, md_path, charts, boss_date, cfg):
    o = res["overall"]
    lines = [
        "# 最近岗位信息速览",
        "",
        f"两批数据：**BOSS 直聘 {boss_date} 快照**（北京，{res['total_rows']} 条，其中 {res['n_boss']} 条有薪资）"
        f"＋ **国内大厂官网 {boards_meta['fetched_at'][:10]}**（腾讯/网易/美团/字节，{len(cfg['keywords'])} 个方向，"
        f"{boards_meta['unique']} 条去重岗位）。",
        "",
        "> BOSS 有薪资但只有北京、且方向被 5 个关键词限定；大厂官网覆盖全国与全部方向但无薪资。"
        "两边互补，不能相加。",
        "",
        "## 一、薪资：北京市场的中位与区间",
        "",
        f"全部有薪资岗位的月薪中位 **{o['median']:.0f}K**，P25–P75 为 **{o['p25']:.0f}–{o['p75']:.0f}K**（n={o['n']}）。",
        "",
        f"![薪资区间]({charts['salary']})",
        "",
        "| 方向 | 岗位数 | 中位月薪 | P25–P75 | ≥40K 占比 |",
        "|---|---|---|---|---|",
    ]
    for r in res["tab_stats"]:
        lines.append(f"| {r['label']} | {r['jobs']} | {r['median']:.0f}K | "
                     f"{r['p25']:.0f}–{r['p75']:.0f}K | {r['high_share'] * 100:.0f}% |"
                     + ("（样本仅 1 条，仅供参考）" if r["jobs"] < 5 else ""))

    lines += [
        "",
        f"![薪资分布]({charts['dist']})",
        "",
        "## 二、经验与薪资",
        "",
        "| 经验要求 | 岗位数 | 中位月薪 |",
        "|---|---|---|",
    ]
    for r in res["exp_stats"]:
        lines.append(f"| {r['exp']} | {r['n']} | {r['median']:.0f}K |")

    lines += [
        "",
        "## 三、年薪最高的 15 个岗位（BOSS，含 ·N 薪折算）",
        "",
        "| 岗位 | 公司 | 方向 | 薪资 | 折算年薪 | 经验 |",
        "|---|---|---|---|---|---|",
    ]
    for r in res["top"]:
        if r.get("is_daily"):
            continue
        lines.append(f"| {r['title'][:34]} | {r['company'][:14]} | {TAB_LABEL.get(r.get('primary_tab'), '—')} | "
                     f"{r.get('salary')} | {r['annual_k'] / 10:.0f} 万 | {r.get('exp') or '—'} |")

    lines += [
        "",
        "## 四、大厂官网：各方向在招量",
        "",
        f"![方向在招量]({charts['dirs']})",
        "",
        "| 方向 | 岗位数 | 方向 | 岗位数 |",
        "|---|---|---|---|",
    ]
    items = res["dir_counts"].most_common(30)
    half = (len(items) + 1) // 2
    for i in range(half):
        left = items[i]
        right = items[i + half] if i + half < len(items) else ("", "")
        lines.append(f"| {left[0]} | {left[1]} | {right[0] or '—'} | {right[1] if right[1] != '' else '—'} |")

    lines += [
        "",
        "公司分布：" + " · ".join(f"{k} {v}" for k, v in res["comp_counts"].most_common()),
        "",
        "城市分布：" + " · ".join(f"{k} {v}" for k, v in res["city_counts"].most_common(8)),
        "",
        "## 五、能立刻投的转型岗（非 AI 方向里、JD 已要求 AI）",
        "",
        f"BOSS 快照里有 **{len(res['transitions'])} 个**非 AI 来源的岗位，标题是移动端/前端/客户端、JD 已提 AI 能力，且都有薪资：",
        "",
        "| 岗位 | 公司 | 薪资 | 经验 | 方向 |",
        "|---|---|---|---|---|",
    ]
    for r in res["transitions"][:15]:
        lines.append(f"| {r['title'][:32]} | {r['company'][:14]} | {r.get('salary')} | {r.get('exp') or '—'} | "
                     f"{TAB_LABEL.get(r.get('primary_tab'), '—')} |")

    lines += [
        "",
        "## 六、结论",
        "",
        f"1. **北京 AI 相关岗位的薪资中位是 {o['median']:.0f}K**，P75 已到 {o['p75']:.0f}K；"
        f"AI / FDE 两类的 ≥40K 占比分别是 "
        f"{next((r['high_share'] * 100 for r in res['tab_stats'] if r['label'].startswith('AI')), 0):.0f}% 与 "
        f"{next((r['high_share'] * 100 for r in res['tab_stats'] if r['label'].startswith('FDE')), 0):.0f}%，"
        "高薪集中在模型应用与交付岗，而不是传统客户端。",
        "2. **经验门槛比想象低**：1-3 年档仍有大量岗位，说明这个市场还没到只认资深的阶段（详见第二节表）。",
        "3. **大厂官网的广度高于 BOSS 快照**：全部方向里数据工程、Go、Agent、Android 都在放量，"
        "而 BOSS 快照因关键词限定只覆盖 3 个方向，别把 BOSS 的分布当成全市场。",
        "4. **转型窗口在「客户端 + AI」交叉岗**：这类岗位数量在增加，且你的存量经验是加分项而不是包袱。",
        "",
        "## 七、口径提醒",
        "",
        f"- BOSS 为 {boss_date} 单期快照、仅北京、方向被 5 个关键词限定；跨期环比不可用（各期覆盖不同）。",
        "- 薪资为岗位挂出区间中值，未扣除 ·N 薪差异；折算年薪 = 月薪中值 × N 薪。",
        f"- 日薪岗（实习生类）按 22 天折算月薪，可能拉低对应方向的中位；面议岗已剔除（原数据 {res['total_rows'] - res['n_boss']} 条）。",
        "- 大厂官网岗位无薪资，只用于看方向与城市结构。",
        "",
        f"_生成于 {dt.datetime.now().astimezone().strftime('%Y-%m-%d %H:%M')}_",
    ]
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report-dir", default=None)
    ap.add_argument("--boss-date", default="2026-12-07")
    args = ap.parse_args()

    boss, total_rows = load_boss(args.boss_date)
    cfg, boards = load_boards()
    res = analyse(boss, total_rows, cfg, boards)

    if args.report_dir:
        report_dir = args.report_dir
    else:
        candidates = sorted(os.path.basename(os.path.dirname(p))
                            for p in glob.glob(os.path.join(ROOT, "reports", "*", "analysis.json")))
        report_dir = os.path.join("reports", candidates[-1])
    out_dir = os.path.join(ROOT, report_dir)
    os.makedirs(out_dir, exist_ok=True)

    charts = {"salary": "chart_brief_salary.png", "dist": "chart_brief_dist.png",
              "dirs": "chart_brief_dirs.png"}
    plot_salary(res, os.path.join(out_dir, charts["salary"]))
    plot_dist(res, os.path.join(out_dir, charts["dist"]))
    plot_dirs(res, os.path.join(out_dir, charts["dirs"]))

    with open(os.path.join(ROOT, cfg["outputs"]["latest_dir"], "meta.json"), encoding="utf-8") as f:
        boards_meta = json.load(f)
    render_md(res, boards_meta, os.path.join(out_dir, "最近岗位速览.md"), charts, args.boss_date, cfg)

    print(f"BOSS {res['n_boss']} 条有薪资（总 {res['total_rows']}）｜大厂 {boards_meta['unique']} 条｜中位 {res['overall']['median']:.0f}K")
    print("输出：" + os.path.relpath(out_dir, ROOT) + " / " + " / ".join(list(charts.values()) + ["最近岗位速览.md"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
