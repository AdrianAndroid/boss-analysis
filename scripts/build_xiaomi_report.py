#!/usr/bin/env python3
"""从 data/xiaomi-*/checkpoint.json 构建小米招聘专题报告。

用法：python3 scripts/build_xiaomi_report.py [--date 2026-12-26]

口径要点（详见 config/xiaomi_boards.json 与 docs/SOURCES.md 小米一节）：
- 四渠道：社招 type=1、校招 type=2、实习 type=3、顶尖人才 type=4；
- 顶尖人才是校招子集（type=4 是查询过滤，记录自身 type 仍为 2），按官网 id 全局去重，
  校招中属于顶尖集合的记录归入「顶尖人才」组，保证四个组合计 = 唯一岗位数；
- 接口无结构化类别/学历/经验字段：类别轴用一级部门，学历与年限从任职要求文本提取。
"""

import argparse
import re
from collections import Counter
from pathlib import Path

from build_kuaishou_report import load_skills, normalized, read_json
from xiaomi_dashboard import build_dashboard

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATE = "2026-12-26"

# (checkpoint 目录, 渠道名)；顺序即报告分组与 KPI 顺序。
CHANNELS = (
    ("xiaomi-social", "社招"),
    ("xiaomi-campus", "校招"),
    ("xiaomi-intern", "实习"),
    ("xiaomi-top-talent", "顶尖人才"),
)
TOP_DIR = "xiaomi-top-talent"

# 采集质量闸门（与 config/xiaomi_boards.json gates 对齐）。
GATE_MIN_UNIQUE = 3000
GATE_BODY_RATE = 0.99

TITLE_DIRECTIONS = {
    "大模型与生成式 AI": r"大模型|生成式|多模态|aigc|\bllm\b|mimo|预训练|强化学习|自然语言|\bnlp\b|\bagent\b|智能体",
    "算法（搜推广/视觉/语音）": r"算法|推荐|搜索|广告|机器学习|深度学习|计算机视觉|\bcv\b|图像|影像算法|语音|语义",
    "自动驾驶与智能座舱": r"自动驾驶|智能驾驶|智驾|座舱|车联网|舱驾|整车|三电|底盘|动力|电池|电机|电控|热管理|汽车",
    "机器人与具身智能": r"机器人|具身|人形|机械臂|\bslam\b|定位导航",
    "手机/IoT/移动端与硬件": r"android|安卓|\bios\b|鸿蒙|harmony|flutter|客户端|移动端|前端|蓝牙|音视频|相机|影像|iot|嵌入式|linux|驱动|\bbsp\b|芯片|半导体|射频|天线|硬件|结构|电路|\bpcb\b",
    "后端/云/数据/安全": r"java|\bgo\b|python|后端|服务端|云计算|云原生|分布式|数据库|中间件|大数据|数据开发|数据仓库|数据分析|运维|devops|\bsre\b|安全|测试开发",
    "制造/质量/供应链": r"工艺|制造|质量|可靠性|材料|模具|注塑|压铸|装配|工业工程|\bnpi\b|pdi|售后|交付|供应链|采购|物流|仓储",
    "产品/设计/运营/职能": r"产品经理|产品设计|\bui\b|\bux\b|交互|视觉设计|运营|市场|品牌|销售|商务|渠道|零售|门店|人力|财务|法务|行政|客服|培训|公关|政府事务",
}

TEST_TITLE_RE = re.compile(r"测试职位|勿投|测试数据")

_EDU_THRESHOLD_RE = re.compile(r"(博士|硕士|研究生|本科|学士|大专|专科)\s*(?:及以上|或以上|以上)")
_EDU_FIELD_RE = re.compile(r"学历[^。；;\n]{0,12}?(博士|硕士|研究生|本科|学士|大专|专科)")
_EDU_FALLBACK_ORDER = ("博士", "硕士", "本科", "大专")
_EDU_NORMALIZE = {"研究生": "硕士", "学士": "本科", "专科": "大专"}


def derive_education(text):
    """从 JD 文本提取最低学历要求；优先『X 及以上』阈值表述。"""
    if not text:
        return ""
    m = _EDU_THRESHOLD_RE.search(text) or _EDU_FIELD_RE.search(text)
    if m:
        return _EDU_NORMALIZE.get(m.group(1), m.group(1))
    for level in _EDU_FALLBACK_ORDER:
        if level in text:
            return level
    return ""


_EXP_RANGE_RE = re.compile(r"(\d{1,2})\s*[-—~～至]\s*(\d{1,2})\s*年")
_EXP_MIN_RE = re.compile(r"(\d{1,2})\s*年\s*(?:及)?以上")
_EXP_YEARS_RE = re.compile(r"(\d{1,2})\s*年(?:[^。；;\n]{0,8}?)经验")


def derive_experience(text):
    """从任职要求文本提取工作年限；无法可靠提取时返回空串。"""
    if not text:
        return ""
    m = _EXP_RANGE_RE.search(text)
    if m:
        return f"{m.group(1)}-{m.group(2)}年"
    m = _EXP_MIN_RE.search(text)
    if m:
        return f"{m.group(1)}年以上"
    m = _EXP_YEARS_RE.search(text)
    if m:
        return f"{m.group(1)}年经验"
    if "应届" in text:
        return "应届"
    return ""


def record_key(record):
    return str(record.get("id") or record.get("postId") or "").strip()


