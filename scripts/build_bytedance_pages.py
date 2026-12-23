#!/usr/bin/env python3
"""Build the two ByteDance Pages from the verified local snapshot."""

from collections import Counter, defaultdict
from datetime import date, timedelta
import html
import json
from pathlib import Path
import re
from statistics import median

from build_kuaishou_report import load_skills, normalized

ROOT = Path(__file__).resolve().parent.parent
LOCAL = ROOT / "tmp/bytedance-social/jobs.json"
REPORTS = ROOT / "reports/2026-12-22"
TEMPLATES = ROOT / "scripts/bytedance_pages"
SNAPSHOT = date(2026, 12, 22)
SHARD_SIZE = 100
SITE = "https://jobs.bytedance.com/experienced/position"
JOB_ID = re.compile(r"\d{15,24}\Z")
# Explicit technical specializations refine official categories. A JD belongs to one direction.
TECH_DIRECTIONS = (
    ("移动端 Android / iOS", r"android|安卓|\bios\b|移动端|鸿蒙|harmonyos|flutter"),
    ("模型推理与加速", r"(模型|大模型|llm|ai|深度学习|机器学习).{0,12}(推理|训推|算子)|推理(引擎|加速|框架|平台|优化)|cuda|gpu算子"),
    ("大模型训练与研究", r"(大模型|多模态|llm|aigc).{0,15}(预训练|训练|后训练|研究|算法)|强化学习|模型(后训练|预训练)"),
    ("AI 应用与 Agent", r"\bagent\b|智能体|ai应用|ai 应用|ai全栈|ai 全栈|大模型应用|\brag\b"),
    ("推荐 / 搜索 / 广告算法", r"(推荐|搜索|广告).{0,14}(算法|排序|召回)|算法.{0,14}(推荐|搜索|广告)"),
    ("音视频与多媒体", r"音视频|多媒体|视频编解码|视频架构|播放器|音频算法|实时通信"),
    ("数据研发与平台", r"数据研发|数据开发|数据仓库|湖仓|大数据|数据工程|数据平台"),
    ("数据分析与数据科学", r"数据分析|数据科学|数据挖掘|经营分析|商业分析|产品分析"),
    ("云原生 / 基础架构", r"云原生|容器|基础架构|基础设施|\bsre\b|\bdevops\b|分布式存储"),
    ("后端研发", r"后端|服务端|server.?side|back.?end"),
    ("前端 / 全栈研发", r"前端|全栈|\bfrontend\b|full.?stack"),
    ("质量与测试", r"测试开发|测试工程|质量工程|qa工程"),
    ("安全与隐私研发", r"安全工程|安全研发|安全研究|安全算法|隐私计算"),
)
OPERATING_DIRECTIONS = {
    "运营": (
        ("商业化与广告运营", r"广告|商业化|投放"),
        ("电商与行业运营", r"电商|商家|供给|行业运营|本地生活"),
        ("内容与创作者运营", r"内容运营|创作者|达人|社区|直播"),
        ("用户增长与活动运营", r"用户增长|用户运营|活动运营|增长运营"),
    ),
    "产品": (
        ("AI 产品", r"ai.{0,8}产品|人工智能.{0,8}产品|大模型.{0,8}产品|智能体.{0,8}产品"),
        ("电商与商业化产品", r"电商|商业化|广告产品|支付产品"),
        ("产品经理与产品策略", r"产品经理|产品策略|策略产品|推荐策略"),
    ),
}
TECH_SPECIALITIES = {
    "后端": "后端研发",
    "前端": "前端 / 全栈研发",
    "客户端": "客户端研发",
    "多媒体": "音视频与多媒体",
    "基础架构": "云原生 / 基础架构",
    "大数据": "数据研发与平台",
    "测试": "质量与测试",
    "安全": "安全与隐私研发",
}
YEARS = re.compile(r"(?<!\d)(\d{1,2})(?:\s*(?:[-~～至—–]|到)\s*\d{1,2})?\s*(?:\+\s*)?年(?:以上|及以上|及其以上|经验|相关经验|工作经验|从业经验|研发经验|开发经验|经验者|\s)")
DEGREE = re.compile(r"博士|硕士|研究生|本科|学士|大专")
EVIDENCE = (
    ("年限较高", 25, "任职要求出现至少 5 年的年限表达"),
    ("研究生学历", 15, "硕士、研究生或博士，未同时出现本科、大专等较低选项"),
    ("技术深度", 20, "精通、深入掌握、深入理解或源码、底层原理等措辞"),
    ("生产落地", 15, "生产环境、量产、上线落地或端到端交付等措辞"),
    ("规模与性能", 15, "高并发、低延迟、规模化、大规模或性能优化等措辞"),
    ("主导或独立负责", 10, "主导、独立负责、牵头或技术负责人等措辞"),
)
PATTERNS = tuple(re.compile(value, re.I) for value in (
    r"精通|深入掌握|深入理解|底层原理|源码级|核心原理|deep understanding|expertise",
    r"生产环境|生产级|生产落地|上线落地|量产|端到端交付|线上运行|落地经验|production experience|production-grade",
    r"高并发|低延迟|高可用|大规模|规模化|性能优化|高吞吐|亿级|high.?throughput|low.?latency|at scale",
    r"独立负责|独立承担|主导|牵头|技术负责人|owner|end.to.end ownership",
))
BONUS = re.compile(r"(?m)^\s*(?:[【\[（(]\s*)?(?:加分项|优先条件|优先考虑|加分条件|preferred qualifications)\s*(?:[】\]）)]\s*)?[:：]?\s*")
INLINE_PREFERRED = re.compile(r"优先(?:考虑)?[。；;：:]?\s*$|加分[。；;：:]?\s*$")
CLIENT_TRACKS = ("移动端 Android / iOS", "客户端研发", "音视频与多媒体", "AI 应用与 Agent",
                 "模型推理与加速", "大模型训练与研究")


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def role(record):
    title = normalized(record["title"])
    category, sub = record["category"], record["speciality"]
    rules = TECH_DIRECTIONS if category == "研发" else OPERATING_DIRECTIONS.get(category, ())
    for name, pattern in rules:
        if re.search(pattern, title):
            return name
    if category == "研发":
        if sub in TECH_SPECIALITIES:
            return TECH_SPECIALITIES[sub]
        return f"研发 · {sub}" if sub else "研发 · 其他方向"
    return f"{category} · {sub}" if sub and sub != category else f"{category} · 综合"


