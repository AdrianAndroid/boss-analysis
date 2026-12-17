#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从国内大厂岗位 JD 反推「该学什么」。

输入：data/external/cn_boards/latest/jobs.json（fetch_cn_boards.py 产出）
词表：config/skills_dict.json（9 大类）+ 本脚本的停用词与最低覆盖阈值

输出（reports/<日期>/）：
- chart_learn_heatmap.png   职业方向 × 技能大类 热力图
- chart_learn_skills.png    Top 技能（含覆盖方向数）
- chart_learn_cities.png    主要城市 Top 技能
- 该学什么.md              结论 + 学习优先级 + 移动端转 AI 缺口

用法：
    python3 scripts/build_learning_map.py [--report-dir reports/<日期>]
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
SKILL_DICT = os.path.join(ROOT, "config", "skills_learning.json")

STOPWORDS = {"ai", "go", "优化", "团队", "视频", "音频", "数据库", "服务端", "接口", "业务", "跨部门", "传感器",
             "性能优化", "稳定性", "监控"}
MOBILE_DIRECTIONS = {"android", "ios", "harmonyos", "flutter"}
HARD_CATS = {"AI 基础", "Agent 与编排", "AI 工程栈", "编程语言", "移动端 / 跨端",
             "后端 / 云", "数据", "音视频 / 通信", "质量与安全"}
SOFT_CATS = set()


def load():
    with open(BOARD_CFG, encoding="utf-8") as f:
        cfg = json.load(f)
    with open(SKILL_DICT, encoding="utf-8") as f:
        lexicon = json.load(f)["categories"]
    base = os.path.join(ROOT, cfg["outputs"]["latest_dir"])
    with open(os.path.join(base, "jobs.json"), encoding="utf-8") as f:
        jobs = json.load(f)
    with open(os.path.join(base, "meta.json"), encoding="utf-8") as f:
        meta = json.load(f)
    return cfg, lexicon, jobs, meta


def token_re(word):
    w = word.strip()
    if not w:
        return None
    if re.fullmatch(r"[a-z0-9+#./ -]+", w):
        return re.compile(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])")
    return re.compile(re.escape(w))


def build_patterns(lexicon):
    out = []
    for cat, words in lexicon.items():
        for w in words:
            if w.lower() in STOPWORDS:
                continue
            pat = token_re(w)
            if pat:
                out.append({"word": w, "category": cat, "re": pat})
    return out


def analyse(cfg, lexicon, jobs):
    dirs = [(k["key"], k["label"]) for k in cfg["keywords"]]
    dir_label = {k: v for k, v in dirs}
    patterns = build_patterns(lexicon)

    skill_by_dir = collections.defaultdict(lambda: collections.Counter())
    skill_jobs = collections.Counter()
    skill_companies = collections.defaultdict(set)
    skill_example = {}
    job_skills = {}

    for job in jobs:
        text = job.get("jd", "") or ""
        title = job.get("title", "")
        found = set()
        for p in patterns:
            if p["re"].search(text) or p["re"].search(title.lower() if p["word"].isascii() else title):
                found.add(p["word"])
        job_skills[id(job)] = found
        for w in found:
            skill_jobs[w] += 1
            skill_companies[w].add(job["company"])
            skill_by_dir[job["keyword"]][w] += 1
            skill_example.setdefault(w, job["title"])

    word_meta = {p["word"]: p["category"] for p in patterns}
    query_words = set()
    for k in cfg["keywords"]:
        query_words.add(k["kw"].lower())
        query_words.add(k["label"].lower())
    total = len(jobs)
    dirs_covered = {w: len({d for d in skill_by_dir if skill_by_dir[d][w]}) for w in skill_jobs}

    threshold = max(3, int(total * 0.008))
    def is_query(w):
        low = w.lower()
        return any(low in q or q in low for q in query_words if q)

    skills = [{"word": w, "category": word_meta[w], "jobs": n,
               "companies": len(skill_companies[w]), "directions": dirs_covered[w],
               "example": skill_example[w], "hard": word_meta[w] in HARD_CATS,
               "query": is_query(w)}
              for w, n in skill_jobs.items() if n >= threshold]
    skills.sort(key=lambda r: (-r["jobs"], -r["directions"]))

    cities = collections.Counter()
    for job in jobs:
        city = (job.get("location") or "").split("、")[0].strip() or "未标注"
        if city.endswith("市") and len(city) > 2:
            city = city[:-1]
        cities[city] += 1

    city_skills = collections.defaultdict(collections.Counter)
    for job in jobs:
        city = (job.get("location") or "").split("、")[0].strip() or "未标注"
        if city.endswith("市") and len(city) > 2:
            city = city[:-1]
        for w in job_skills[id(job)]:
            city_skills[city][w] += 1

    dir_top = {}
    for key, label in dirs:
        top = [w for w, _ in skill_by_dir[key].most_common(12)]
        dir_top[key] = top

    mobile = collections.Counter()
    ai = collections.Counter()
    for job in jobs:
        if job["keyword"] in MOBILE_DIRECTIONS:
            mobile.update(job_skills[id(job)])
        elif job["keyword"] in ("ai_llm", "agent", "rag", "multimodal"):
            ai.update(job_skills[id(job)])
    soft_words = {r["word"] for r in
                  [{"word": w, "hard": word_meta[w] in HARD_CATS} for w in ai] if not r["hard"]}
    gap = [(w, ai[w], mobile[w]) for w in ai
           if ai[w] >= 3 and mobile[w] * 3 < ai[w] and w not in soft_words]
    gap.sort(key=lambda r: -r[1])

    return {
        "dirs": dirs, "dir_label": dir_label, "skills": skills, "cities": cities,
        "city_skills": city_skills, "dir_top": dir_top, "skill_by_dir": skill_by_dir,
        "total": total, "mobile": mobile, "ai": ai, "gap": gap,
    }


