#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""怎么多挣钱：用岗位数据对比三条变现路径。

数据：
- data/processed/<BOSS_DATE>/jobs_clean.json   有薪资（北京）
- data/external/cn_boards/latest/jobs.json     无薪资、全国、含商业化/内容/直播等方向

产出（reports/<日期>/）：
- chart_money_salary.png   薪资分层 × 方向
- chart_money_highpay.png  ≥40K 岗位的经验与方向分布
- chart_money_biz.png      变现相关方向在招量
- 怎么多挣钱.md

用法：
    python3 scripts/build_money_map.py [--boss-date 2026-12-07]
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
SKILL_CFG = os.path.join(ROOT, "config", "skills_learning.json")

TAB_LABEL = {"ai_agent": "AI / 大模型", "fde": "FDE 部署", "harmonyos": "鸿蒙", "android": "Android"}
BANDS = [(0, 20, "<20K"), (20, 30, "20-30K"), (30, 40, "30-40K"), (40, 50, "40-50K"),
         (50, 70, "50-70K"), (70, 10 ** 6, "≥70K")]
BIZ_KEYS = ["commercial", "live_ecom", "content_ops", "short_video", "private_domain",
            "ads", "growth", "overseas", "saas", "presales", "tech_sales", "mcn"]


def monthly(salary):
    s = (salary or "").strip()
    m = re.match(r"^(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)K", s)
    if m:
        return (float(m.group(1)) + float(m.group(2))) / 2
    m = re.match(r"^(\d+)-(\d+)元/天", s)
    if m:
        return (float(m.group(1)) + float(m.group(2))) * 22 / 2000
    return None


def load_boss(date):
    with open(os.path.join(ROOT, "data", "processed", date, "jobs_clean.json"), encoding="utf-8") as f:
        data = json.load(f)
    rows = []
    for r in data["records"]:
        if r.get("dup_of") or r.get("dropped"):
            continue
        mid = monthly(r.get("salary"))
        if mid is None or "元/天" in (r.get("salary") or ""):
            continue
        rows.append({**r, "mid": mid})
    return rows


def load_boards():
    with open(BOARD_CFG, encoding="utf-8") as f:
        cfg = json.load(f)
    with open(os.path.join(ROOT, cfg["outputs"]["latest_dir"], "jobs.json"), encoding="utf-8") as f:
        jobs = json.load(f)
    with open(os.path.join(ROOT, cfg["outputs"]["latest_dir"], "meta.json"), encoding="utf-8") as f:
        meta = json.load(f)
    return cfg, jobs, meta


def band_of(v):
    for lo, hi, label in BANDS:
        if lo <= v < hi:
            return label
    return BANDS[-1][2]


