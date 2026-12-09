#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 Indeed Hiring Lab 指数算成可读的板块增速，并出图 + Markdown。

口径（来自 config/external_trends.json）：
- index 为相对 2020-02-01 基线的水平值（100 = 基线），同比必须用水平值比值，不能直接相减指数；
  即 level = (100 + index) / 100，增速 = level_now / level_ref - 1。
- 参照日取目标窗口内最近的有数据日期（容差 tolerance_days）。

用法：
    python3 scripts/build_external_trends.py [--report-dir reports/<日期>]
"""
import argparse
import csv
import datetime as dt
import glob
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "STHeiti", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "config", "external_trends.json")
PALETTE = ["#d62728", "#ff7f0e", "#2ca02c", "#1f77b4", "#9467bd", "#8c564b", "#17becf"]


def load_series(path):
    series = {}
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("variable") != "total postings":
                continue
            try:
                value = float(row["indeed_job_postings_index"])
            except (KeyError, TypeError, ValueError):
                continue
            series.setdefault(row["display_name"], {})[row["date"]] = value
    return {k: dict(sorted(v.items())) for k, v in series.items()}


def load_country_series(path):
    series = {}
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("variable") != "total postings":
                continue
            try:
                value = float(row["indeed_job_postings_index_SA"])
            except (KeyError, TypeError, ValueError):
                continue
            series[row["date"]] = value
    return dict(sorted(series.items()))


def pick_ref(dates, now, days, tolerance):
    target = dt.date.fromisoformat(now) - dt.timedelta(days=days)
    best, best_gap = None, None
    for d in dates:
        gap = abs((dt.date.fromisoformat(d) - target).days)
        if best_gap is None or gap < best_gap:
            best, best_gap = d, gap
    return best if best_gap is not None and best_gap <= tolerance else None


def growth(series, now, ref):
    if not ref or now not in series or ref not in series:
        return None
    lv_now = (100 + series[now]) / 100
    lv_ref = (100 + series[ref]) / 100
    if lv_ref <= 0:
        return None
    return round((lv_now / lv_ref - 1) * 100, 1)


def build(cfg):
    latest = os.path.join(ROOT, cfg["outputs"]["latest_dir"])
    with open(os.path.join(latest, "meta.json"), encoding="utf-8") as f:
        meta = json.load(f)

    files = {f["level"]: f for f in meta["files"]}
    sector_path = os.path.join(latest, files["sector"]["name"])
    country_path = os.path.join(latest, files["country"]["name"])
    sectors = load_series(sector_path)
    country = load_country_series(country_path)

    windows = cfg["growth_windows"]
    tol = windows["tolerance_days"]
    now = files["sector"]["data_until"]

    zh = {m["en"]: m for m in cfg["sector_map"]}
    zh_all = cfg.get("sector_zh", {})
    rows = []
    for name, series in sectors.items():
        dates = list(series)
        rows.append({
            "sector": name,
            "zh": zh.get(name, {}).get("zh") or zh_all.get(name) or name,
            "focus": zh.get(name, {}).get("focus", False),
            "index": round(series[now], 1),
            "mom": growth(series, now, pick_ref(dates, now, windows["mom_days"], tol)),
            "qoq": growth(series, now, pick_ref(dates, now, windows["qoq_days"], tol)),
            "yoy": growth(series, now, pick_ref(dates, now, windows["yoy_days"], tol)),
            "year_high": round(max(v for d, v in series.items() if d >= (dt.date.fromisoformat(now) - dt.timedelta(days=365)).isoformat()), 1),
            "year_low": round(min(v for d, v in series.items() if d >= (dt.date.fromisoformat(now) - dt.timedelta(days=365)).isoformat()), 1),
        })

    rows.sort(key=lambda r: (r["yoy"] is None, -(r["yoy"] or 0)))
    total = {
        "index": round(country[now], 1),
        "mom": growth(country, now, pick_ref(list(country), now, windows["mom_days"], tol)),
        "qoq": growth(country, now, pick_ref(list(country), now, windows["qoq_days"], tol)),
        "yoy": growth(country, now, pick_ref(list(country), now, windows["yoy_days"], tol)),
    }

    result = {
        "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": meta["source"],
        "source_repo": meta["repo"],
        "fetched_at": meta["fetched_at"],
        "data_until": now,
        "baseline": meta["baseline"],
        "units": "indeed_job_postings_index（2020-02-01 = 100）",
        "growth_formula": "level=(100+index)/100；增速=level_now/level_ref-1；参照日=窗口内最近有数据日",
        "us_total": total,
        "sectors": rows,
    }
    out_json = os.path.join(ROOT, cfg["outputs"]["growth_json"])
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    return result, sectors, country


def plot_sectors(result, sectors, country, out_png):
    focus = [r for r in result["sectors"] if r["focus"]]
    fig, ax = plt.subplots(figsize=(10.4, 6.2))
    start = "2022-01-01"
    for i, row in enumerate(focus):
        series = sectors[row["sector"]]
        xs = [d for d in series if d >= start]
        ys = [series[d] for d in xs]
        ax.plot(xs, ys, linewidth=1.8, color=PALETTE[i % len(PALETTE)],
                label=f"{row['zh']}（YoY {row['yoy']:+.1f}%）" if row["yoy"] is not None else row["zh"])
    xs = [d for d in country if d >= start]
    ax.plot(xs, [country[d] for d in xs], linewidth=1.4, linestyle="--", color="#444",
            label=f"美国整体（YoY {result['us_total']['yoy']:+.1f}%）")
    ax.axhline(100, color="#999", linewidth=0.9, alpha=0.7)
    ax.set_ylabel("岗位发布指数（2020-02-01 = 100）")
    ax.set_title("美国软件/数据/研发类岗位发布指数（Indeed Hiring Lab，季节性调整）", fontsize=12.5, fontweight="bold")
    ax.grid(True, linestyle="--", alpha=0.28)
    ax.spines[["top", "right"]].set_visible(False)
    step = max(1, len(xs) // 9)
    ax.set_xticks(xs[::step])
    ax.tick_params(axis="x", rotation=0, labelsize=8.5)
    ax.legend(fontsize=8.2, frameon=False)
    fig.text(0.012, 0.012, f"数据截止 {result['data_until']}；来源 github.com/hiring-lab/job_postings_tracker（周更）；指数为相对疫情前基线的水平值。",
             fontsize=7.4, color="#555")
    fig.tight_layout(rect=[0, 0.035, 1, 1])
    fig.savefig(out_png, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_ranking(result, out_png):
    rows = [r for r in result["sectors"] if r["yoy"] is not None]
    rows.sort(key=lambda r: r["yoy"])
    top = rows[-10:]
    bottom = rows[:5]
    merged = bottom + [None] + top
    labels, vals, colors = [], [], []
    for r in merged:
        if r is None:
            labels.append("⋯")
            vals.append(0.0)
            colors.append("#eeeeee")
            continue
        labels.append(f"{r['zh']}")
        vals.append(r["yoy"])
        colors.append("#d62728" if r["yoy"] >= 0 else "#1f77b4")
    fig, ax = plt.subplots(figsize=(9.8, 6.6))
    bars = ax.barh(labels, vals, color=colors, edgecolor="white")
    for bar, v in zip(bars, vals):
        if v == 0 and bar.get_width() == 0:
            continue
        ax.text(bar.get_width() + (0.4 if v >= 0 else -0.4), bar.get_y() + bar.get_height() / 2,
                f"{v:+.1f}%", va="center", ha="left" if v >= 0 else "right", fontsize=8.6, color="#222")
    ax.axvline(0, color="#666", linewidth=1)
    ax.set_xlabel("同比增速（%，当前 vs 一年前，按指数水平值计算）")
    ax.set_title("美国 47 个职业板块岗位量同比增速：末 5 名 / 前 10 名", fontsize=12.5, fontweight="bold")
    ax.grid(axis="x", linestyle="--", alpha=0.28)
    ax.spines[["top", "right"]].set_visible(False)
    pad = max(abs(v) for v in vals) * 0.18
    ax.set_xlim(min(vals) - pad * 1.6, max(vals) + pad * 1.6)
    fig.text(0.012, 0.012, f"数据截止 {result['data_until']}；Indeed Hiring Lab 岗位发布指数（季节性调整，基线 2020-02-01=100）。",
             fontsize=7.4, color="#555")
    fig.tight_layout(rect=[0, 0.04, 1, 1])
    fig.savefig(out_png, dpi=150, bbox_inches="tight")
    plt.close(fig)


def render_md(result, anchor_cfg, md_path, chart1, chart2):
    t = result["us_total"]
    focus = [r for r in result["sectors"] if r["focus"]]
    speed = [r for r in result["sectors"] if r["yoy"] is not None][:5]
    slow = [r for r in result["sectors"] if r["yoy"] is not None][-5:]

    def pct(v):
        return "—" if v is None else f"{v:+.1f}%"

    lines = [
        "# 外部增速对照（Indeed Hiring Lab）",
        "",
        f"数据源：`{result['source']}`（{result['source_repo']}），指标为岗位发布指数，"
        f"基线 2020-02-01 = 100，季节性调整。**数据截止 {result['data_until']}**，抓取于 {result['fetched_at']}。",
        "",
        "## 全局",
        "",
        "| 口径 | 指数 | 环比(30d) | 近一季(91d) | 同比(365d) |",
        "|---|---|---|---|---|",
        f"| 美国整体 | {t['index']} | {pct(t['mom'])} | {pct(t['qoq'])} | {pct(t['yoy'])} |",
        "",
        "## 与本项目方向对标的板块",
        "",
        "| 板块 | 对标本地方向 | 指数 | 环比(30d) | 近一季(91d) | 同比(365d) | 近一年区间 |",
        "|---|---|---|---|---|---|---|",
    ]
    anchor = {m["en"]: m for m in anchor_cfg}
    for r in focus:
        lines.append(
            f"| {r['zh']} | {anchor.get(r['sector'], {}).get('local_anchor') or '—'} | {r['index']} | "
            f"{pct(r['mom'])} | {pct(r['qoq'])} | {pct(r['yoy'])} | {r['year_low']}–{r['year_high']} |"
        )

    lines += [
        "",
        "## 增速最快 / 最慢（同比）",
        "",
        "| 增速靠前 | 同比 | 增速靠后 | 同比 |",
        "|---|---|---|---|",
    ]
    for f, s in zip(speed, slow):
        lines.append(f"| {f['zh']} | {pct(f['yoy'])} | {s['zh']} | {pct(s['yoy'])} |")

    lines += [
        "",
        f"![重点板块指数走势]({chart1})",
        "",
        f"![板块同比增速排名]({chart2})",
        "",
        "## 口径提醒",
        "",
        "- index 是相对 2020-02-01 基线的水平值，同比用 `(100+index_now)/(100+index_ref)-1` 计算，直接相减指数会失真。",
        "- 这是美国市场数据，只能给方向与量级参照，不能当作中国岗位量；本项目的本地环比仍需同口径多期快照。",
        "- 板块是 Indeed 按职位名归一化后的 47 类职业，不是技术栈；`软件开发` 同时包含前端/后端/移动端。",
        "- 官方为日频数据、仓库周更，因此 `数据截止` 通常滞后抓取日 1–3 周，属正常。",
        "",
        "## 复抓",
        "",
        "```bash",
        "python3 scripts/fetch_indeed_trends.py --force   # 抓取并过质量闸门",
        "python3 scripts/build_external_trends.py         # 计算增速 + 出图 + 生成本页",
        "```",
    ]
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report-dir", default=None)
    args = ap.parse_args()

    with open(CONFIG, encoding="utf-8") as f:
        cfg = json.load(f)

    result, sectors, country = build(cfg)

    if args.report_dir:
        report_dir = args.report_dir
    else:
        candidates = sorted(os.path.basename(os.path.dirname(p))
                            for p in glob.glob(os.path.join(ROOT, "reports", "*", "analysis.json")))
        report_dir = os.path.join("reports", candidates[-1])
    out_dir = os.path.join(ROOT, report_dir)
    os.makedirs(out_dir, exist_ok=True)

    chart1 = cfg["outputs"]["chart"]
    chart2 = "chart_external_ranking.png"
    plot_sectors(result, sectors, country, os.path.join(out_dir, chart1))
    plot_ranking(result, os.path.join(out_dir, chart2))
    render_md(result, cfg["sector_map"], os.path.join(out_dir, cfg["outputs"]["report_md"]), chart1, chart2)

    t = result["us_total"]
    yoy = "—" if t["yoy"] is None else f"{t['yoy']:+.1f}%"
    print(f"数据截止 {result['data_until']} | 美国整体指数 {t['index']} | 同比 {yoy}")
    print(f"输出 {os.path.relpath(out_dir, ROOT)}：{chart1} / {chart2} / {cfg['outputs']['report_md']}")
    return 0


if __name__ == "__main__":
    main()