def plot_heatmap(cfg, lexicon, res, out):
    cats = list(lexicon)
    counts = {k: sum(res["skill_by_dir"][k].values()) for k, _ in res["dirs"]}
    kept = [d for d in res["dirs"] if counts.get(d[0], 0) >= 5]
    dirs = kept or res["dirs"]
    fig, ax = plt.subplots(figsize=(10.4, max(6.0, 0.34 * len(dirs) + 2.4)))
    matrix = []
    for key, _ in dirs:
        row = []
        for cat in cats:
            n = sum(res["skill_by_dir"][key][w] for w in lexicon[cat])
            row.append(n)
        matrix.append(row)
    norm = [[v / max(1, max(r)) for v in r] for r in matrix]
    ax.imshow(norm, cmap="YlOrRd", aspect="auto")
    ax.set_xticks(range(len(cats)))
    ax.set_xticklabels([c.replace("/", "/\n") for c in cats], fontsize=8.5)
    ax.set_yticks(range(len(dirs)))
    ax.set_yticklabels([lbl for _, lbl in dirs], fontsize=9)
    for i, row in enumerate(matrix):
        for j, v in enumerate(row):
            if v:
                ax.text(j, i, str(v), ha="center", va="center", fontsize=7.4,
                        color="#111" if norm[i][j] < 0.6 else "#fff")
    ax.set_title("职业方向 × 技能大类（命中岗位数）", fontsize=13, fontweight="bold")
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_skills(res, out):
    rows = res["skills"][:22][::-1]
    fig, ax = plt.subplots(figsize=(9.6, 7.4))
    labels = [f"{r['word']}" for r in rows]
    vals = [r["jobs"] for r in rows]
    colors = ["#d62728" if r["directions"] >= 4 else "#e8833a" if r["directions"] >= 2 else "#8aa4c8" for r in rows]
    bars = ax.barh(labels, vals, color=colors, edgecolor="white")
    for b, r in zip(bars, rows):
        ax.text(b.get_width() + max(vals) * 0.012, b.get_y() + b.get_height() / 2,
                f"{r['jobs']} 岗 / {r['directions']} 方向", va="center", fontsize=8, color="#333")
    ax.set_xlabel("要求该技能的岗位数")
    ax.set_title("Top 技能（红＝跨 4+ 方向通用，橙＝2-3 方向，蓝＝单方向）", fontsize=12, fontweight="bold")
    ax.set_xlim(0, max(vals) * 1.25)
    ax.grid(axis="x", linestyle="--", alpha=0.28)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_cities(res, out, top_n=6):
    cities = [c for c, n in res["cities"].most_common(8) if c != "未标注"][:top_n]
    skills = [r["word"] for r in res["skills"][:12]]
    fig, ax = plt.subplots(figsize=(10.4, 5.4))
    width = 0.8 / len(cities)
    for idx, city in enumerate(cities):
        xs, ys = [], []
        for si, s in enumerate(skills):
            n = res["city_skills"][city][s]
            if n:
                xs.append(si + (idx - len(cities) / 2) * width + width / 2)
                ys.append(n)
        ax.bar(xs, ys, width=width, label=f"{city}（{res['cities'][city]} 岗）")
    ax.set_xticks(range(len(skills)))
    ax.set_xticklabels(skills, fontsize=8.6, rotation=20)
    ax.set_ylabel("岗位数")
    ax.set_title("主要城市的技能需求对比（Top 技能）", fontsize=12.5, fontweight="bold")
    ax.legend(fontsize=8.5, frameon=False)
    ax.grid(axis="y", linestyle="--", alpha=0.25)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)