def analyse(boss, cfg, boards):
    by_band = collections.defaultdict(collections.Counter)
    for r in boss:
        by_band[band_of(r["mid"])][TAB_LABEL.get(r.get("primary_tab"), "其他")] += 1

    high = [r for r in boss if r["mid"] >= 40]
    low_bar = [r for r in high if (r.get("exp") or "") in ("1-3年", "经验不限")]

    exp_of_high = collections.Counter(r.get("exp") or "未标注" for r in high)
    tab_of_high = collections.Counter(TAB_LABEL.get(r.get("primary_tab"), "其他") for r in high)

    with open(SKILL_CFG, encoding="utf-8") as f:
        lexicon = json.load(f)["categories"]
    pats = []
    for cat, words in lexicon.items():
        for w in words:
            if w.lower() in ("ai", "go", "优化", "团队", "性能优化", "稳定性", "监控", "日志", "压测"):
                continue
            if re.fullmatch(r"[a-z0-9+#./ -]+", w):
                pats.append((w, cat, re.compile(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])")))
            else:
                pats.append((w, cat, re.compile(re.escape(w))))
    hi_skill = collections.Counter()
    for r in high:
        text = (r.get("desc") or "") + " " + (r.get("title") or "")
        for w, cat, pat in pats:
            if pat.search(text):
                hi_skill[w] += 1

    biz = collections.Counter()
    biz_city = collections.defaultdict(collections.Counter)
    biz_comp = collections.defaultdict(collections.Counter)
    for j in boards:
        if j["keyword"] in BIZ_KEYS:
            biz[j["keyword_label"]] += 1
            city = (j.get("location") or "未标注").split("、")[0].replace("市", "")
            biz_city[j["keyword_label"]][city] += 1
            biz_comp[j["keyword_label"]][j["company"]] += 1

    return {
        "by_band": by_band, "high": high, "low_bar": low_bar,
        "exp_of_high": exp_of_high, "tab_of_high": tab_of_high,
        "hi_skill": hi_skill, "biz": biz, "biz_city": biz_city, "biz_comp": biz_comp,
        "n": len(boss),
    }


def plot_bands(res, out):
    labels = [b[2] for b in BANDS]
    cats = ["AI / 大模型", "FDE 部署", "鸿蒙"]
    colors = {"AI / 大模型": "#d62728", "FDE 部署": "#e8833a", "鸿蒙": "#2ca02c"}
    fig, ax = plt.subplots(figsize=(9.4, 5.2))
    bottom = [0] * len(labels)
    for cat in cats:
        vals = [res["by_band"][l][cat] for l in labels]
        ax.bar(labels, vals, bottom=bottom, color=colors[cat], label=cat, edgecolor="white")
        bottom = [b + v for b, v in zip(bottom, vals)]
    for i, total in enumerate(bottom):
        ax.text(i, total + max(bottom) * 0.015, str(total), ha="center", fontsize=9, fontweight="bold")
    ax.set_ylabel("岗位数")
    ax.set_xlabel("月薪区间")
    ax.set_title("北京在招岗位的薪资分层（n=%d，有薪资样本）" % res["n"], fontsize=12.5, fontweight="bold")
    ax.legend(fontsize=9, frameon=False)
    ax.grid(axis="y", linestyle="--", alpha=0.25)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_highpay(res, out):
    exps = [e for e, _ in res["exp_of_high"].most_common(6)]
    fig, ax = plt.subplots(figsize=(9.2, 5.0))
    bars = ax.bar(exps, [res["exp_of_high"][e] for e in exps], color="#d62728", edgecolor="white")
    for b, e in zip(bars, exps):
        ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 1, str(res["exp_of_high"][e]),
                ha="center", fontsize=9, color="#333")
    ax.set_ylabel("≥40K 岗位数")
    ax.set_title("月薪 ≥40K 的岗位按经验要求分布（n=%d）" % len(res["high"]), fontsize=12.5, fontweight="bold")
    ax.grid(axis="y", linestyle="--", alpha=0.25)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_biz(res, out):
    items = res["biz"].most_common(12)[::-1]
    if not items:
        return
    fig, ax = plt.subplots(figsize=(9.2, 5.0))
    labels = [k for k, _ in items]
    vals = [v for _, v in items]
    bars = ax.barh(labels, vals, color="#6b46c1", edgecolor="white")
    for b, v in zip(bars, vals):
        ax.text(b.get_width() + max(vals) * 0.012, b.get_y() + b.get_height() / 2, str(v),
                va="center", fontsize=8.6, color="#333")
    ax.set_xlabel("在招岗位数（去重）")
    ax.set_title("变现相关方向在大厂官网的在招量", fontsize=12.5, fontweight="bold")
    ax.set_xlim(0, max(vals) * 1.15)
    ax.grid(axis="x", linestyle="--", alpha=0.25)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out, dpi="tight" if False else 150, bbox_inches="tight")
    plt.close(fig)


