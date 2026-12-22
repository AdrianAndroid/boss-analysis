#!/usr/bin/env python3
"""Build the public Kuaishou hiring report from local recruitment snapshots."""

import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
from itertools import combinations
import json
from pathlib import Path
import re
import unicodedata

from build_md_html import render
from kuaishou_report_charts import PLACEMENT, recent_charts

ROOT = Path(__file__).resolve().parent.parent
COHORTS = ("国内社招", "27 届应届", "27 届留用实习")
EXTRA_SKILLS = {
    "AI 基础": ["推荐系统", "计算机视觉", "自然语言处理", "扩散模型", "模型训练", "模型部署", "模型推理"],
    "AI 工程栈": ["CUDA", "Triton", "ONNX", "TensorRT", "NCCL", "CUDA Graph", "DeepSpeed"],
    "编程语言": ["C", "Objective-C", "Shell", "Scala"],
    "移动端 / 跨端": ["iOS", "SwiftUI", "前端工程化", "React", "Vue", "Node.js", "Web 性能"],
    "音视频 / 通信": ["FFmpeg", "H.266", "AV1", "视频处理", "视频编码"],
    "后端 / 云": ["Linux", "TCP/IP", "OpenTelemetry", "Elasticsearch", "Prometheus", "服务治理"],
    "数据": ["数据分析", "统计分析", "因果推断", "A/B 测试", "指标体系", "数据可视化", "Excel"],
    "产品 / 运营": ["用户研究", "用户增长", "用户分层", "内容运营", "创作者运营", "推荐策略", "商业化策略", "广告投放", "需求分析", "竞品分析"],
    "设计 / 内容": ["Figma", "Photoshop", "剪辑", "交互设计", "视觉设计", "视频制作"],
    "经营 / 职能": ["财务分析", "财务建模", "预算管理", "风险管理", "会计准则", "项目管理", "合同审核"],
}
OMIT_TERMS = {"本体", "编排", "framework", "compose", "监控", "日志", "go", "c"}
ALIASES = {
    "C++": ["c/c++", "c/c＋＋"], "Go": ["golang", "go 语言", "go语言"],
    "C": ["c 语言", "c语言", "c/c++", "c / c++"],
    "A/B 测试": ["ab测试", "ab 测试", "a/b测试", "a/b 实验", "ab 实验", "ab实验", "a/b实验"],
    "自然语言处理": ["nlp"], "计算机视觉": ["computer vision"], "iOS": ["ios"],
    "模型量化": ["量化推理", "大模型量化"], "Agent": ["智能体", "ai agent"],
    "微调": ["fine-tuning", "fine tuning"], "kubernetes": ["k8s"],
    "TensorRT": ["tensorrt", "tensorrt-llm"], "多模态": ["multimodal"],
    "Python": ["python"], "Java": ["java"], "PyTorch": ["pytorch"], "SQL": ["sql"],
    "大模型": ["llm", "large language model"],
    "RAG": ["rag", "检索增强"], "鸿蒙": ["harmonyos"], "数据可视化": ["tableau", "power bi"],
}
TITLE_DIRECTIONS = {
    "大模型与生成式 AI": r"大模型|生成式|多模态|aigc|\bllm\b",
    "推荐、搜索与广告算法": r"(推荐|搜索|广告).{0,12}算法|算法.{0,12}(推荐|搜索|广告)",
    "移动端与跨端": r"客户端|移动端|android|安卓|\bios\b|鸿蒙|flutter|跨端",
    "视频与音频": r"音视频|多媒体|视频编解码|播放器|直播技术",
    "服务端与系统平台": r"服务端|后端|系统研发|基础架构|分布式|基础设施",
    "Agent 与 FDE": r"\bagent\b|智能体|\bfde\b|前置部署",
}
BUSINESS_TAGS = {
    "主站": r"【主站】", "可灵": r"可灵", "商业化": r"【商业化】|快手联盟",
    "电商": r"【电商】|快手电商", "快影": r"快影", "本地生活": r"【本地生活】",
    "快Star": r"快star",
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def normalized(value):
    return unicodedata.normalize("NFKC", value).casefold()


def keyword_pattern(value):
    value = normalized(value)
    escaped = re.escape(value)
    if re.fullmatch(r"[a-z0-9][a-z0-9+#./ -]*", value):
        return rf"(?<![a-z0-9_]){escaped}(?![a-z0-9_])"
    return escaped


def load_skills():
    catalog = read_json(ROOT / "config/skills_learning.json")["categories"]
    canonical = {normalized(alias): name for name, words in ALIASES.items()
                 for alias in [name, *words]}
    patterns = {}
    for family, base in catalog.items():
        for word in [*base, *EXTRA_SKILLS.get(family, [])]:
            key = normalized(word)
            if key in OMIT_TERMS and word not in {"C"}:
                continue
            label = canonical.get(key, word)
            if label in patterns:
                continue
            forms = ALIASES.get(label, [])
            if label != "C":
                forms = [label, *forms]
            expression = re.compile("|".join(dict.fromkeys(map(keyword_pattern, forms))))
            patterns[label] = (family, expression)
    for family, words in EXTRA_SKILLS.items():
        if family in catalog:
            continue
        for label in words:
            patterns[label] = (family, re.compile("|".join(
                map(keyword_pattern, [label, *ALIASES.get(label, [])]))))
    return patterns


def parse_job(record, is_social):
    meta = record["metadata"]
    if is_social:
        values = {label.rstrip("：:"): meta[i + 1] for i, label in enumerate(meta[:-1])
                  if label.endswith(("：", ":")) and not meta[i + 1].endswith(("：", ":"))}
        category = values.get("职位类别", "")
        location = values.get("工作地点", "")
        experience = values.get("工作年限", "")
        date = values.get("更新时间", "")
        cohort = COHORTS[0]
    else:
        _, category, location, date = meta[-4:]
        experience = ""
        cohort = {"应届招聘": COHORTS[1], "留用实习招聘": COHORTS[2]}[record["scope"]]
    root, _, speciality = category.partition(" - ")
    return {
        "cohort": cohort,
        "category": root if root.endswith("类") else "官网未显示类别名",
        "speciality": speciality,
        "locations": set(filter(None, map(str.strip, re.split(r"[,、，]", location)))),
        "experience": experience,
        "date": date.replace(".", "-"),
        "title": record["title"],
        "description": normalized(record["description"]),
        "requirements": normalized(record["requirements"]),
        "priority": "急招" in meta,
    }


def metric(count, total):
    return f"{count}（{count / total:.1%}）" if total else "—"


def table(header, rows):
    return "\n".join(["| " + " | ".join(header) + " |",
                      "| " + " | ".join(["---"] * len(header)) + " |",
                      *("| " + " | ".join(map(str, values)) + " |" for values in rows)])


def ranked(counts, limit=None):
    return sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:limit]