def priority_of(r, total):
    if r["query"] or not r["hard"]:
        return "查词/通用"
    share = r["jobs"] / max(1, total)
    if r["directions"] >= 4 and share >= 0.08:
        return "P0 必学"
    if r["directions"] >= 2 and share >= 0.04:
        return "P1 推荐"
    return "P2 补充"


def render_md(cfg, res, meta, md_path, charts, jobs):
    total = res["total"]
    by_cat = collections.defaultdict(list)
    for r in res["skills"]:
        by_cat[r["category"]].append(r)

    kids = {"ai_llm", "agent", "rag", "multimodal", "embodied"}

    def group(cats):
        rows = [r for r in res["skills"] if r["category"] in cats]
        rows.sort(key=lambda r: (-r["jobs"], -r["directions"]))
        return rows

    ai_rows = group({"AI 基础", "Agent 与编排", "AI 工程栈"})
    eng_rows = group({"后端 / 云", "数据", "质量与安全", "音视频 / 通信"})
    mob_rows = group({"移动端 / 跨端"})
    lang_rows = group({"编程语言"})
    ai_total = sum(1 for j in jobs if j["keyword"] in kids)

    def table(rows, base, limit=12, note=""):
        out = ["| 技能 | 命中岗位 | 占该组比例 | 覆盖方向 | 查询词命中 | 代表岗位 |",
               "|---|---|---|---|---|---|"]
        for r in rows[:limit]:
            out.append(f"| **{r['word']}** | {r['jobs']} | {r['jobs'] / max(1, base) * 100:.0f}% | "
                       f"{r['directions']} | {'是' if r['query'] else '否'} | {r['example']} |")
        if note:
            out.append("")
            out.append(note)
        return out

    lines = [
        "## 一、结论：分层该学什么",
        "",
        f"样本 {total} 个岗位（{len(cfg['keywords'])} 个方向 × 4 家公司），其中 AI 类方向 {ai_total} 个、移动端 {sum(1 for j in jobs if j['keyword'] in MOBILE_DIRECTIONS)} 个。"
        "「占该组比例」分母为全部去重岗位，跨方向重复出现是正常的。"
        "下表按技能在 JD 中的出现频次排序，「查询词命中」标是最初用于召回的关键词本身，会天然偏高，读的时候看覆盖率而不是绝对数。",
        "",
        "### A. AI 转型核心栈（优先级最高）",
        "",
    ]
    lines += table(ai_rows, total, 14)
    lines += [
        "",
        "### B. 通用工程底座（跨方向通用，越早补越省事）",
        "",
    ]
    lines += table(eng_rows, total, 10)
    lines += [
        "",
        "### C. 移动端 / 跨端（你的存量优势，用来做差异化而非重新学）",
        "",
    ]
    lines += table(mob_rows, total, 8)
    lines += [
        "",
        "### D. 编程语言",
        "",
    ]
    lines += table(lang_rows, total, 6)
    lines += [
        "",
        "## 二、技能需求全景",
        "",
        f"![Top 技能]({charts['skills']})",
        "",
        "## 三、各职业方向的技能画像",
        "",
        f"![方向 × 技能大类]({charts['heatmap']})",
        "",
        "| 职业方向 | 该方向最常要求的技能（按命中岗位数） |",
        "|---|---|",
    ]
    for key, label in res["dirs"]:
        top = res["dir_top"][key]
        lines.append(f"| {label} | {'、'.join(top[:8]) if top else '—'} |")

    lines += [
        "",
        "## 四、城市差异",
        "",
        f"![城市对比]({charts['cities']})",
        "",
        "| 城市 | 岗位数 | 该城市 Top 5 技能 |",
        "|---|---|---|",
    ]
    for city, n in res["cities"].most_common(8):
        top = [w for w, _ in res["city_skills"][city].most_common(5)]
        lines.append(f"| {city} | {n} | {'、'.join(top)} |")

    lines += [
        "",
        "## 五、按技能大类汇总",
        "",
    ]
    for cat, rows in by_cat.items():
        words = "、".join(f"{r['word']}({r['jobs']})" for r in rows[:10])
        lines.append(f"- **{cat}**：{words}")

    lines += [
        "",
        "## 六、移动端 → AI 的技能缺口",
        "",
        "以 Android / iOS / 鸿蒙 / Flutter 四个方向为基线，对比 AI / Agent / RAG / 多模态：",
        "",
        "| 技能 | AI 方向命中 | 移动端命中 | 缺口倍数 |",
        "|---|---|---|---|",
    ]
    for w, a, m in res["gap"][:12]:
        lines.append(f"| {w} | {a} | {m} | {a / max(1, m):.0f}× |")

    mobile_title = re.compile(r"android|安卓|ios|客户端|移动端|鸿蒙|harmony|flutter|跨端|前端|h5", re.I)
    ai_jd = re.compile(r"大模型|llm|agent|智能体|rag|多模态|ai", re.I)
    transitions = []
    for job in jobs:
        if job["keyword"] in kids:
            continue
        if mobile_title.search(job.get("title", "")) and ai_jd.search((job.get("jd") or "")):
            transitions.append(job)
    transitions.sort(key=lambda j: -j.get("jd_len", 0))
    lines += [
        "",
        "## 七、转型机会：移动端/前端岗位里已经在要求 AI 能力",
        "",
        f"共 {len(transitions)} 个岗位标题是移动端/前端方向、但 JD 已要求 AI 能力——这类岗位是你带着存量经验最直接的机会。",
        "",
        "| 公司 | 岗位 | 地点 | JD 长度 | 链接 |",
        "|---|---|---|---|---|",
    ]
    for job in transitions[:18]:
        lines.append(f"| {job['company']} | {job['title']} | {(job.get('location') or '').split('、')[0]} | {job.get('jd_len', 0)} | [JD]({job['url']}) |")
    if not transitions:
        lines.append("| — | 本期样本内暂无 | — | — | — |")

    lines += [
        "",
        "## 八、口径提醒",
        "",
        f"- 每个方向每家公司只取第 1 页（约 10 条），样本约 {total} 条，用于看结构而非市场规模。",
        "- 技能命中为 JD 正文 + 标题的正则匹配，中文按子串、英文按词边界；短词与宽词（ai、go、优化等）已停用。",
        "- 四家官网接口不返回薪资，因此无法做「高薪技能」交叉；薪资口径仍看 BOSS 快照。",
        "- 城市来自岗位地点字段，只反映这些岗位的分布，不代表各城市整体市场。",
        "",
        "## 九、复抓",
        "",
        "```bash",
        f"python3 scripts/fetch_cn_boards.py --force   # {len(cfg['keywords'])} 个方向 × 4 家公司",
        "python3 scripts/build_learning_map.py        # 生成本页与三张图",
        "```",
        "",
        f"_生成于 {dt.datetime.now().astimezone().strftime('%Y-%m-%d %H:%M')}_",
    ]
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report-dir", default=None)
    args = ap.parse_args()

    cfg, lexicon, jobs, meta = load()
    res = analyse(cfg, lexicon, jobs)

    if args.report_dir:
        report_dir = args.report_dir
    else:
        candidates = sorted(os.path.basename(os.path.dirname(p))
                            for p in glob.glob(os.path.join(ROOT, "reports", "*", "analysis.json")))
        report_dir = os.path.join("reports", candidates[-1])
    out_dir = os.path.join(ROOT, report_dir)
    os.makedirs(out_dir, exist_ok=True)

    charts = {"heatmap": "chart_learn_heatmap.png", "skills": "chart_learn_skills.png",
              "cities": "chart_learn_cities.png"}
    plot_heatmap(cfg, lexicon, res, os.path.join(out_dir, charts["heatmap"]))
    plot_skills(res, os.path.join(out_dir, charts["skills"]))
    plot_cities(res, os.path.join(out_dir, charts["cities"]))
    render_md(cfg, res, meta, os.path.join(out_dir, "该学什么.md"), charts, jobs)

    print(f"岗位 {total if (total := res['total']) else 0} | 技能 {len(res['skills'])} | 方向 {len(res['dirs'])}")
    print("输出：" + os.path.relpath(out_dir, ROOT) + " / " + " / ".join(list(charts.values()) + ["该学什么.md"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