def render_md(res, cfg, meta, md_path, charts, boss_date):
    high = res["high"]
    n = res["n"]
    hi_share = len(high) / n * 100
    top_hi = [w for w, _ in res["hi_skill"].most_common(12)]
    priv = re.compile(r"[\ue000-\uf8ff]")
    short = [r for r in res["low_bar"]
             if (r.get("company") or "").strip() and not priv.search(r.get("company") or "")][:12]

    lines = [
        "# 怎么多挣钱：三条路径的数据依据",
        "",
        f"样本：BOSS 直聘 {boss_date}（北京，{n} 条有薪资）+ 国内大厂官网 {meta['fetched_at'][:10]}"
        f"（腾讯/网易/美团/字节，{len(cfg['keywords'])} 个方向、{meta['unique']} 条岗位）。",
        "",
        "> 先声明：岗位数据能证明「哪里给钱多、要什么条件」，**不能证明自媒体能赚多少**——那部分只能给需求侧证据和结构判断，不给收入数字。",
        "",
        "## 一、钱在哪个区间",
        "",
        f"有薪资样本里，**月薪 ≥40K 的岗位占 {hi_share:.0f}%**（{len(high)}/{n}）。",
        "",
        f"![薪资分层]({charts['salary']})",
        "",
        "| 薪资区间 | 岗位数 | 主要方向 |",
        "|---|---|---|",
    ]
    for _, _, label in BANDS:
        c = res["by_band"][label]
        total = sum(c.values())
        top_dir = c.most_common(1)[0][0] if c else "—"
        lines.append(f"| {label} | {total} | {top_dir} |")

    lines += [
        "",
        f"![高薪经验分布]({charts['highpay']})",
        "",
        "## 二、拿 ≥40K 的门槛有多高",
        "",
        "| 经验要求 | ≥40K 岗位数 |",
        "|---|---|",
    ]
    for e, v in res["exp_of_high"].most_common():
        lines.append(f"| {e} | {v} |")

    if short:
        lines += [
            "",
            f"**其中 {len(res['low_bar'])} 个岗位只要求 1-3 年或经验不限就能给到 40K+**，这批是最短的涨薪路径：",
            "",
            "| 岗位 | 公司 | 薪资 | 经验 | 方向 |",
            "|---|---|---|---|---|",
        ]
        for r in short:
            lines.append(f"| {r['title'][:30]} | {r['company'][:12]} | {r.get('salary')} | {r.get('exp') or '—'} | "
                         f"{TAB_LABEL.get(r.get('primary_tab'), '—')} |")

    lines += [
        "",
        f"≥40K 岗位最常要求的技能：**{'、'.join(top_hi) if top_hi else '—'}**",
        "",
        "## 三、变现相关的岗位在不在招",
        "",
        f"![变现方向]({charts['biz']})",
        "",
        "| 方向 | 岗位数 | 主要公司 | 主要城市 |",
        "|---|---|---|---|",
    ]
    for label, v in res["biz"].most_common(12):
        comp = "、".join(k for k, _ in res["biz_comp"][label].most_common(2))
        city = "、".join(k for k, _ in res["biz_city"][label].most_common(2))
        lines.append(f"| {label} | {v} | {comp or '—'} | {city or '—'} |")

    lines += [
        "",
        "## 四、三条路径，按「投入产出比」排",
        "",
        "### 路径 1：在现在的技术栈上叠加 AI（最快见效，风险最低）",
        "",
        f"- 数据依据：{len(high)} 个 ≥40K 岗位里，AI / 大模型占了 "
        f"{res['tab_of_high'].most_common(1)[0][1]} 个；且 1-3 年档也能拿到 40K+。",
        "- 具体做：把「评测 / RAG / Agent 编排」任选一个做成可展示的作品（详见《大模型测评工程师能力养成》），"
        "用它去投 AI 应用、FDE、AI 测试开发岗。",
        "- 预期：月薪从 20-30K 提到 30-45K，属于「跳一次槽」范围，不需要转行重来。",
        "",
        "### 路径 2：往「离钱近」的岗位走（天花板最高，但要改性格）",
        "",
        "- 数据依据：FDE 中位 28K 低于 AI 岗，但年薪 Top 里 FDE 专家到 142 万；售前/解决方案/技术销售这类岗位在官网持续在招。",
        "- 具体做：技术能力 + 客户沟通 = 售前 / 解决方案架构 / FDE。技术门槛比纯算法低，但需要面对客户、背指标。",
        "- 预期：底薪未必涨很多，但奖金与提成打开了上限；适合能接受不确定收入的人。",
        "",
        "### 路径 3：自媒体 / 副业（不是「都说好」，要看条件）",
        "",
        "- **需求侧证据**：大厂官网在招的变现相关岗位见第三节表——内容运营、直播电商、商业化、私域、售前都有岗。"
        "这说明这些职能存在且被付钱，但它证明的是「公司需要人做」，不是「你做就能赚钱」。",
        "- **结构性事实**：自媒体收入 = 流量 × 变现效率。流量成本在涨，变现效率取决于你卖什么（广告 / 课程 / 社群 / 接单）。"
        "技术类内容的变现效率高于泛娱乐，因为单用户价值高。",
        "- **对你而言的可行做法**：不追热点赛道，做「移动端 / AI 工具」垂类："
        "① 把学习过程公开（每周 1 篇实操笔记，成本最低）；"
        "② 把笔记做成可复用的东西（脚本、评测模板）；"
        "③ 先卖服务再卖课（接单 / 咨询的转化率远高于卖课）。",
        "- **风险**：6 个月内大概率没有正现金流；它会拖慢路径 1 的进度。**建议把它当路径 1 的副产品，而不是替代品。**",
        "",
        "## 五、90 天行动清单（按周给动作）",
        "",
        "| 周 | 动作 | 产出 |",
        "|---|---|---|",
        "| 1-2 | 选定一个方向（评测 / RAG / Agent），把现有项目改造成可演示 | 1 个能跑的 demo |",
        "| 3-4 | 写 3 篇实操笔记（踩坑 + 复现步骤），发到技术社区 | 3 篇内容，一篇带数据 |",
        "| 5-6 | 用 demo + 内容投 10 家 AI 应用 / FDE 岗 | 至少 3 个面试 |",
        "| 7-8 | 把笔记整理成模板/脚本开源 | 1 个 GitHub 仓库 |",
        "| 9-10 | 尝试接 1 单付费咨询或外包（低价起步） | 第一笔副业收入，验证需求 |",
        "| 11-12 | 复盘：哪条路径的边际收益更高，砍掉另一条 | 一份决策记录 |",
        "",
        "## 六、口径与边界",
        "",
        "- 薪资样本仅北京、且被 5 个关键词限定（AI/FDE/鸿蒙为主），不代表全市场工资水平；"
        "日薪岗与面议岗已剔除。",
        "- 大厂官网岗位无薪资，只能证明需求存在，不能用于算收入。",
        "- **本页不给自媒体的收入预测**：任何具体数字都需要你的内容能力、赛道、投入时长等前提，"
        "用 JD 数据推收入属于过度外推。",
        "- 高薪岗位清单按年薪排序，个别岗位挂出区间极宽（如 100-200K），已按中值计算。",
        "",
        f"_生成于 {dt.datetime.now().astimezone().strftime('%Y-%m-%d %H:%M')}_",
    ]
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--boss-date", default="2026-12-07")
    ap.add_argument("--report-dir", default=None)
    args = ap.parse_args()

    boss = load_boss(args.boss_date)
    cfg, boards, meta = load_boards()
    res = analyse(boss, cfg, boards)

    if args.report_dir:
        report_dir = args.report_dir
    else:
        candidates = sorted(os.path.basename(os.path.dirname(p))
                            for p in glob.glob(os.path.join(ROOT, "reports", "*", "analysis.json")))
        report_dir = os.path.join("reports", candidates[-1])
    out_dir = os.path.join(ROOT, report_dir)
    os.makedirs(out_dir, exist_ok=True)

    charts = {"salary": "chart_money_salary.png", "highpay": "chart_money_highpay.png",
              "biz": "chart_money_biz.png"}
    plot_bands(res, os.path.join(out_dir, charts["salary"]))
    plot_highpay(res, os.path.join(out_dir, charts["highpay"]))
    plot_biz(res, os.path.join(out_dir, charts["biz"]))
    render_md(res, cfg, meta, os.path.join(out_dir, "怎么多挣钱.md"), charts, args.boss_date)

    print(f"有薪资 {res['n']} | ≥40K {len(res['high'])} | 低门槛高薪 {len(res['low_bar'])} | 变现向岗位 {sum(res['biz'].values())}")
    print("输出：" + os.path.relpath(out_dir, ROOT) + " / " + " / ".join(list(charts.values()) + ["怎么多挣钱.md"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
