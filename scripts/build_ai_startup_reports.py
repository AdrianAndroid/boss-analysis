#!/usr/bin/env python3
"""月之暗面（Moka）与 MiniMax（飞书招聘门户）专题报告 + 双栏 JD 阅读器构建。

用法：
  python3 scripts/build_ai_startup_reports.py moonshot
  python3 scripts/build_ai_startup_reports.py minimax
  python3 scripts/build_ai_startup_reports.py all

输入：data/moka-moonshot/checkpoint.json、data/feishu-minimax-{campus,social}/checkpoint.json
产出：
  reports/<date>/<报告>.html
  reports/<date>/<reader-dir>/（index.html + reader.js + site.css + data/*.json）

两家公司的采集 schema 由 scripts/fetch_cn_ats_ego.mjs 统一；本脚本只负责口径归并、
技能分析、图表渲染（复用 kuaishou_* 共享原语）与阅读器发布。
"""

import argparse
import json
import re
from collections import Counter, OrderedDict
from html import escape
from html.parser import HTMLParser
from pathlib import Path

from build_kuaishou_report import ROOT, analyze, load_skills, normalized, read_json
from build_xiaomi_report import derive_education, derive_experience
from kuaishou_dashboard import STYLES, count_terms, profiles, row_values, split_by, tagged
from kuaishou_report_charts import (
    bar_rows, exact_table, figure, grid, heatmap, ranked, section, share,
)

CHART_SCRIPT = ROOT / "scripts" / "ai_startup_dashboard.js"
READER_TEMPLATE = ROOT / "scripts" / "bytedance_pages" / "index.html"
SHARD_SIZE = 100
SNAPSHOT_DEFAULT = "2026-12-26"

TITLE_DIRECTIONS = {
    "大模型 / Agent / LLM": r"大模型|生成式|多模态|aigc|\bllm\b|mimo|kimi|agent|智能体|预训练|强化学习|\brl\b|rag|微调|推理|自然语言|\bnlp\b",
    "算法（视觉/语音/搜推广/数据）": r"算法|机器学习|深度学习|计算机视觉|\bcv\b|图像|语音|语义|推荐|搜索|广告|数据挖掘|数据科学",
    "后端 / 平台 / 基础设施 / 数据": r"后端|服务端|java|\bgo\b|python|c\+\+|分布式|云原生|gpu|算力|基础设施|基础架构|平台|数据库|中间件|大数据|数据工程|数据开发|数据平台|运维|devops|\bsre\b",
    "前端 / 客户端 / 移动端": r"前端|客户端|android|安卓|\bios\b|flutter|跨端|web 开发|全栈|游戏客户端|图形",
    "硬件 / 芯片 / 机器人 / 具身": r"芯片|半导体|硬件|电路|\bpcb\b|机器人|具身|人形|嵌入式|驱动|固件|fpga|asic|散热|结构|传感器",
    "产品 / 设计 / 运营 / 商业化 / 职能": r"产品经理|产品设计|\bui\b|\bux\b|交互|视觉设计|设计|运营|市场|品牌|销售|商务|\bbd\b|商业化|增长|公关|媒介|人力|招聘|财务|法务|行政|职能|供应链|采购|数据分析|项目管理",
}


# ---------------------------------------------------------------- HTML → 纯文本
class _HTMLToText(HTMLParser):
    BLOCK = {"p", "br", "div", "li", "h1", "h2", "h3", "h4", "tr", "section", "article"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCK:
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("· ")

    def handle_endtag(self, tag):
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)

    def text(self):
        out = "".join(self.parts)
        out = re.sub(r"[ \t\r\f\v]+", " ", out)
        out = re.sub(r"\n[ \t]+", "\n", out)
        out = re.sub(r"\n{3,}", "\n\n", out)
        return out.strip()


def html_to_text(value):
    if not value:
        return ""
    if "<" not in value:
        return value.strip()
    parser = _HTMLToText()
    parser.feed(value)
    return parser.text()