def labeled_requirement(text):
    main, bonus = [], []
    for index, part in enumerate(BONUS.split(text)):
        if index:
            bonus.append(part)
            continue
        # Keep explicitly designated inline preferences out of the main requirement signal.
        for clause in re.split(r"[\n；;]", part):
            (bonus if INLINE_PREFERRED.search(clause) else main).append(clause)
    return normalized("\n".join(main)), normalized("\n".join(bonus))


def classify_evidence(requirement):
    years = [int(value) for value in YEARS.findall(requirement) if 0 < int(value) <= 20]
    degrees = DEGREE.findall(requirement)
    flags = [
        bool(years and max(years) >= 5),
        bool(degrees and not any(name in {"本科", "学士", "大专"} for name in degrees)),
        *(bool(pattern.search(requirement)) for pattern in PATTERNS),
    ]
    return flags, bool(years), bool(degrees)


def ranked(counts, limit=None):
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit]


def percentage(count, total):
    return round(100 * count / total, 1) if total else 0


def note(record, tokens):
    # This excerpt is optional evidence for the interactive analysis. The JD library keeps the full text.
    main = record["requirements"].splitlines()
    for unit in main:
        if any(token in unit for token in tokens):
            return unit.strip()[:230]
    return next((unit.strip()[:180] for unit in main if unit.strip()), "")


