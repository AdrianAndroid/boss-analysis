#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨期岗位趋势折线图。

读取 data/processed/<日期>/by_source/*.json，按来源统计岗位数，
输出两张折线图到 reports/<最新日期>/：
- chart_trend_lines.png   各来源岗位数走势（原始量级）
- chart_trend_share.png   各来源占比走势（剔除总量波动，看结构迁移）

注意：各期采集覆盖不同（11-22 起大量 tab 未采全），数量走势同时包含
采集口径变化与市场变化，仅结构占比可作弱解释。
"""
import glob
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "STHeiti", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SOURCES = [
    ("ai_agent", "AI/大模型/Agent", "#d62728"),
    ("fde", "FDE 前置部署", "#ff7f0e"),
    ("harmonyos", "鸿蒙开发", "#2ca02c"),
    ("android", "Android", "#1f77b4"),
    ("recommend", "推荐算法", "#9467bd"),
]


def load():
    dates = sorted(
        os.path.basename(os.path.dirname(p))
        for p in glob.glob(os.path.join(ROOT, "data", "processed", "*", "jobs_clean.json"))
    )
    counts = {key: [] for key, _, _ in SOURCES}
    totals = []
    for d in dates:
        with open(os.path.join(ROOT, "data", "processed", d, "jobs_clean.json"), encoding="utf-8") as f:
            clean = json.load(f)
        total = len({r.get("job_key") for r in clean["records"]
                     if r.get("job_key") and not r.get("dup_of") and not r.get("dropped")})
        for key, _, _ in SOURCES:
            path = os.path.join(ROOT, "data", "processed", d, "by_source", f"{key}.json")
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                n = len(data["records"]) if isinstance(data, dict) and "records" in data else len(data)
            else:
                n = 0
            counts[key].append(n)
        totals.append(total)
    return dates, counts, totals


def labels_of(dates):
    return [d[5:].replace("-", "/") for d in dates]


def draw_counts(dates, counts, totals, out):
    fig, ax = plt.subplots(figsize=(9.6, 6.0))
    x = list(range(len(dates)))
    ax2 = ax.twinx()
    ax2.plot(x, totals, marker="s", linewidth=1.6, linestyle="--", color="#555", label="合计（右轴）")
    ax2.set_ylabel("合计（去重后在招条数）", color="#555")
    ax2.spines[["top"]].set_visible(False)
    for key, name, color in SOURCES:
        ax.plot(x, counts[key], marker="o", linewidth=2.2, color=color, label=name)
        for xi, yi in zip(x, counts[key]):
            ax.annotate(f"{yi}", (xi, yi), textcoords="offset points", xytext=(0, 7),
                        ha="center", fontsize=7.8, color=color)
    ax.set_xticks(x)
    ax.set_xticklabels(labels_of(dates))
    ax.set_ylabel("本期在招岗位数（条）")
    ax.set_title("各岗位方向在招数量走势（2026 年 4 期快照）", fontsize=13, fontweight="bold")
    ax.grid(True, linestyle="--", alpha=0.3)
    ax.spines[["top", "right"]].set_visible(False)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, fontsize=9, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.09), ncol=6)
    fig.text(0.012, 0.012,
             "注：各期采集覆盖不一致（11/22 起部分来源未采全、12/07 扩至六城），数量变化含口径因素，不等同市场收缩；"
             "单一岗位可同时命中多个方向（如 AI 与 FDE），故五条之和大于合计。",
             fontsize=7.6, color="#555")
    fig.tight_layout(rect=[0, 0.07, 1, 1])
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)


def draw_share(dates, counts, out):
    fig, ax = plt.subplots(figsize=(9.6, 6.0))
    x = list(range(len(dates)))
    shares = {}
    for key, _, _ in SOURCES:
        vals = counts[key]
        tot = [sum(counts[k][i] for k, _, _ in SOURCES) or 1 for i in range(len(dates))]
        shares[key] = [v / t * 100 for v, t in zip(vals, tot)]
    used = []
    for key, name, color in SOURCES:
        ax.plot(x, shares[key], marker="o", linewidth=2.2, color=color, label=name)
        last = shares[key][-1]
        dy = 0
        while any(abs(last + dy - u) < 1.8 for u in used):
            dy += 1.8
        used.append(last + dy)
        ax.annotate(f"{last:.1f}%", (x[-1], last), textcoords="offset points",
                    xytext=(10, dy * 11), ha="left", va="center", fontsize=8.4, color=color)
    ax.set_xticks(x)
    ax.set_xticklabels(labels_of(dates))
    ax.set_ylabel("占本期样本比重（%）")
    ax.set_title("各岗位方向占比走势（结构迁移）", fontsize=13, fontweight="bold")
    ax.grid(True, linestyle="--", alpha=0.3)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(fontsize=9, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.09), ncol=5)
    fig.text(0.012, 0.012,
             "注：占比同样受采集口径影响；12/07 期 AI 与 FDE 合计占比过半，主因这两组检索组采全、其余 tab 覆盖收窄。",
             fontsize=7.6, color="#555")
    fig.tight_layout(rect=[0, 0.04, 1, 1])
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)


def main():
    dates, counts, totals = load()
    if not dates:
        raise SystemExit("未找到 data/processed/*/jobs_clean.json")
    out_dir = os.path.join(ROOT, "reports", dates[-1])
    os.makedirs(out_dir, exist_ok=True)
    draw_counts(dates, counts, totals, os.path.join(out_dir, "chart_trend_lines.png"))
    draw_share(dates, counts, os.path.join(out_dir, "chart_trend_share.png"))
    print("期次:", ", ".join(dates))
    for key, name, _ in SOURCES:
        print(f"  {name}: {counts[key]}")
    print("合计:", totals)
    print("输出:", os.path.join(out_dir, "chart_trend_lines.png"))
    print("输出:", os.path.join(out_dir, "chart_trend_share.png"))


if __name__ == "__main__":
    main()