# ---------------------------------------------------------------- 公司档案
PROFILES = {
    "moonshot": {
        "company": "月之暗面 Moonshot AI（Kimi）",
        "short": "月之暗面",
        "report_file": "月之暗面招聘专题.html",
        "reader_dir": "moonshot-jd",
        "reader_title": "月之暗面招聘",
        "source_name": "Moka 招聘板 · 月之暗面",
        "official_url": "https://careers.kimi.com/",
        "official_label": "月之暗面招聘官网（Kimi Careers）",
        "boards": [("moka-moonshot", "全部")],
        "cohort_mode": "constant",          # 单一组「全部」
        "constant_cohort": "全部",
        "direction_label": "职位性质",
        "category_label": "职能分类",
        "category_note": "类别沿用 Moka 职能分类字段（如 技术类/Technical、产品类/Product）；技术方向由本专题按标题关键词归类。",
        "search_placeholder": "例如：Agent、强化学习、产品、5a9f34bc",
        "nav_report_text": "月之暗面招聘专题",
        "reader_intro": (
            "来源为月之暗面 Moka 招聘板（app.mokahr.com/apply/moonshot/148506）2026-12-26 快照，"
            "经 ego lite 浏览器内 JSON.parse 钩子捕获前端解密后的列表响应，只读采集、未导出登录态。"
            "日期取官网 publishedAt；职位性质（全职/实习）与职能分类沿用 Moka 字段，JD 正文为官网 HTML 转纯文本。"
        ),
        "theme": """
:root{
  --accent:#3b5bff; --accent-strong:#2a44d8; --accent-soft:#eef1ff; --accent-tint:#c9d4ff;
  --chart-accent:#3b5bff; --chart-accent-strong:#2a44d8; --chart-accent-light:#8b9bff;
  --chart-accent-soft:#eef1ff; --chart-accent-rgb:59,91,255;
  --chart-ink:#1b2030; --chart-ink-soft:#3d4663; --chart-muted:#69738f; --chart-line:#e7eaf6;
}
body{background:
  radial-gradient(900px 460px at 88% -6%, rgba(59,91,255,.22), transparent 70%),
  radial-gradient(760px 380px at 4% 12%, rgba(201,212,255,.5), transparent 70%), var(--canvas);}
.hero{background:linear-gradient(132deg,#0a0d1f 0%,#1b2570 55%,#3b5bff 100%);
  box-shadow:0 26px 60px -34px rgba(20,32,120,.85), inset 0 1px 0 rgba(255,255,255,.08);}
.hero::before{background:radial-gradient(circle, rgba(150,170,255,.35), transparent 68%);}
.hero::after{background:radial-gradient(circle, rgba(90,120,255,.45), transparent 70%);}
.eyebrow{color:#d4dcff;background:rgba(255,255,255,.09);border-color:rgba(255,255,255,.18);}
.eyebrow::before{background:#aebcff;box-shadow:0 0 0 4px rgba(120,140,255,.22);}
h1{background:linear-gradient(100deg,#ffffff 20%,#d6deff 100%);-webkit-background-clip:text;background-clip:text;color:transparent;}
.hero-subtitle{color:#e3e8ff;}
.kpis{grid-template-columns:repeat(2,minmax(0,1fr));}
@media(min-width:760px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr));}}
.kpis div:first-child{background:linear-gradient(140deg,#dfe5ff 0%,#aab8ff 100%);border-color:transparent;color:#101a55;}
.findings div::before{background:linear-gradient(180deg,#7d8fff,#3b5bff);}
.ks-figure h3::before,.report-section h2 .num,.minor-label{accent-color:#3b5bff;}
""",
    },
    "minimax": {
        "company": "MiniMax",
        "short": "MiniMax",
        "report_file": "MiniMax招聘专题.html",
        "reader_dir": "minimax-jd",
        "reader_title": "MiniMax 招聘",
        "source_name": "飞书招聘门户 · MiniMax",
        "official_url": "https://www.minimax.cn/careers",
        "official_label": "MiniMax 招聘官网",
        "boards": [("feishu-minimax-campus", "校招门户"), ("feishu-minimax-social", "社招门户")],
        "cohort_mode": "recruit_parent",    # 社招 / 校招
        "constant_cohort": "全部",
        "direction_label": "招聘类型",
        "category_label": "职位族",
        "category_note": "飞书列表接口不返回官网职位类别，职位族由本专题按岗位标题归纳（对齐官网 研发/算法/产品/设计/运营/市场/职能 筛选）；技术方向另按标题关键词归类。",
        "search_placeholder": "例如：大模型、Agent、数据分析、7712674789",
        "nav_report_text": "MiniMax 招聘专题",
        "reader_intro": (
            "来源为 MiniMax 飞书招聘双门户 2026-12-26 快照（校招 storefront 379481 与社招 /index/），"
            "经 ego lite 浏览器内 JSON.parse 钩子捕获页面自身签名请求的明文响应，未逆向 _signature、未导出登录态。"
            "两个门户的同一职位按 id 去重；招聘类型（社招/校招）与职位性质（全职/实习）沿用飞书字段。"
        ),
        "theme": """
:root{
  --accent:#6a5cff; --accent-strong:#5144e0; --accent-soft:#f0efff; --accent-tint:#d3ccff;
  --chart-accent:#6a5cff; --chart-accent-strong:#5144e0; --chart-accent-light:#a8a1ff;
  --chart-accent-soft:#f0efff; --chart-accent-rgb:106,92,255;
  --chart-ink:#201a33; --chart-ink-soft:#453d63; --chart-muted:#6f6790; --chart-line:#ebe8f8;
}
body{background:
  radial-gradient(900px 460px at 88% -6%, rgba(106,92,255,.22), transparent 70%),
  radial-gradient(760px 380px at 4% 12%, rgba(211,204,255,.5), transparent 70%), var(--canvas);}
.hero{background:linear-gradient(132deg,#120b2e 0%,#3b2a8f 55%,#6a5cff 100%);
  box-shadow:0 26px 60px -34px rgba(58,32,160,.85), inset 0 1px 0 rgba(255,255,255,.08);}
.hero::before{background:radial-gradient(circle, rgba(190,180,255,.35), transparent 68%);}
.hero::after{background:radial-gradient(circle, rgba(140,120,255,.45), transparent 70%);}
.eyebrow{color:#e2dcff;background:rgba(255,255,255,.09);border-color:rgba(255,255,255,.18);}
.eyebrow::before{background:#c3b8ff;box-shadow:0 0 0 4px rgba(150,130,255,.22);}
h1{background:linear-gradient(100deg,#ffffff 20%,#e2dcff 100%);-webkit-background-clip:text;background-clip:text;color:transparent;}
.hero-subtitle{color:#ece8ff;}
.kpis{grid-template-columns:repeat(3,minmax(0,1fr));}
@media(max-width:900px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr));}}
.kpis div:first-child{background:linear-gradient(140deg,#e6e1ff 0%,#bdb2ff 100%);border-color:transparent;color:#241a66;}
.findings div::before{background:linear-gradient(180deg,#9a8cff,#6a5cff);}
.ks-figure h3::before,.report-section h2 .num,.minor-label{accent-color:#6a5cff;}
""",
    },
}