def analyze(records):
    lexicon = {name: regex for name, (_, regex) in load_skills().items()}
    groups = defaultdict(list)
    index = []
    all_dated = 0
    for i, job in enumerate(records):
        direction = role(job)
        required, bonus = labeled_requirement(job["requirements"])
        all_text = normalized(job["description"] + "\n" + job["requirements"])
        flags, years, degrees = classify_evidence(required)
        matches = {
            name: {skill for skill, rx in lexicon.items() if rx.search(text)}
            for name, text in (("required", required), ("bonus", bonus), ("body", all_text))
        }
        score = sum(int(flag) * item[1] for flag, item in zip(flags, EVIDENCE))
        groups[direction].append((job, flags, years, degrees, matches, score))
        all_dated += bool(job["date"])
        index.append([job["id"], job["title"], job["category"], job["speciality"], direction,
                      job["locations"], job["date"], i // SHARD_SIZE + 1])

    result = []
    start = SNAPSHOT - timedelta(days=27)
    date_spans = [(start + timedelta(days=7 * i), start + timedelta(days=7 * i + 6)) for i in range(4)]
    week_labels = [f"{a:%m-%d}–{b:%m-%d}" for a, b in date_spans]
    global_weeks = [0] * len(date_spans)
    for label, jobs in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
        n = len(jobs)
        skills = {key: Counter(word for row in jobs for word in row[4][key])
                  for key in ("required", "bonus", "body")}
        weeks = [sum(a.isoformat() <= row[0]["date"] <= b.isoformat() for row in jobs) for a, b in date_spans]
        for i, value in enumerate(weeks):
            global_weeks[i] += value
        examples = []
        for row in sorted(jobs, key=lambda j: (-j[5], j[0]["id"]))[:3]:
            job = row[0]
            examples.append({
                "id": job["id"], "title": job["title"], "locations": job["locations"],
                "text": note(job, ["以上", "主导", "精通", "大规模", "分布式", "生产"]),
            })
        result.append({
            "name": label,
            "n": n,
            "category": ranked(Counter(row[0]["category"] for row in jobs), 1)[0][0],
            "score": round(sum(row[5] for row in jobs) / n, 1),
            "dated": sum(bool(row[0]["date"]) for row in jobs),
            "weeks": weeks,
            "flags": [sum(row[1][i] for row in jobs) for i in range(len(EVIDENCE))],
            "annual": sum(row[2] for row in jobs),
            "degree": sum(row[3] for row in jobs),
            "topSkills": {key: ranked(values, 30) for key, values in skills.items()},
            "cities": ranked(Counter(city for row in jobs for city in row[0]["locations"]), 8),
            "examples": examples,
        })
    eligible = [row for row in result if row["n"] >= 25]
    counts = sorted(row["n"] for row in eligible)
    boundary = {"count": counts[max(0, (len(counts) * 3 + 3) // 4 - 1)],
                "score": round(median(row["score"] for row in eligible), 1)}
    return index, {
        "n": len(records), "dated": all_dated, "weeks": week_labels, "totals": global_weeks,
        "metrics": EVIDENCE, "tracks": [name for name in CLIENT_TRACKS if name in groups],
        "boundary": boundary, "directions": result,
    }


def validate_source(dataset):
    coverage = dataset["coverage"]
    ids = set()
    for row in dataset["records"]:
        identifier = row["id"]
        if (
            not JOB_ID.fullmatch(identifier) or identifier in ids
            or row["url"] != f"{SITE}/{identifier}/detail"
            or not all(row[key].strip() for key in ("title", "description", "requirements"))
            or not isinstance(row["locations"], list)
        ):
            raise ValueError(f"职位记录不满足链接、唯一性或正文完整性校验：{identifier}")
        ids.add(identifier)
    removed = {item["id"] for item in coverage["unavailable"]}
    if (not coverage["complete"] or coverage["missing_ids"] or ids & removed
            or len(ids) + len(removed) != coverage["expected"]):
        raise ValueError("待采清单或官网覆盖数量尚未核验")


def output():
    dataset = json.loads(LOCAL.read_text(encoding="utf-8"))
    validate_source(dataset)
    records = dataset["records"]
    index, measures = analyze(records)
    directory = REPORTS / "bytedance-jd"
    data = directory / "data"
    data.mkdir(parents=True, exist_ok=True)
    expected_shards = set()
    for offset in range(0, len(records), SHARD_SIZE):
        part = records[offset:offset + SHARD_SIZE]
        fname = f"jd-{offset // SHARD_SIZE + 1:03d}.json"
        expected_shards.add(fname)
        # The visible document fields are stored verbatim from the verified snapshot.
        dump(data / fname, {job["id"]: [job[k] for k in ("description", "requirements", "employment", "source", "url")]
                            for job in part})
    if {p.name for p in data.glob("jd-*.json")} != expected_shards:
        raise ValueError("详情数据目录中存在不属于此快照的分片")
    dump(data / "index.json", {"snapshot": SNAPSHOT.isoformat(), "pages": dataset["coverage"]["pages"],
                              "count": len(records), "offline": dataset["coverage"]["unavailable"],
                              "rows": index})
    dump(REPORTS / "bytedance-analysis.json", measures)

    targets = {name: directory / name for name in ("index.html", "site.css", "reader.js")}
    targets["analysis.html"] = REPORTS / "字节岗位需求与门槛.html"
    targets["analysis.js"] = REPORTS / "bytedance-analysis.js"
    for name, target in targets.items():
        target.write_text((TEMPLATES / name).read_text(encoding="utf-8")
                          .replace("__JD_COUNT__", f"{len(records):,}")
                          .replace("__SNAPSHOT__", html.escape(SNAPSHOT.isoformat())), encoding="utf-8")
    print(f"{len(records):,} 条完整 JD · {len(expected_shards)} 个正文分片 · {len(measures['directions'])} 个方向")


if __name__ == "__main__":
    output()