def parse_xiaomi(record, cohort):
    fields = record.get("fields") or {}
    title = record.get("title") or ""
    description = record.get("description") or ""
    requirements = record.get("requirements") or ""
    department = (record.get("department") or fields.get("levelOneDeptName") or "").strip()
    cities = record.get("cities") or fields.get("cityZhNames") or []
    return {
        "channel": record.get("channel", ""),
        "cohort": cohort,
        # 接口没有职位类别字段：一级部门作为主分类轴。
        "category": department or "官网未标注部门",
        "speciality": "",
        "locations": set(cities),
        "experience": derive_experience(requirements) or derive_experience(description),
        "education": derive_education(requirements) or derive_education(description),
        "date": record.get("publishTime") or "",
        "title": title,
        "url": record.get("url") or "",
        "description": normalized(description),
        "requirements": normalized(requirements),
        "priority": False,
        "org": department,
        "recruitNum": "",
    }


def load_distinct():
    """读取四个 checkpoint，校验完整性并按 id 全局去重。

    返回 groups（有序 cohort → jobs）、raw_counts（各渠道原始条数）、
    items（去重后的 (cohort, record)，供 JD 阅读器复用）、gate（闸门指标）。
    """
    checkpoints = {}
    raw_counts = {}
    for dirname, cohort in CHANNELS:
        path = ROOT / "data" / dirname / "checkpoint.json"
        snapshot = read_json(path)
        coverage = snapshot.get("coverage", {})
        records = snapshot.get("records", [])
        if not coverage.get("complete"):
            raise ValueError(f"快照尚未采集完成：{path}（{coverage.get('status')}）")
        if len(records) != coverage.get("unique_jds"):
            raise ValueError(f"快照数量与 coverage.unique_jds 不一致：{path}")
        ids = [record_key(r) for r in records]
        if not all(ids) or len(set(ids)) != len(ids):
            raise ValueError(f"快照存在空 id 或渠道内重复 id：{path}")
        checkpoints[cohort] = records
        raw_counts[cohort] = len(records)

    top_keys = {record_key(r) for r in checkpoints["顶尖人才"]}

    groups = {cohort: [] for _, cohort in CHANNELS}
    items = []
    seen = set()
    duplicate_cross_channel = 0
    test_titles = 0
    missing_body = 0

    for _, cohort in CHANNELS:
        for record in checkpoints[cohort]:
            key = record_key(record)
            if key in seen:
                duplicate_cross_channel += 1
                continue
            seen.add(key)
            if TEST_TITLE_RE.search(record.get("title") or ""):
                test_titles += 1
                continue
            if not (record.get("description") or "").strip() or not (record.get("requirements") or "").strip():
                missing_body += 1
            # 顶尖人才是跨校招/实习的精选子集（160 条 type=2 + 17 条 type=3），
            # 只要 id 命中顶尖集合，统一归入「顶尖人才」组，与官网四个项目筛选 tab 对齐。
            effective = "顶尖人才" if key in top_keys else cohort
            groups[effective].append(parse_xiaomi(record, effective))
            items.append((effective, record))

    total_unique = len(seen)
    body_ok = sum(
        1 for _, record in items
        if (record.get("description") or "").strip() and (record.get("requirements") or "").strip()
    )
    gate = {
        "total_unique": total_unique,
        "cross_channel_duplicates": duplicate_cross_channel,
        "test_titles": test_titles,
        "missing_body": missing_body,
        "body_rate": body_ok / total_unique if total_unique else 0.0,
        "top_subset_size": len(top_keys),
    }
    return groups, raw_counts, items, gate


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=DEFAULT_DATE)
    args = parser.parse_args()

    groups, raw_counts, items, gate = load_distinct()

    print(
        "渠道原始：" + " · ".join(f"{name} {count:,}" for name, count in raw_counts.items())
    )
    print(
        f"去重后 {gate['total_unique']:,} · 跨渠道重复 {gate['cross_channel_duplicates']} · "
        f"测试职位 {gate['test_titles']} · 正文缺失 {gate['missing_body']} · "
        f"正文完整率 {gate['body_rate']:.2%} · 顶尖子集 {gate['top_subset_size']}"
    )
    if gate["total_unique"] < GATE_MIN_UNIQUE:
        raise SystemExit(f"质量闸门失败：唯一岗位 {gate['total_unique']} < {GATE_MIN_UNIQUE}")
    if gate["body_rate"] < GATE_BODY_RATE:
        raise SystemExit(f"质量闸门失败：正文完整率 {gate['body_rate']:.2%} < {GATE_BODY_RATE:.0%}")

    all_jobs = [job for members in groups.values() for job in members]
    patterns = load_skills()
    from build_kuaishou_report import analyze
    analyze(all_jobs, patterns)

    incomplete = sum(
        1 for job in all_jobs
        if not (job["description"] or "").strip() or not (job["requirements"] or "").strip()
    )

    html = build_dashboard(groups, raw_counts, incomplete, args.date, TITLE_DIRECTIONS)
    out = ROOT / "reports" / args.date / "小米招聘专题.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"生成 {out.relative_to(ROOT)} · 纳入分析 {len(all_jobs):,} · 正文不完整 {incomplete}")
    for name, members in groups.items():
        print(f"  {name}: {len(members):,}")


if __name__ == "__main__":
    main()