# ---------------------------------------------------------------- 数据归并
def moka_clean_cities(record):
    locations = (record.get("fields") or {}).get("locations") or []
    labels = []
    for loc in locations:
        country = (loc.get("country") or "").strip()
        if country and country != "中国":
            labels.append(country)
            continue
        city = (loc.get("cityName") or "").strip()
        province = (loc.get("provinceName") or "").strip()
        if not city:
            label = province
        elif city.endswith(("区", "县")):
            label = province or city          # 海淀区 → 北京市
        else:
            label = city                       # 深圳市 / 深圳 / 成都市
        if label:
            labels.append(label)
    return sorted(set(labels)) or list(record.get("cities") or [])


def tag_name(tag):
    if isinstance(tag, str):
        return tag
    if isinstance(tag, dict):
        return str(tag.get("name") or tag.get("i18n_name") or "").strip()
    return ""


# 飞书列表接口不返回职位类别（job_function/job_category 均为 null），用标题归纳职位族，
# 对齐官网筛选的 研发/产品/设计/运营/市场/职能 大类；仅用于结构视角，技能分析不依赖它。
FAMILY_RULES = OrderedDict([
    ("职能 / 支持", r"招聘|人力|hrbp|财务|法务|行政|秘书|采购|供应链|审计|税务|投资者关系|公共事务|政府关系|政府监管|监管|资金|总账|会计|it\s*负责人"),
    ("市场 / 销售 / 商务", r"marketing|市场|品牌|公关|媒介|销售|商务|\bbd\b|渠道|合作伙伴|政府事务|海外关系|pr\b|seo|geo|gtm|投放|营销|广告|创意|达人|增长|校园大使|account executive|general manager|communication"),
    ("产品 / 设计", r"产品经理|产品策划|产品设计|设计师|\bui\b|\bux\b|交互|视觉|用户研究|design"),
    ("AI / 算法 / 研究", r"\bai\b|大模型|算法|模型|agent|智能体|\bllm\b|large language|forward deployed|机器学习|深度学习|多模态|自然语言|\bnlp\b|计算机视觉|\bcv\b|语音|强化学习|\brl\b|预训练|生成式|aigc|数据科学|研究|research|scientist|推理|训练框架"),
    ("运营 / 生态", r"运营|生态|社区|内容策划|数据运营|专家网络|商家|客户成功"),
    ("研发 / 技术 / 数据", r"工程师|研发|开发|架构|系统|平台|infra|后端|前端|客户端|测试|质量|运维|devops|\bsre\b|数据|算力|gpu|芯片|安全|网络|存储|服务器|框架|机器人|嵌入式|数仓|finops|\bcpu\b|高性能通信|性能诊断|技术专家|技术负责人|engineer|engineering|\btpm\b"),
])