def analyze(jobs, patterns):
    for job in jobs:
        requirements = job["requirements"]
        # Keep bonus mentions distinct when the site explicitly marks the section.
        base, _, _ = requirements.partition("加分项")
        mentions = job["description"] + "\n" + requirements
        job["hits"] = {label for label, (_, rex) in patterns.items() if rex.search(mentions)}
        job["required"] = {label for label, (_, rex) in patterns.items() if rex.search(base)}
        job["families"] = {patterns[label][0] for label in job["hits"]}


def distribution(groups, key):
    return {g: Counter(x for job in members for x in job[key])
            for g, members in groups.items()}


def aggregate(members):
    return {
        "n": len(members),
        "hits": dict(Counter(x for j in members for x in j["hits"])),
        "required": dict(Counter(x for j in members for x in j["required"])),
        "families": dict(Counter(x for j in members for x in j["families"])),
    }


def comparisons(groups, counters, order):
    totals = {key: len(value) for key, value in groups.items()}
    return [(item, *(metric(counters[key][item], totals[key]) for key in groups)) for item in order]


def notes(groups, category_counts, city_counts, skill_counts):
    engineering = [category_counts[k]["工程类"] + category_counts[k]["算法类"] for k in COHORTS]
    tech = "、".join(f"{cohort} {metric(count, len(groups[cohort]))}"
                   for cohort, count in zip(COHORTS, engineering))
    beijing = "、".join(metric(city_counts[k]["北京"], len(groups[k])) for k in COHORTS)
    def top_nonzero(group):
        return "、".join(f"{key}（{n}）" for key, n in ranked(skill_counts[group], 5))
    return [
        f"**校招的工程与算法集中度更高。** 两类合计在{tech}。国内社招另有 {category_counts[COHORTS[0]]['产品类']} 条产品和 {category_counts[COHORTS[0]]['运营类']} 条运营 JD。",
        f"**北京是三个入口覆盖最多的城市。** 国内社招、应届、留用实习中，北京分别覆盖 {beijing}。同一 JD 可以注明多个城市。",
        f"**技能优先级随入口变化。** 国内社招最常提及 {top_nonzero(COHORTS[0])}，应届为 {top_nonzero(COHORTS[1])}，留用实习为 {top_nonzero(COHORTS[2])}。括号为命中的 JD 数。",
    ]


