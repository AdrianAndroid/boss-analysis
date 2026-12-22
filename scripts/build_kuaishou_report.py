#!/usr/bin/env python3
"""Build the public Kuaishou hiring report from local recruitment snapshots."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import unicodedata

from kuaishou_report_charts import recent_charts
from kuaishou_dashboard import build_dashboard

ROOT = Path(__file__).resolve().parent.parent
COHORTS = ("国内社招", "27 届应届", "27 届留用实习")
EXTRA_SKILLS = {
    "AI 基础": ["推荐系统", "计算机视觉", "自然语言处理", "扩散模型", "模型训练", "模型部署", "模型推理", "机器学习", "深度学习", "数据结构", "算法优化"],
    "AI 工程栈": ["CUDA", "Triton", "ONNX", "TensorRT", "NCCL", "CUDA Graph", "DeepSpeed", "分布式训练", "Megatron", "GPU 算子"],
    "编程语言": ["C", "Objective-C", "Shell", "Scala"],
    "移动端 / 跨端": ["iOS", "SwiftUI", "前端工程化", "React", "Vue", "Node.js", "Web 性能"],
    "音视频 / 通信": ["FFmpeg", "H.266", "AV1", "视频处理", "视频编码"],
    "后端 / 云": ["Linux", "TCP/IP", "OpenTelemetry", "Elasticsearch", "Prometheus", "服务治理", "系统设计", "网络编程", "故障排查"],
    "数据": ["数据分析", "统计分析", "因果推断", "A/B 测试", "指标体系", "数据可视化", "Excel", "数据建模", "归因分析", "实验设计", "数据挖掘"],
    "产品 / 运营": ["用户研究", "用户增长", "用户分层", "内容运营", "创作者运营", "推荐策略", "商业化策略", "广告投放", "需求分析", "竞品分析", "用户运营", "活动运营", "商家运营", "直播运营", "项目推进", "产品设计", "商业分析", "策略运营", "用户调研", "市场调研", "广告策略", "投放优化", "品牌营销"],
    "设计 / 内容": ["Figma", "Photoshop", "剪辑", "交互设计", "视觉设计", "视频制作", "用户体验", "动效设计", "平面设计", "内容策划", "脚本创作", "UI 设计", "UX 设计", "界面设计"],
    "经营 / 职能": ["财务分析", "财务建模", "预算管理", "风险管理", "会计准则", "项目管理", "合同审核", "审计", "内部控制", "合规管理", "劳动法", "信息披露", "政策研究", "法律检索", "供应商管理"],
    "销售 / 服务": ["客户开发", "客户维护", "客户服务", "销售管理", "商务谈判", "内容审核", "风险识别", "投诉处理", "质量管理"],
    "游戏": ["Unity", "Unreal Engine", "游戏策划", "游戏设计", "数值设计", "关卡设计", "游戏运营", "游戏投放"],
    "通用能力": ["英文写作", "英语沟通", "跨团队沟通", "跨部门协作", "团队协作", "逻辑思维", "结构化表达", "公文写作"],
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
    "数据结构": ["data structures"], "深度学习": ["deep learning"], "机器学习": ["machine learning"],
    "分布式训练": ["distributed training"], "GPU 算子": ["gpu算子"], "UI 设计": ["ui设计"], "UX 设计": ["ux设计"],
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
        "url": record["url"],
        "description": normalized(record["description"]),
        "requirements": normalized(record["requirements"]),
        "priority": "急招" in meta,
    }


def analyze(jobs, patterns):
    for job in jobs:
        requirements = job["requirements"]
        # Keep bonus mentions distinct when the site explicitly marks the section.
        base, _, _ = requirements.partition("加分项")
        mentions = job["description"] + "\n" + requirements
        job["hits"] = {label for label, (_, rex) in patterns.items() if rex.search(mentions)}
        job["required"] = {label for label, (_, rex) in patterns.items() if rex.search(base)}
        job["families"] = {patterns[label][0] for label in job["hits"]}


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
    recent = recent_charts(jobs, args.date)
    html_path = ROOT / "reports" / args.date / "快手招聘专题.html"
    html_path.parent.mkdir(parents=True, exist_ok=True)
    dashboard = build_dashboard(jobs, raw_counts, len(excluded), args.date, TITLE_DIRECTIONS,
                                BUSINESS_TAGS, recent)
    html_path.write_text(dashboard, encoding="utf-8")
    print(f"生成 {html_path.relative_to(ROOT)} · 采集 {sum(raw_counts.values())}，纳入 {sum(map(len, jobs.values()))}")


if __name__ == "__main__":
    main()