def classify_family(title):
    text = (title or "").lower()
    for family, pattern in FAMILY_RULES.items():
        if re.search(pattern, text):
            return family
    return "其他"


def loc_text(value):
    """飞书部分分类字段是 {zh_cn,en_us,i18n} 本地化对象，统一抽中文文案。"""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        return str(value.get("zh_cn") or value.get("i18n") or value.get("name") or value.get("en_us") or "").strip()
    return str(value).strip()


def resolve_category(platform, record):
    if platform == "moka":
        raw = record.get("category") or ""
        return loc_text(raw).split("/")[0].strip() or "未分类职能"
    fields = record.get("fields") or {}
    # 注意：subject 在飞书接口里是「招聘项目」（如 2028届实习生招聘），不是职位类别，不能用作分类轴。
    candidates = [
        record.get("category"),
        (fields.get("jobFunction") or {}).get("name") if isinstance(fields.get("jobFunction"), dict) else None,
        (fields.get("jobCategory") or {}).get("name") if isinstance(fields.get("jobCategory"), dict) else None,
        record.get("department"),
    ]
    for candidate in candidates:
        text = loc_text(candidate)
        if text:
            return text
    return classify_family(record.get("title"))


def cohort_of(profile_key, record, board_label):
    mode = PROFILES[profile_key]["cohort_mode"]
    if mode == "constant":
        return PROFILES[profile_key]["constant_cohort"]
    parent = (record.get("recruitParent") or "").strip()
    if parent in ("社招", "校招"):
        return parent
    return "校招" if "校招" in board_label else "社招"


def load_company(company_key, allow_partial=False):
    profile = PROFILES[company_key]
    items = []
    raw_counts = OrderedDict()
    seen = set()
    cross_duplicates = 0
    incomplete_body = 0

    for dirname, board_label in profile["boards"]:
        path = ROOT / "data" / dirname / "checkpoint.json"
        snapshot = read_json(path)
        coverage = snapshot.get("coverage", {})
        records = snapshot.get("records", [])
        if not coverage.get("complete") and not allow_partial:
            raise ValueError(f"快照尚未采集完成：{path}（{coverage.get('status')}）；确需用部分数据请加 --allow-partial")
        raw_counts[board_label] = len(records)
        for record in records:
            key = str(record.get("id") or record.get("postId") or "").strip()
            if not key:
                continue
            if key in seen:
                cross_duplicates += 1
                continue
            seen.add(key)
            desc_raw = record.get("description") or ""
            req_raw = record.get("requirements") or ""
            if record.get("platform") == "moka":
                description = html_to_text(desc_raw)
                requirements = html_to_text(req_raw)
                cities = moka_clean_cities(record)
            else:
                description = desc_raw.strip()
                requirements = req_raw.strip()
                cities = list(record.get("cities") or [])
            if not description or (record.get("platform") == "feishu" and not requirements):
                incomplete_body += 1
            cohort = cohort_of(company_key, record, board_label)
            tags = [name for name in (tag_name(t) for t in (record.get("tags") or [])) if name]
            priority = bool(record.get("priority")) or any(t in ("紧急", "高优") for t in tags)
            speciality = " · ".join(x for x in [record.get("commitment"), ("急招" if priority else ""), *tags] if x)
            job = {
                "cohort": cohort,
                "category": resolve_category(record.get("platform"), record),
                "speciality": speciality,
                "locations": set(cities),
                "experience": derive_experience(requirements) or derive_experience(description),
                "education": derive_education(requirements) or derive_education(description),
                "date": record.get("publishTime") or "",
                "title": (record.get("title") or "").strip(),
                "url": record.get("url") or "",
                "description": normalized(description),
                "requirements": normalized(requirements),
                "priority": priority,
                "org": record.get("department") or "",
                "recruit": record.get("commitment") or "",
            }
            items.append((cohort, record, job))

    groups = OrderedDict()
    for cohort, _, job in items:
        groups.setdefault(cohort, []).append(job)
    gate = {
        "unique": len(items),
        "raw_total": sum(raw_counts.values()),
        "raw_counts": raw_counts,
        "cross_duplicates": cross_duplicates,
        "incomplete_body": incomplete_body,
    }
    return profile, groups, items, gate