def markdown_report(groups, patterns, raw_counts, excluded, snapshot):
    total = sum(map(len, groups.values()))
    all_jobs = [j for members in groups.values() for j in members]
    cohorts = {"全样本": all_jobs, **groups}
    category_counts = {k: Counter(j["category"] for j in v) for k, v in cohorts.items()}
    city_counts = distribution(cohorts, "locations")
    skills = distribution(cohorts, "hits")
    required = distribution(cohorts, "required")
    families = distribution(cohorts, "families")
    speciality = {k: Counter(j["speciality"] for j in v if j["speciality"]) for k, v in cohorts.items()}
    symbol = list(cohorts)
    as_of = date.fromisoformat(snapshot)
    cutoff = (as_of - timedelta(days=29)).isoformat()
    freshness = [
        (cohort, "更新时间" if cohort == COHORTS[0] else "发布日期",
         metric(sum(cutoff <= j["date"] <= snapshot for j in members), len(members)),
         metric(sum(j["priority"] for j in members), len(members)) if cohort != COHORTS[0] else "—")
        for cohort, members in groups.items()
    ]
    sections = [
        "# 快手招聘专题",
        f"快手官方招聘网站 · {snapshot} 快照",
        f"采集 **{sum(raw_counts.values()):,} 条 JD**，其中官网明确标注「测试职位勿投」的 {len(excluded)} 条单列。以下岗位与技能统计基于 **{total:,} 条**。",
        table(["招聘入口", "采集条数", "纳入分析"], [(k, raw_counts[k], len(groups[k])) for k in COHORTS]),
        "## 主要发现",
        *["- " + line for line in notes(groups, category_counts, city_counts, skills)],
        "## 岗位维度",
        "### 职位类别",
        table(["官网类别", *symbol], comparisons(cohorts, category_counts,
              [k for k, n in ranked(category_counts["全样本"])])),
        "### 校招细分方向",
        "校招官网在部分职位中标出二级方向。表内比例以相应招聘入口的全部 JD 为分母。",
        table(["二级方向", *COHORTS[1:]], comparisons({k: groups[k] for k in COHORTS[1:]}, speciality,
              [k for k, n in ranked(speciality["全样本"], 12)])),
        "### 城市覆盖",
        "社招采集官网「国内」列表，校招在应届与留用实习入口均未勾选单个城市。"
        "按 JD 统计注明某城市的覆盖率，多城市 JD 会计入多个城市。",
        f"共出现 **{len(city_counts['全样本'])} 个城市**。"
        f"社招 {len(city_counts[COHORTS[0]])} 个，两个校招入口合计 "
        f"{len(set(city_counts[COHORTS[1]]) | set(city_counts[COHORTS[2]]))} 个。",
        table(["城市", *symbol], comparisons(cohorts, city_counts,
              [k for k, n in ranked(city_counts["全样本"])]) + [
                  ("官网未显示地点", *(metric(sum(not j["locations"] for j in rows), len(rows))
                                    for rows in cohorts.values()))
              ]),
        "### 社招经验",
        "使用官网工作年限标签。官网只显示数字的年限归为「数字原值」，保留「不限」和「应届毕业生」。",
        table(["工作年限", "岗位数（占社招）"],
              [(key, metric(n, len(groups[COHORTS[0]]))) for key, n in Counter(
                  "数字原值" if j["experience"].isdigit() else (j["experience"] or "未标注")
                  for j in groups[COHORTS[0]]).most_common()]),
        "### 日期与急招标签",
        f"近 30 日为 {cutoff} 至 {snapshot}。社招列是更新量，校招列是职位发布日期的分布。仅校招页面可稳定读取「急招」标签。",
        table(["招聘入口", "官网日期字段", "近 30 日", "急招"], freshness),
        "### 职位标题中的方向和业务",
        "按标题显式关键词识别，允许同一职位命中多个标签。未标业务的职位保留在分母中。",
        table(["方向", *symbol], comparisons(cohorts, {
            k: Counter(label for j in members for label, pattern in TITLE_DIRECTIONS.items()
                       if re.search(pattern, j["title"], re.I)) for k, members in cohorts.items()
        }, TITLE_DIRECTIONS)),
        table(["明确业务标签", *symbol], comparisons(cohorts, {
            k: Counter(label for j in members for label, pattern in BUSINESS_TAGS.items()
                       if re.search(pattern, j["title"], re.I)) for k, members in cohorts.items()
        }, BUSINESS_TAGS)),
        "## 技能维度",
        "### 技能族覆盖",
        "正文中命中同一族的任一词即计一条。跨族允许重复计数。",
        table(["技能族", *symbol], comparisons(cohorts, families,
              [k for k, n in ranked(families["全样本"])])),
        "### 高频技能与任职要求",
        "覆盖数按 JD 去重。任职要求列移除了显式「加分项」之后的文本，仍可能包括行内的优先条件。",
        table(["技能", "正文覆盖", "任职要求覆盖", *COHORTS],
              [(k, metric(v, total), metric(required["全样本"][k], total),
                *(metric(skills[c][k], len(groups[c])) for c in COHORTS))
               for k, v in ranked(skills["全样本"], 24)]),
        "### 各岗位类别的技能侧重",
        "每一行使用该官网类别为分母。下表可用来区分工程、算法和职能岗位的技能侧重。",
        table(["岗位类别", "JD 数", "最常提及的技能"],
              [(category, len(members), "、".join(f"{label} {metric(count, len(members))}"
                  for label, count in ranked(Counter(x for j in members for x in j["hits"]), 5)))
               for category, _ in ranked(category_counts["全样本"], 9)
               if (members := [j for j in all_jobs if j["category"] == category])]),
        "### 技能组合",
        "从全样本覆盖最高的 18 个技能中计算同一 JD 的共同提及。组合反映岗位中一起出现的词，供阅读岗位时参考。",
    ]
    top = set(dict(ranked(skills["全样本"], 18)))
    together = Counter(pair for j in all_jobs for pair in combinations(sorted(j["hits"] & top), 2))
    sections.extend([
        table(["技能组合", "共同覆盖"], [(" + ".join(pair), metric(n, total)) for pair, n in ranked(together, 10)]),
        "### 按招聘入口与类别查技能",
        '<div id="ks-explorer"></div>',
        "## 口径与局限",
        "- 三个入口分别按官网详情链接去重。社招访问 716 个条目，去重后 714 条。校招 251 条应届、230 条留用实习，其中 1 条测试职位从分析分母剔除。",
        "- 职位类别优先使用官网标签。若页面只显示内部类别编码，则归到「官网未显示类别名」。职位和技能统计均以 JD 为单位。官网未提供可一致比较的薪资字段。",
        "- 技能匹配覆盖职位描述与任职要求。合并明确同义词，英文短词使用词边界，中文词按字面匹配。命中说明 JD 提到该项。缺少同义词、文字歧义以及招聘文案差异都会影响比例。",
        "- 报告描述所采集快照；岗位数会随上架、下架和更新变化。不同招聘入口的日期字段口径分别为社招更新时间和校招发布日期。",
        "- 数据入口为 [快手国内社招](https://zhaopin.kuaishou.cn/#/official/social/?workLocationCode=domestic&pageNum=1) 和 [快手校招官网](https://campus.kuaishou.cn/recruit/campus/e/#/campus/index/)。",
    ])
    payload = {}
    for key, members in cohorts.items():
        by_category = defaultdict(list)
        for job in members:
            by_category[job["category"]].append(job)
        payload[key] = {"全部类别": aggregate(members),
                        **{k: aggregate(v) for k, v in sorted(by_category.items(), key=lambda x: -len(x[1]))}}
    return "\n\n".join(sections) + "\n", payload