# ---------------------------------------------------------------- 报告渲染
def build_dashboard(profile, groups, gate, snapshot):
    jobs = [job for members in groups.values() for job in members]
    total = len(jobs)
    labels = list(groups)
    cohorts = list(groups.values())
    bases = list(map(len, cohorts))
    all_labels = ["全样本", *labels]
    all_bases = [total, *bases]
    samples = [jobs, *cohorts]

    roles = split_by(jobs, "category")
    role_names = list(roles)
    role_counts = [Counter(job["category"] for job in members) for members in samples]
    cities = Counter(city for job in jobs for city in job["locations"])
    top_roles = "、".join(f"{label} {len(roles[label]):,} 条" for label in role_names[:4]) or "官网未提供分类"
    top_city, city_count = ranked(cities, 1)[0] if cities else ("官网未显示", 0)

    direction_groups = [tagged(sample, TITLE_DIRECTIONS) for sample in samples]
    direction_order = sorted(TITLE_DIRECTIONS, key=lambda label: -len(direction_groups[0][label]))
    ai_count = len(direction_groups[0].get("大模型 / Agent / LLM", []))
    tech_union = set()
    for members in direction_groups[0].values():
        tech_union.update(id(job) for job in members)
    tech_share = share(len(tech_union), total)

    education = Counter(job["education"] for job in jobs if job["education"])
    experience = Counter((job["experience"] or "未标注") for job in jobs if job["experience"])

    kpis = [(f"{profile['short']} JD", total), *zip(labels, bases)]
    kpi_cards = "".join(f'<div><strong>{count:,}</strong><span>{escape(name)}</span></div>' for name, count in kpis)
    header = (
        f'<header class="hero"><p class="eyebrow">{escape(profile["company"])} · {escape(snapshot)} 快照</p>'
        f"<h1>{escape(profile['short'])}招聘专题</h1>"
        f'<p class="hero-subtitle">招聘官网全量在招岗位：岗位结构、技能需求、城市分布与任职门槛</p>'
        f'<div class="kpis">{kpi_cards}</div></header>'
    )

    findings = (
        '<div class="findings">'
        f'<div><strong>最大的职位类别</strong><p>{escape(top_roles)}。</p></div>'
        f'<div><strong>技术方向岗位占比</strong><p>按标题关键词归入任一技术方向的 JD 共 {len(tech_union):,} 条，'
        f"占全样本 {tech_share:.1%}；其中大模型 / Agent / LLM 方向 {ai_count:,} 条。</p></div>"
        f'<div><strong>{escape(top_city)}岗位最集中</strong><p>{city_count:,} 条 JD 标注{escape(top_city)}，'
        f"覆盖全部样本的 {share(city_count, total):.1%}；部分岗位同时标注多个城市。</p></div>"
        "</div>"
    )

    role_chart = figure(
        "各类别岗位有多少", "条长按 JD 数缩放，比例以全部 JD 为分母。",
        bar_rows([(label, len(members)) for label, members in roles.items()], total),
    )
    cohort_chart = figure(
        "各招聘类型的类别结构", "颜色按该组内的类别占比加深。",
        heatmap("类别", labels, row_values(role_counts[1:], role_names), bases),
    ) if len(labels) > 1 else ""
    direction_rows = [(label, [len(sample[label]) for sample in direction_groups]) for label in direction_order]
    direction_chart = figure(
        "岗位标题中的技术方向", "按标题匹配，同一份 JD 可计入多个方向。",
        heatmap("技术方向", all_labels, direction_rows, all_bases),
    )
    demand = section(
        "现在需要哪些岗位",
        grid([role_chart, cohort_chart, direction_chart]) if cohort_chart else grid([role_chart, direction_chart]),
        profile["category_note"],
    )

    skill_counts = [count_terms(members, "hits") for members in samples]
    requirement_counts = count_terms(jobs, "required")
    top_skills = [term for term, _ in ranked(skill_counts[0], 24)]
    requirement_chart = figure(
        "高频技能与任职要求覆盖", "同一技能在同一份 JD 中只计一次。",
        heatmap("技能", ["JD 正文", "任职要求"],
                row_values([skill_counts[0], requirement_counts], top_skills), [total, total]),
    )
    entry_skill_chart = figure(
        "不同招聘类型的高频技能", "对比相同技能在各组正文中的覆盖。",
        heatmap("技能", labels, row_values(skill_counts[1:], top_skills), bases),
    ) if len(labels) > 1 else ""
    families = [count_terms(members, "families") for members in samples]
    family_chart = figure(
        "技能族覆盖", "命中一个技能族的任一词即计入，同一份 JD 可覆盖多个族。",
        heatmap("技能族", all_labels,
                row_values(families, [name for name, _ in ranked(families[0])]), all_bases),
    )
    common = set(top_skills[:18])
    from itertools import combinations
    joint = Counter(pair for job in jobs for pair in combinations(sorted(job["hits"] & common), 2))
    joint_chart = figure(
        "经常一起出现的技能", "在全样本高频的 18 项技能中计算同一份 JD 内的共现。",
        bar_rows([(" + ".join(pair), count) for pair, count in ranked(joint, 12)], total),
    )
    role_skill_samples = {key: roles[key] for key in role_names[:6]}
    role_skill_sets = [count_terms(members, "required") for members in role_skill_samples.values()]
    role_skill_names = dict.fromkeys(name for counts in role_skill_sets for name, _ in ranked(counts, 4))
    role_skill_chart = f'<div class="wide">{figure(
        "主要类别的技能差异", "取各主要类别任职要求中的前 4 项并集，占比以该类别 JD 为分母。",
        heatmap("技能", role_skill_samples, row_values(role_skill_sets, role_skill_names),
                [len(members) for members in role_skill_samples.values()]),
    )}</div>'
    direction_skill_rows = []
    for label in direction_order:
        members = direction_groups[0][label]
        terms = "、".join(f"{term}（{count}）" for term, count in ranked(count_terms(members, "required"), 6))
        direction_skill_rows.append((label, len(members), terms or "词表暂无命中"))
    direction_skills = figure(
        "主要技术方向的技能", "从按标题识别的岗位中统计，括号为任职要求命中条数。",
        exact_table(["技术方向", "JD 数", "高频任职要求"], direction_skill_rows),
    )
    skill_blocks = [role_skill_chart, direction_skills, requirement_chart, family_chart, joint_chart]
    if entry_skill_chart:
        skill_blocks.insert(3, entry_skill_chart)
    skills = section("技能需求总览", grid(skill_blocks))

    profiles_block = profiles(roles, labels)

    city_rows = row_values(
        [Counter(city for job in sample for city in job["locations"]) for sample in samples],
        [name for name, _ in ranked(cities)],
    )
    city_rows.append(("官网未显示地点", [sum(not job["locations"] for job in sample) for sample in samples]))
    city_chart = figure(
        "各招聘类型覆盖的城市", "多地点 JD 会计入多个城市。",
        heatmap("城市", all_labels, city_rows, all_bases),
    )
    city_columns = list(ranked(cities, 6))
    city_role_chart = figure(
        "主要招聘城市 · 类别结构", "选取 JD 覆盖最多的六个城市，占比以该城市 JD 为分母。",
        heatmap("类别", [city for city, _ in city_columns],
                [(label, [sum(city in job["locations"] for job in members) for city, _ in city_columns])
                 for label, members in roles.items()],
                [count for _, count in city_columns]),
    )
    geography = section(
        "在哪些城市招聘", grid([city_chart, city_role_chart]),
        f"本期覆盖 {len(cities)} 个城市/地区；工作地点为官网字段，部分 JD 同时标注多个城市。",
    )

    eligibility = []
    if education:
        eligibility.append(figure(
            "学历要求分布（文本提取）", "从任职要求文本提取最低学历；为空表示未检出明确学历。",
            bar_rows(ranked(education), total),
        ))
    if experience:
        eligibility.append(figure(
            "工作年限分布（文本提取）", "从任职要求文本提取；「未标注」包含未写明年限的 JD。",
            bar_rows(ranked(experience), bases[0]),
        ))
    eligibility_section = section("学历与工作经验要求", grid(eligibility)) if eligibility else ""

    fresh_rows = []
    as_of = __import__("datetime").date.fromisoformat(snapshot)
    start = (as_of - __import__("datetime").timedelta(days=29)).isoformat()
    for label, members in groups.items():
        updated = sum(start <= job["date"] <= snapshot for job in members if job["date"])
        fresh_rows.append((label, "官网发布日期", f"{updated:,} · {share(updated, len(members)):.1%}", f"{len(members):,}"))
    freshness = section(
        "近 30 天发布的岗位",
        figure("各组近 30 天仍在列的岗位", f"日期窗口 {start} 至 {snapshot}，按官网发布日期统计。",
               exact_table(["分组", "日期字段", "窗口内 JD", "组内总量"], fresh_rows)),
        "发布日期由招聘平台返回；窗口包含采集当天，当天可能尚未结束。",
    )

    raw_note = "、".join(f"{name} {count:,}" for name, count in gate["raw_counts"].items())
    method = section("数据口径与来源", f"""
        <ul class="method">
          <li>采集时间 {escape(snapshot)}；{escape(profile['short'])}各入口原始记录合计 {gate['raw_total']:,} 条（{escape(raw_note)}），
          跨入口按职位 id 去重 {gate['cross_duplicates']} 条，纳入分析 <strong>{total:,}</strong> 条；
          正文不完整 {gate['incomplete_body']} 条（报告保留计数，JD 阅读器跳过缺正文条目）。</li>
          <li>{escape(profile['reader_intro'])}</li>
          <li>技能按 <code>config/skills_learning.json</code> 词表匹配并合并同义词，覆盖 JD 正文与任职要求；
          比例衡量词的提及，可能受同义词遗漏、语义歧义与文案详略影响。学历与年限由正文正则提取，可能漏标或误判。
          职位上架、下架与刷新会改变快照，招聘状态以官网为准。</li>
        </ul>
        <p class="sources">
          <a href="{escape(profile['official_url'])}">{escape(profile['official_label'])}</a>
          <a href="{profile['reader_dir']}/">完整 JD 索引（本专题）</a>
        </p>
    """)

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(profile['short'])}招聘专题 · {escape(snapshot)}</title>
<meta name="description" content="{escape(profile['company'])} {escape(snapshot)} 快照：全量在招岗位的结构、技能、城市与任职要求分析。">
<style>{STYLES.read_text(encoding="utf-8")}</style>
<style>{profile['theme']}</style>
<script defer src="../assets/echarts-6.0.0/echarts.min.js"></script>
</head>
<body>
<main class="page">
<a class="back" href="../../index.html">← 招聘分析首页</a>
<a class="back" href="{profile['reader_dir']}/">完整 JD 索引 →</a>
{header}{findings}{demand}{skills}{profiles_block}{geography}{eligibility_section}{freshness}{method}
<footer class="report-footer">
  <span>{escape(profile['short'])}招聘专题 · {escape(snapshot)} 快照</span>
  <span>数据来源：{escape(profile['source_name'])} · 图表由 ECharts 渲染，离线可看</span>