EXPLORER = """
<style>
#ks-explorer{background:#f4f8fc;border:1px solid #dce6f0;border-radius:12px;padding:16px;margin:14px 0}
.ks-controls{display:flex;flex-wrap:wrap;gap:12px;margin:0 0 10px}
.ks-controls label{display:grid;gap:4px;font-size:13px;font-weight:600}
.ks-controls select{background:#fff;color:#182c42;border:1px solid #a1b8cc;border-radius:6px;padding:6px 8px;font:inherit}
.ks-chart{display:grid;gap:5px}
.ks-line{display:grid;grid-template-columns:minmax(95px,1fr) minmax(60px,2.3fr) 90px;align-items:center;gap:10px;font-size:13px}
.ks-rail{background:#dfeaf3;border-radius:4px;min-width:0;height:9px}
.ks-bar{height:100%;border-radius:4px;background:#206eb3}
.ks-value{text-align:right;font-variant-numeric:tabular-nums}
@media(max-width:600px){.ks-line{grid-template-columns:minmax(75px,1fr) minmax(30px,1fr) 77px;gap:6px}}
</style>
<script id="ks-data" type="application/json">__DATA__</script>
<script>
(() => {
  const data = JSON.parse(document.querySelector('#ks-data').textContent);
  const root = document.querySelector('#ks-explorer');
  const control = document.createElement('div'); control.className = 'ks-controls';
  function makeSelect(labelText) {
    const label = document.createElement('label'); label.textContent = labelText;
    const select = document.createElement('select'); label.append(select); control.append(label);
    return select;
  }
  function setOptions(select, choices) {
    select.replaceChildren(...choices.map(([key,label]) => {
      const option = document.createElement('option'); option.value = key; option.textContent = label; return option;
    }));
  }
  const cohort = makeSelect('招聘入口'), category = makeSelect('职位类别'), metric = makeSelect('统计口径');
  setOptions(cohort, Object.keys(data).map(x => [x,x]));
  setOptions(metric, [['hits','正文技能词'], ['required','任职要求技能词'], ['families','技能族']]);
  const caption = document.createElement('p'); caption.setAttribute('aria-live','polite');
  const chart = document.createElement('div'); chart.className = 'ks-chart';
  root.append(control, caption, chart);
  function update() {
    const item = data[cohort.value][category.value];
    const entries = Object.entries(item[metric.value]).sort((a,b) => b[1]-a[1] || a[0].localeCompare(b[0])).slice(0,15);
    caption.textContent = item.n + ' 条 JD · ' + (entries.length ? '按覆盖数显示前 ' + entries.length + ' 项' : '该口径下没有命中');
    const max = entries[0]?.[1] || 1;
    chart.replaceChildren(...entries.map(([name,n]) => {
      const line = document.createElement('div'); line.className = 'ks-line';
      const label = document.createElement('span'); label.textContent = name;
      const rail = document.createElement('div'); rail.className = 'ks-rail'; rail.setAttribute('aria-hidden','true');
      const bar = document.createElement('div'); bar.className = 'ks-bar'; bar.style.width = (100*n/max)+'%'; rail.append(bar);
      const value = document.createElement('span'); value.className = 'ks-value';
      value.textContent = n + ' · ' + (100*n/item.n).toFixed(1) + '%';
      line.append(label,rail,value); return line;
    }));
  }
  function updateCategories() {
    setOptions(category,Object.keys(data[cohort.value]).map(x => [x,x])); update();
  }
  cohort.addEventListener('change',updateCategories);
  category.addEventListener('change',update); metric.addEventListener('change',update);
  updateCategories();
})();
</script>
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default="2026-12-22")
    args = parser.parse_args()
    sources = [(ROOT / "data/kuaishou-social/checkpoint.json", True),
               (ROOT / "data/kuaishou-campus/checkpoint.json", False)]
    raw_counts = Counter()
    jobs = {cohort: [] for cohort in COHORTS}
    excluded = []
    for source, social in sources:
        snapshot = read_json(source)
        records = snapshot["records"]
        if snapshot["coverage"]["status"] != "complete" or len(records) != snapshot["coverage"]["unique_jds"]:
            raise ValueError(f"快照覆盖未验证：{source}")
        if len({job["url"] for job in records}) != len(records):
            raise ValueError(f"快照包含重复详情链接：{source}")
        for record in records:
            job = parse_job(record, social)
            raw_counts[job["cohort"]] += 1
            if "测试职位勿投" in job["title"]:
                excluded.append(job)
            else:
                jobs[job["cohort"]].append(job)
    patterns = load_skills()
    analyze([j for members in jobs.values() for j in members], patterns)
    report, payload = markdown_report(jobs, patterns, raw_counts, excluded, args.date)
    finding, reading, scope, charts = recent_charts(jobs, args.date)
    trend = "\n\n".join(["## 最近岗位需求怎么看", finding, reading, scope, PLACEMENT])
    report = report.replace("## 主要发现", trend + "\n\n## 主要发现", 1)
    path = ROOT / "reports" / args.date / "快手招聘专题.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report, encoding="utf-8")
    html_path = render(path)
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True).replace("<", "\\u003c")
    html = html_path.read_text(encoding="utf-8")
    footer = "本页由 scripts/build_md_html.py 从同名 Markdown 渲染；修改原始 .md 后重跑脚本即可刷新。"
    html = html.replace(footer, "快手官方招聘快照 · 职位类别与技能分析").replace(PLACEMENT, charts, 1)
    html_path.write_text(html.replace("</body>", EXPLORER.replace("__DATA__", encoded) + "</body>"),
                         encoding="utf-8")
    print(f"生成 {html_path.relative_to(ROOT)} · 采集 {sum(raw_counts.values())}，纳入 {sum(map(len, jobs.values()))}")


if __name__ == "__main__":
    main()