</footer>
</main>
<script>{CHART_SCRIPT.read_text(encoding="utf-8")}</script>
</body>
</html>
"""


# ---------------------------------------------------------------- JD 阅读器
def build_reader(profile, items, snapshot):
    report_dir = ROOT / "reports" / snapshot
    reader_dir = report_dir / profile["reader_dir"]
    directory = reader_dir / "data"
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.glob("jd-*.json"):
        old.unlink()

    rows, bodies, skipped = [], {}, []
    seen_keys = set()
    cohort_counts = Counter()

    for cohort, record, job in items:
        title = (record.get("title") or "").strip()
        description = job["description"]
        requirements = job["requirements"]
        url = record.get("url") or ""
        post_id = str(record.get("postId") or record.get("id") or "")
        key = f"{'mk' if profile['reader_dir'].startswith('moonshot') else 'mm'}-{record.get('id') or post_id}"
        if not title or not url or not post_id:
            skipped.append((cohort, title or post_id, "缺少标题/链接/id")); continue
        if not description:
            skipped.append((cohort, title, "缺少正文")); continue
        if key in seen_keys:
            skipped.append((cohort, title, "键冲突")); continue
        seen_keys.add(key)

        cities = sorted(job["locations"])
        date_text = record.get("publishTime") or ""
        category = job["category"]
        is_constant = profile["cohort_mode"] == "constant"
        if is_constant:
            # Moka 单板块：筛选轴（第五列）= 职位性质；第四列只保留急招标记，避免与第五列重复。
            direction = record.get("commitment") or "全职"
            speciality = "急招" if job.get("priority") else ""
        else:
            # 飞书双门户：筛选轴 = 招聘类型（社招/校招）；第四列放职位性质（全职/实习/外包）与急招。
            direction = cohort
            speciality = " · ".join(
                x for x in [record.get("commitment"), "急招" if job.get("priority") else None] if x
            )
        # 详情页第三段（employment）只放学历/年限提取结果，不再回灌第四列造成重复。
        employment = " · ".join(x for x in [job["education"], job["experience"]] if x)
        public_id = record.get("code") or post_id

        part = len(rows) // SHARD_SIZE + 1
        rows.append([key, title, category, speciality, direction, cities, date_text, part, public_id])
        bodies.setdefault(part, {})[key] = [
            description, requirements, employment, profile["source_name"], url,
        ]
        cohort_counts[direction] += 1

    for part, shard in bodies.items():
        (directory / f"jd-{part:03d}.json").write_text(
            json.dumps(shard, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    by_group = " · ".join(f"{name} {count:,} 条" for name, count in cohort_counts.items())
    skip_note = f" 另跳过 {len(skipped)} 条正文不完整记录。" if skipped else ""
    (directory / "index.json").write_text(json.dumps({
        "snapshot": snapshot,
        "count": len(rows),
        "rows": rows,
        "dateLabel": "官网发布日期",
        "scopeNote": (
            f"快照日期 {snapshot} · {profile['reader_intro']} "
            f"去重发布 {len(rows):,} 条（{by_group}）。{skip_note}"
        ),
    }, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    template = READER_TEMPLATE.read_text(encoding="utf-8")
    reader_themes = {
        "moonshot": (
            '<link rel="stylesheet" href="site.css">\n'
            '<style>:root{--bg:#f7f8ff;--ink:#1b2030;--muted:#69738f;--line:#e4e8f8;'
            '--accent:#2a44d8;--tint:#eef1ff;}'
            '.hero{border-color:#c9d4ff;background:linear-gradient(140deg,#eef1ff 0%,#f8f9ff 60%,#e2e8ff 100%);}'
            ':focus-visible{outline-color:#3b5bff;}'
            '.job-card[aria-current="true"],.job-card:hover{color:#2a44d8;}</style>'
        ),
        "minimax": (
            '<link rel="stylesheet" href="site.css">\n'
            '<style>:root{--bg:#faf9ff;--ink:#201a33;--muted:#6f6790;--line:#e9e6f8;'
            '--accent:#5144e0;--tint:#f0efff;}'
            '.hero{border-color:#d3ccff;background:linear-gradient(140deg,#f0efff 0%,#faf9ff 60%,#e6e1ff 100%);}'
            ':focus-visible{outline-color:#6a5cff;}'
            '.job-card[aria-current="true"],.job-card:hover{color:#5144e0;}</style>'
        ),
    }
    theme = reader_themes["moonshot" if profile["reader_dir"].startswith("moonshot") else "minimax"]
    replacements = {
        "来源为字节跳动社招官网快照。发布日期为空表示采集源未显示该字段。分析方向是本专题归类，官网类别单独保留。":
            profile["reader_intro"],
        '<link rel="stylesheet" href="site.css">': theme,
        "字节跳动社招": profile["reader_title"],
        "__SNAPSHOT__": snapshot,
        "__JD_COUNT__": f"{len(rows):,}",
        'href="../字节岗位需求与门槛.html">岗位需求与门槛分析':
            f'href="../{profile["report_file"]}">{profile["nav_report_text"]}',
        "搜索职位、方向或职位 ID": f"搜索职位、{profile['category_label']}或职位 ID",
        "例如：推理、客户端、7719456259843475717": profile["search_placeholder"],
        '<label>职位类别<select id="category"><option value="">全部类别</option></select></label>':
            f'<label>{profile["category_label"]}<select id="category"><option value="">全部类别</option></select></label>',
        '<label>分析方向<select id="direction"><option value="">全部方向</option></select></label>':
            f'<label>{profile["direction_label"]}<select id="direction"><option value="">全部</option></select></label>',
    }
    for original, replacement in replacements.items():
        if original not in template:
            raise ValueError(f"共享模板缺少预期文本：{original[:60]}")
        template = template.replace(original, replacement)
    if "__SNAPSHOT__" in template or "__JD_COUNT__" in template:
        raise ValueError("模板占位符未完全替换")
    reader_dir.mkdir(parents=True, exist_ok=True)
    (reader_dir / "index.html").write_text(template, encoding="utf-8")
    for name in ("reader.js", "site.css"):
        (reader_dir / name).write_bytes((READER_TEMPLATE.parent / name).read_bytes())

    print(f"[{profile['short']}] 阅读器 {len(rows):,} 条 · {by_group} · {len(bodies)} 分片 · 跳过 {len(skipped)}")
    for item in skipped[:8]:
        print("  SKIP", item)
    return len(rows)


def build_one(company_key, snapshot, allow_partial):
    profile, groups, items, gate = load_company(company_key, allow_partial)
    print(f"== {profile['company']} ==")
    print(f"原始 {gate['raw_total']:,}（{dict(gate['raw_counts'])}）→ 去重 {gate['unique']:,}，"
          f"跨板重复 {gate['cross_duplicates']}，正文不完整 {gate['incomplete_body']}")
    all_jobs = [job for members in groups.values() for job in members]
    analyze(all_jobs, load_skills())

    html = build_dashboard(profile, groups, gate, snapshot)
    out = ROOT / "reports" / snapshot / profile["report_file"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"报告 → {out.relative_to(ROOT)}（{len(html.encode()) // 1024} KB）")

    build_reader(profile, items, snapshot)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("company", choices=["moonshot", "minimax", "all"])
    parser.add_argument("--date", default=SNAPSHOT_DEFAULT)
    parser.add_argument("--allow-partial", action="store_true")
    args = parser.parse_args()
    keys = ["moonshot", "minimax"] if args.company == "all" else [args.company]
    for key in keys:
        build_one(key, args.date, args.allow_partial)


if __name__ == "__main__":
    main()
