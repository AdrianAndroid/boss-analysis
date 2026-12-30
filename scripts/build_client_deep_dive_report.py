#!/usr/bin/env python3
"""客户端开发岗位多维分析（严格口径 + 大前端相邻口径）。

输入：reports/ 下 12 家已发布 JD 索引与 jd-*.json 正文分片。
输出：
  reports/2026-12-28/client-deep-dive.json
  reports/2026-12-28/客户端开发岗位多维分析.html
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATE = "2026-12-28"
OUT_DIR = ROOT / "reports" / DATE
OUT_JSON = OUT_DIR / "client-deep-dive.json"
OUT_HTML = OUT_DIR / "客户端开发岗位多维分析.html"

SOURCES = [
    ("bytedance", "字节跳动", "reports/2026-12-22/bytedance-jd/data/index.json", "social"),
    ("kuaishou", "快手", "reports/2026-12-22/kuaishou-jd/data/index.json", "mixed"),
    ("alibaba", "阿里巴巴", "reports/2026-12-25/alibaba-jd/data/index.json", "mixed"),
    ("baidu", "百度", "reports/2026-12-25/baidu-jd/data/index.json", "mixed"),
    ("xiaomi", "小米", "reports/2026-12-26/xiaomi-jd/data/index.json", "mixed"),
    ("tencent", "腾讯", "reports/2026-12-26/tencent-jd/data/index.json", "social"),
    ("netease", "网易", "reports/2026-12-26/netease-jd/data/index.json", "social"),
    ("meituan", "美团", "reports/2026-12-26/meituan-jd/data/index.json", "social"),
    ("jd", "京东", "reports/2026-12-26/jd-jd/data/index.json", "mixed"),
    ("moonshot", "月之暗面", "reports/2026-12-26/moonshot-jd/data/index.json", "mixed"),
    ("minimax", "MiniMax", "reports/2026-12-26/minimax-jd/data/index.json", "mixed"),
    ("pdd", "拼多多", "reports/2026-12-26/pdd-jd/data/index.json", "campus"),
]

# ---------- 分类词典 ----------

CLIENT_TITLE_RE = re.compile(
    r"客户端|移动端|移动开发|手机客户端|手机\s*os|app\s*开发|"
    r"android|安卓|(?<![a-z])ios(?![a-z])|"
    r"鸿蒙|harmony|arkts|"
    r"flutter|react\s*native|(?<![a-z])rn(?![a-z])|uniapp|uni-app|kmp|kotlin\s*multiplatform|"
    r"跨端|跨平台|hybrid|混合开发|"
    r"桌面端|桌面客户端|桌面开发|桌面\s*os|electron|\bqt\b|wpf|win32|"
    r"游戏客户端|unity|unreal|(?<![a-z])ue[45](?![a-z0-9])|cocos",
    re.I,
)
FRONTEND_TITLE_RE = re.compile(r"前端|大前端|web\s*前端|h5|html5", re.I)
MINIAPP_DEV_RE = re.compile(r"小程序[\s\S]*(?:开发|研发|前端|客户端)|(?:开发|研发|前端|客户端)[\s\S]*小程序", re.I)
DEV_ACTION_RE = re.compile(r"开发|研发|架构|developer|programmer", re.I)
PURE_NON_DEV_RE = re.compile(r"算法工程师|评测工程师|测评工程师|测试工程师|运维工程师", re.I)
ENG_RE = re.compile(r"开发|研发|工程师|架构师|developer|programmer|技术专家|研发专家", re.I)
NEG_RE = re.compile(
    r"产品经理|产品运营|用户运营|内容运营|商家运营|商户运营|客服|销售|商务|招聘经理|"
    r"人力资源|\bHR\b|财务|法务|市场|品牌|增长经理|运营经理|配送|手机客服|交付管理|"
    r"服务端开发|服务端研发|后端开发|后端研发|server\s*开发",
    re.I,
)

TITLE_GAME_RE = re.compile(
    r"游戏客户端|游戏.*客户端|unity|unreal|(?<![a-z])ue[45](?![a-z0-9])|cocos|游戏开发|手游|gameplay",
    re.I,
)
BLOB_GAME_RE = re.compile(
    r"unity|unreal|(?<![a-z])ue[45](?![a-z0-9])|cocos|游戏客户端|游戏开发|游戏引擎",
    re.I,
)
TITLE_HINTS = {
    "harmony": re.compile(r"鸿蒙|harmony|arkts|openharmony", re.I),
    "ios": re.compile(r"(?<![a-z])ios(?![a-z])|swift|objective-?c|(?<![a-z])objc(?![a-z])", re.I),
    "android": re.compile(r"android|安卓|kotlin", re.I),
    "desktop": re.compile(
        r"桌面|windows|win32|\bwpf\b|\bqt\b|electron|macos|linux|pc\s*客户端|pc\s*[+＋]", re.I
    ),
    "cross": re.compile(
        r"flutter|dart|react\s*native|(?<![a-z])rn(?![a-z])|uniapp|uni-app|kmp|"
        r"kotlin\s*multiplatform|跨端|跨平台|hybrid|混合开发|小程序|大前端|前端|h5",
        re.I,
    ),
}

PLATFORM_TAGS: list[tuple[str, re.Pattern[str]]] = [
    ("安卓 / Android", re.compile(r"android|安卓|kotlin|jetpack|compose|\bndk\b|\bjni\b", re.I)),
    ("iOS / Swift / OC", re.compile(r"(?<![a-z])ios(?![a-z])|swift|objective-?c|(?<![a-z])objc(?![a-z])", re.I)),
    ("鸿蒙 / HarmonyOS / ArkTS", re.compile(r"鸿蒙|harmonyos|openharmony|arkts|harmony", re.I)),
    ("桌面 / Windows / macOS / Linux", re.compile(r"桌面|windows|win32|\bwpf\b|\bqt\b|electron|macos|linux|pc\s*客户端", re.I)),
    ("跨端 / Flutter / RN / 小程序", re.compile(r"flutter|dart|react\s*native|(?<![a-z])rn(?![a-z])|uniapp|uni-app|kmp|跨端|跨平台|hybrid|小程序|大前端", re.I)),
    ("游戏引擎 / Unity / UE / Cocos", re.compile(r"unity|unreal|(?<![a-z])ue[45](?![a-z0-9])|cocos|游戏客户端|游戏开发|gameplay", re.I)),
]

SKILL_TAGS: list[tuple[str, re.Pattern[str]]] = [
    ("Java / Kotlin", re.compile(r"\bjava\b|kotlin", re.I)),
    ("Swift / Objective-C", re.compile(r"swift|objective-?c|(?<![a-z])objc(?![a-z])", re.I)),
    ("C / C++ / Rust", re.compile(r"c\+\+|c/c\+\+|rust|\bc\s*语言", re.I)),
    ("C# / .NET / WPF", re.compile(r"c#|\.net|\bwpf\b", re.I)),
    ("Dart / Flutter", re.compile(r"\bdart\b|flutter", re.I)),
    ("JavaScript / TypeScript / RN", re.compile(r"javascript|typescript|\bjs\b|\bts\b|react\s*native|(?<![a-z])rn(?![a-z])|node\.?js", re.I)),
    ("ArkTS / ArkUI", re.compile(r"arkts|arkui|鸿蒙", re.I)),
    ("NDK / JNI / Framework", re.compile(r"\bndk\b|\bjni\b|framework|android\s*框架|系统框架", re.I)),
    ("Jetpack / Compose", re.compile(r"jetpack|compose", re.I)),
    ("Unity / C# 游戏开发", re.compile(r"unity|c#|游戏开发|gameplay", re.I)),
    ("Unreal / UE4 / UE5", re.compile(r"unreal|(?<![a-z])ue[45](?![a-z0-9])", re.I)),
    ("Cocos", re.compile(r"cocos", re.I)),
    ("Qt / Electron / 桌面框架", re.compile(r"\bqt\b|electron|wpf|win32|mfc", re.I)),
    ("音视频 / 播放器 / WebRTC", re.compile(r"音视频|视频编解码|播放器|webrtc|ffmpeg|流媒体|直播|音频|音效", re.I)),
    ("图形渲染 / GPU / Metal / OpenGL", re.compile(r"图形|渲染|gpu|metal|opengl|vulkan|shader|着色器|动画|特效|相机|影像", re.I)),
    ("性能 / 稳定性 / 内存优化", re.compile(r"性能优化|性能分析|稳定性|卡顿|内存优化|内存问题|崩溃|\bcrash\b|\banr\b|启动速度|包体|功耗|发热|丢帧|耗时优化", re.I)),
    ("架构 / 组件化 / 动态化", re.compile(r"架构设计|客户端架构|系统架构|组件化|模块化|动态化|插件化|热更|跨端基建|基础架构|重构|高可用", re.I)),
    ("AI / LLM / Agent / 端智能", re.compile(
        r"大模型|大语言模型|\bllm\b|(?<![a-z])agent(?![a-z])|智能体|\baigc\b|生成式|提示词|多模态|"
        r"人工智能|(?<![a-z])ai\s*(?:应用|coding|agent|方向|能力|技术|工具)?(?![a-z])|端侧|端智能|copilot|机器学习|深度学习",
        re.I,
    )),
    ("安全 / 逆向 / 风控", re.compile(r"安全研发|客户端安全|逆向|漏洞|hook|注入|加固|混淆|风控|蓝军|加密", re.I)),
    ("测试 / 自动化 / CI/CD", re.compile(r"自动化测试|测试框架|测试开发|质量保障|质效|ci/cd|持续集成|持续交付|devops|研发效能|工具链建设", re.I)),
    ("车载 / 座舱 / 智驾", re.compile(r"汽车|车载|座舱|智驾|自动驾驶|车联网", re.I)),
]

AI_TITLE_RE = re.compile(
    r"大模型|大语言模型|\bllm\b|(?<![a-z])agent(?![a-z])|智能体|\baigc\b|生成式|提示词|多模态|"
    r"人工智能|(?<![a-z])ai(?![a-z])|端侧|端智能|copilot",
    re.I,
)

TIER1 = {"北京", "上海", "广州", "深圳"}
NEW_FIRST_TIER = {"杭州", "成都", "重庆", "武汉", "西安", "苏州", "南京", "长沙", "天津", "郑州", "东莞", "青岛", "沈阳", "宁波", "合肥"}

DOMAIN_RULES = [
    ("游戏 / 互娱", re.compile(r"游戏|unity|unreal|(?<![a-z])ue[45](?![a-z0-9])|cocos|gameplay|手游|射击|关卡|玩法", re.I)),
    ("AI / 大模型 / Agent", re.compile(r"大模型|大语言模型|\bllm\b|(?<![a-z])agent(?![a-z])|智能体|\baigc\b|生成式|多模态|人工智能|(?<![a-z])ai(?![a-z])|端智能|copilot|豆包|千问|kimi|dumate|codebuddy|workbuddy|miora|seed", re.I)),
    ("智能汽车 / 车载", re.compile(r"汽车|车载|座舱|智驾|自动驾驶|车联网", re.I)),
    ("短视频 / 直播 / 内容社交", re.compile(r"短视频|直播|音视频|视频|剪辑|剪映|capcut|醒图|汽水|音乐|小说|短剧|内容|社交|社区|资讯|相机|影像|相册|抖音|tiktok|今日头条|头条|西瓜|番茄|红果|fizzo|melolo|悟空浏览器|微信|视频号|\bqq\b|快手|浏览器", re.I)),
    ("电商 / 本地生活 / 地图", re.compile(r"电商|商城|交易|订单|支付|本地生活|生活服务|外卖|零售|商家|高德|地图|导航|物流|快递|京东", re.I)),
    ("广告 / 增长 / 营销", re.compile(r"广告|营销|增长|商业化", re.I)),
    ("云 / 企业服务 / 安全 / 办公", re.compile(r"云|火山|开发者|开放平台|基础架构|基础设施|devops|dev\s*infra|安全|风控|办公|飞书|企业|saas|crm|erp|信息系统|网盘|主机|管家", re.I)),
    ("手机 OS / IoT / 硬件 / XR", re.compile(r"澎湃|手机|移动\s*os|操作系统|\bos\b|iot|物联|硬件|设备|蓝牙|芯片|终端|xr|空间计算|framework|内核|驱动|telephony", re.I)),
    ("金融 / 企业职能", re.compile(r"金融|银行|证券|保险|财务|人力|法务", re.I)),
    ("教育 / 医疗", re.compile(r"教育|学习|医疗|健康|医院", re.I)),
]


def load_job(index_dir: Path, row: list[Any]) -> tuple[str, str, str, str, str]:
    if len(row) <= 7:
        return "", "", "", "", ""
    shard = index_dir / f"jd-{int(row[7]):03d}.json"
    if not shard.exists():
        return "", "", "", "", ""
    try:
        rec = json.loads(shard.read_text(encoding="utf-8")).get(row[0])
    except (json.JSONDecodeError, OSError, ValueError):
        return "", "", "", "", ""
    if isinstance(rec, list) and rec:
        rec = (rec + [""] * 5)[:5]
        return tuple(str(x or "") for x in rec)  # type: ignore[return-value]
    return "", "", "", "", ""


def top_pairs(counter: Counter[str], cap: int = 8) -> list[list[Any]]:
    items = counter.most_common()
    if len(items) <= cap:
        return [[k, int(v)] for k, v in items]
    head = [[k, int(v)] for k, v in items[: cap - 1]]
    tail = sum(int(v) for _, v in items[cap - 1 :])
    for pair in head:
        if pair[0] == "其他":
            pair[1] += tail
            break
    else:
        if tail:
            head.append(["其他", tail])
    return head


def ordered_pairs(counter: Counter[str], order: list[str]) -> list[list[Any]]:
    pairs = [[k, int(counter[k])] for k in order if counter.get(k)]
    extra = counter - Counter({k: counter[k] for k in order})
    if extra:
        pairs.extend(top_pairs(extra, 3))
    return pairs


def title_hits(title: str) -> set[str]:
    return {name for name, rx in TITLE_HINTS.items() if rx.search(title)}


def platform_hits(blob: str) -> set[str]:
    return {name for name, rx in PLATFORM_TAGS if rx.search(blob)}


def classify_family(title: str, category: str, blob: str) -> str:
    th = title_hits(title)
    # 标题/官网类别已明确是游戏岗时优先；正文游戏信号只用于标题泛化的客户端岗，
    # 避免 Android/iOS 岗 JD 中偶然提到游戏业务就被改分到游戏族。
    if TITLE_GAME_RE.search(title) or category in {"游戏程序", "游戏类"}:
        return "游戏客户端"

    native = [k for k in ("harmony", "ios", "android", "desktop") if k in th]
    cross_title = "cross" in th

    if cross_title and len(native) <= 1:
        return "跨端 / 大前端"
    if len(native) >= 2:
        return "多平台 / 全端"
    if len(native) == 1:
        return {
            "harmony": "鸿蒙 / HarmonyOS",
            "ios": "iOS",
            "android": "安卓 / Android",
            "desktop": "桌面 / PC 客户端",
        }[native[0]]
    if BLOB_GAME_RE.search(blob):
        return "游戏客户端"
    return "通用客户端 / 移动"


def classify_job_kind(title: str, family: str, seniority: str) -> str:
    if re.search(r"测试|质量|\bqa\b|\bqe\b", title, re.I):
        return "测试 / 质量 / 效能"
    if re.search(r"安全|逆向|漏洞|风控|蓝军", title, re.I):
        return "安全 / 逆向 / 风控"
    if family == "游戏客户端":
        return "游戏客户端研发"
    if re.search(r"音视频|视频|直播|相机|影像|图形|渲染|动画|特效|播放器|webrtc|gpu|metal|opengl|vulkan", title, re.I):
        return "音视频 / 图形 / 相机"
    if re.search(r"内核|驱动|framework|系统|性能|稳定性|内存|编译|架构师|架构设计|客户端架构|系统架构|基础架构|架构方向|引擎开发|引擎研发|游戏引擎|渲染引擎|sdk|网络|中台|中间件", title, re.I):
        return "架构 / 性能 / 系统 / 引擎"
    if re.search(r"跨端|跨平台|flutter|react\s*native|(?<![a-z])rn(?![a-z])|uniapp|小程序|前端|全栈|动态化|hybrid|electron|kmp", title, re.I):
        return "跨端 / 前端 / 全栈"
    if seniority.startswith("管理"):
        return "管理 / 技术负责人"
    return "业务 / App 功能研发"


def classify_seniority(title: str) -> str:
    if "实习" in title:
        return "实习"
    if re.search(r"校招|应届|毕业生|新星引力", title):
        return "校招 / 应届"
    if re.search(r"架构师|架构专家", title):
        return "架构师"
    if re.search(r"专家|科学家|研究员", title):
        return "专家 / 研究员"
    if re.search(r"负责人|总监|主管|技术经理|团队经理|leader", title, re.I):
        return "管理 / 负责人"
    if "资深" in title:
        return "资深"
    if "高级" in title:
        return "高级"
    if "中级" in title:
        return "中级"
    if re.search(r"初级|助理", title):
        return "初级 / 助理"
    return "未分级工程师"


def classify_recruit(title: str, cohort: str, meta: str, source_kind: str, url: str) -> str:
    text = " ".join([title, cohort, meta, url])
    if "实习" in text:
        return "实习"
    if re.search(r"校招|应届|毕业生|新星引力", text):
        return "校招 / 应届"
    if source_kind == "campus":
        return "校招 / 应届"
    if re.search(r"社招|正式|全职|experienced", text, re.I) or source_kind == "social":
        return "社招 / 正式"
    return "未显式标注"


def classify_degree(req_meta: str) -> str:
    if re.search(r"学历不限|专业不限", req_meta):
        return "学历不限"
    if re.search(r"大专|专科", req_meta):
        return "大专"
    if re.search(r"本科|学士", req_meta):
        return "本科"
    if re.search(r"硕士|研究生", req_meta):
        return "硕士"
    if re.search(r"博士", req_meta):
        return "博士"
    return "未注明"


def classify_experience(req_meta: str, title: str, recruit: str) -> str:
    if recruit == "实习" or "实习" in title:
        return "实习"
    if recruit == "校招 / 应届" or re.search(r"应届|经验不限|无经验", req_meta):
        return "应届 / 经验不限"
    years: int | None = None
    m = re.search(r"(\d+)\s*[-~—至]\s*(\d+)\s*年", req_meta)
    if m:
        years = int(m.group(1))
    else:
        m = re.search(r"(?:至少|最低|满)?\s*(\d+)\s*年(?:及以上|以上|\+)?", req_meta)
        if m:
            years = int(m.group(1))
    if years is None:
        return "未注明"
    if years < 1:
        return "1 年以内"
    if years < 3:
        return "1-3 年"
    if years < 5:
        return "3-5 年"
    if years < 10:
        return "5-10 年"
    return "10 年以上"


def classify_domain(title: str, cohort: str, family: str) -> str:
    text = f"{title}\n{cohort}"
    if family == "游戏客户端":
        return "游戏 / 互娱"
    for name, rx in DOMAIN_RULES:
        if rx.search(text):
            return name
    return "通用平台 / 其他"


def city_tier(city: str) -> str:
    if city in TIER1:
        return "一线城市"
    if city in NEW_FIRST_TIER:
        return "新一线 / 强二线"
    if re.search(r"奥克兰|悉尼|旧金山|新加坡|海外", city):
        return "海外"
    return "其他城市"


def collect() -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    wide_n = 0
    total_jd = 0

    for source_key, company, rel, source_kind in SOURCES:
        index_path = ROOT / rel
        index_dir = index_path.parent
        data = json.loads(index_path.read_text(encoding="utf-8"))
        for row in data.get("rows", []):
            total_jd += 1
            title = str(row[1] or "") if len(row) > 1 else ""
            category = str(row[2] or "未分类").strip() if len(row) > 2 else "未分类"
            cohort = str(row[4] or "").strip() if len(row) > 4 else ""
            cities_raw = row[5] if len(row) > 5 and isinstance(row[5], list) else []
            date_value = str(row[6] or "") if len(row) > 6 else ""
            desc, req, meta, _source_label, url = load_job(index_dir, row)

            has_client_signal = bool(CLIENT_TITLE_RE.search(title) or MINIAPP_DEV_RE.search(title))
            is_pure_non_dev = bool(PURE_NON_DEV_RE.search(title)) and not re.search(r"测试开发|开发测试", title)
            is_core = has_client_signal and bool(ENG_RE.search(title)) and not NEG_RE.search(title) and not is_pure_non_dev
            is_frontend = bool(FRONTEND_TITLE_RE.search(title)) and bool(ENG_RE.search(title)) and not NEG_RE.search(title) and not is_pure_non_dev
            if is_core or is_frontend:
                wide_n += 1
            if not is_core:
                continue

            req_meta = "\n".join([req, meta])
            blob = "\n".join([title, desc, req, meta])
            cities = []
            for city in cities_raw:
                city = str(city or "").strip()
                if city.endswith("市") and len(city) > 2:
                    city = city[:-1]
                if city:
                    cities.append(city)

            family = classify_family(title, category, blob)
            seniority = classify_seniority(title)
            recruit = classify_recruit(title, cohort, meta, source_kind, url)
            degree = classify_degree(req_meta)
            experience = classify_experience(req_meta, title, recruit)
            domain = classify_domain(title, cohort, family)
            job_kind = classify_job_kind(title, family, seniority)
            is_ai = bool(AI_TITLE_RE.search(title))

            platform_set = {name for name, rx in PLATFORM_TAGS if rx.search(blob)}
            skill_set = {name for name, rx in SKILL_TAGS if rx.search(blob)}

            rows.append({
                "company": company,
                "sourceKey": source_key,
                "title": title,
                "category": category,
                "cohort": cohort,
                "cities": cities,
                "date": date_value,
                "url": url,
                "family": family,
                "kind": job_kind,
                "seniority": seniority,
                "recruit": recruit,
                "degree": degree,
                "experience": experience,
                "domain": domain,
                "ai": is_ai,
                "platforms": sorted(platform_set),
                "skills": sorted(skill_set),
            })

    # 聚合
    family_c = Counter(r["family"] for r in rows)
    kind_c = Counter(r["kind"] for r in rows)
    company_c = Counter(r["company"] for r in rows)
    city_c = Counter(c for r in rows for c in r["cities"])
    tier_c = Counter(city_tier(c) for r in rows for c in r["cities"])
    recruit_c = Counter(r["recruit"] for r in rows)
    seniority_c = Counter(r["seniority"] for r in rows)
    degree_c = Counter(r["degree"] for r in rows)
    exp_c = Counter(r["experience"] for r in rows)
    category_c = Counter(r["category"] for r in rows)
    domain_c = Counter(r["domain"] for r in rows)
    platform_c = Counter(p for r in rows for p in r["platforms"])
    skill_c = Counter(s for r in rows for s in r["skills"])
    ai_c = Counter("AI / 大模型 / Agent 交叉岗" if r["ai"] else "普通客户端岗" for r in rows)

    family_ai = defaultdict(int)
    family_companies = defaultdict(Counter)
    company_family: dict[str, Counter[str]] = defaultdict(Counter)
    city_family: dict[str, Counter[str]] = defaultdict(Counter)
    for r in rows:
        if r["ai"]:
            family_ai[r["family"]] += 1
        family_companies[r["family"]][r["company"]] += 1
        company_family[r["company"]][r["family"]] += 1
        for c in r["cities"]:
            city_family[c][r["family"]] += 1

    family_order = [k for k, _ in family_c.most_common()]
    family_table = []
    for name in family_order:
        examples = [r["title"] for r in rows if r["family"] == name][:3]
        family_table.append({
            "name": name,
            "jobs": family_c[name],
            "share": round(family_c[name] / len(rows) * 100, 1),
            "ai": family_ai[name],
            "topCompanies": "、".join(f"{c} {n}" for c, n in family_companies[name].most_common(3)),
            "examples": examples,
        })

    platform_table = []
    for name, n in platform_c.most_common():
        platform_table.append({
            "name": name,
            "jobs": n,
            "penetration": round(n / len(rows) * 100, 1),
            "mentionShare": round(n / sum(platform_c.values()) * 100, 1),
        })
    skill_table = [
        {"name": name, "jobs": n, "penetration": round(n / len(rows) * 100, 1)}
        for name, n in skill_c.most_common(14)
    ]

    matrix_families = family_order
    matrix_companies = [c for c, _ in company_c.most_common()]
    company_matrix = {
        "families": matrix_families,
        "rows": [
            {"company": c, "total": company_c[c], "values": [company_family[c].get(f, 0) for f in matrix_families]}
            for c in matrix_companies
        ],
    }
    city_table = []
    for city, n in city_c.most_common(12):
        top = city_family[city].most_common(3)
        city_table.append({"city": city, "jobs": n, "topFamilies": "、".join(f"{k} {v}" for k, v in top)})

    examples: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        if len(examples[r["family"]]) < 6 and r["url"]:
            examples[r["family"]].append({
                "company": r["company"], "title": r["title"], "city": "/".join(r["cities"][:2]),
                "url": r["url"], "ai": r["ai"],
            })

    ai_examples = [
        {
            "company": r["company"], "title": r["title"], "family": r["family"],
            "kind": r["kind"], "city": "/".join(r["cities"][:2]), "url": r["url"],
        }
        for r in rows if r["ai"] and r["url"]
    ]

    charts = {
        "family": top_pairs(family_c, 8),
        "kind": top_pairs(kind_c, 8),
        "company": top_pairs(company_c, 8),
        "city": top_pairs(city_c, 8),
        "tier": ordered_pairs(tier_c, ["一线城市", "新一线 / 强二线", "其他城市", "海外"]),
        "recruit": ordered_pairs(recruit_c, ["社招 / 正式", "校招 / 应届", "实习", "未显式标注"]),
        "seniority": ordered_pairs(seniority_c, ["初级 / 助理", "中级", "高级", "资深", "专家 / 研究员", "架构师", "管理 / 负责人", "实习", "校招 / 应届", "未分级工程师"]),
        "degree": ordered_pairs(degree_c, ["大专", "本科", "硕士", "博士", "学历不限", "未注明"]),
        "experience": ordered_pairs(exp_c, ["实习", "应届 / 经验不限", "1 年以内", "1-3 年", "3-5 年", "5-10 年", "10 年以上", "未注明"]),
        "category": top_pairs(category_c, 8),
        "domain": top_pairs(domain_c, 8),
        "ai": ordered_pairs(ai_c, ["AI / 大模型 / Agent 交叉岗", "普通客户端岗"]),
        "platform": top_pairs(platform_c, 8),
        "skill": top_pairs(skill_c, 8),
    }

    payload = {
        "generated": DATE,
        "totalJd": total_jd,
        "strictN": len(rows),
        "wideN": wide_n,
        "frontendAdjacentN": max(0, wide_n - len(rows)),
        "multiCityAssignments": sum(city_c.values()),
        "platformMentionTotal": sum(platform_c.values()),
        "aiN": ai_c["AI / 大模型 / Agent 交叉岗"],
        "charts": charts,
        "tables": {
            "family": family_table,
            "platform": platform_table,
            "skill": skill_table,
            "companyMatrix": company_matrix,
            "city": city_table,
        },
        "examples": dict(examples),
        "aiExamples": ai_examples,
        "records": rows,
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    OUT_HTML.write_text(render_html(payload), encoding="utf-8")

    print(f"核心客户端岗 {len(rows)} · 大客户端/前端相邻宽口径 {wide_n} · AI {payload['aiN']}")
    print("岗位族:", family_c.most_common())
    print("职能类别:", kind_c.most_common())
    print("公司:", company_c.most_common())
    print("城市:", city_c.most_common(10))
    print("学历:", degree_c.most_common(), "经验:", exp_c.most_common())
    print("JSON →", OUT_JSON.relative_to(ROOT))
    print("HTML →", OUT_HTML.relative_to(ROOT), f"({OUT_HTML.stat().st_size // 1024} KB)")
    return payload


def render_html(payload: dict[str, Any]) -> str:
    data_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return TEMPLATE.replace("__DATA_JSON__", data_json)


TEMPLATE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>客户端开发岗位多维分析 · 2026-12-29</title>
<script defer src="../assets/echarts-6.0.0/echarts.min.js"></script>
<style>
:root{
  color-scheme:light;
  --page:#f7f8fa; --surface:#ffffff; --surface-2:#f2f5fb; --ink:#191919; --soft:#3d4652; --muted:#666666;
  --line:#e4e7ec; --line-strong:#cfd6e0; --accent:#257de0; --accent-soft:#e8f1fe;
  --shadow:0 1px 2px rgba(16,24,40,.05),0 18px 42px -30px rgba(16,24,40,.35);
}
:root[data-theme="dark"]{
  color-scheme:dark;
  --page:#0b0b0b; --surface:#191919; --surface-2:#20242b; --ink:#efefef; --soft:#c8cdd5; --muted:#9c9c9c;
  --line:#303030; --line-strong:#474747; --accent:#338ced; --accent-soft:#17314f;
  --shadow:0 1px 2px rgba(0,0,0,.25),0 22px 48px -30px rgba(0,0,0,.8);
}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:radial-gradient(980px 460px at 92% -10%,color-mix(in srgb,var(--accent) 16%,transparent),transparent 70%),var(--page);color:var(--ink);font-family:system-ui,-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.65;font-size:15px}
.wrap{max-width:1280px;margin:0 auto;padding:22px 24px 72px}
a{color:var(--accent)}
.back{display:inline-flex;align-items:center;gap:6px;color:var(--accent);text-decoration:none;font-weight:650;font-size:.92rem}
.top-actions{display:flex;justify-content:space-between;gap:12px;align-items:center}
.theme-btn{border:1px solid var(--line-strong);background:var(--surface);color:var(--ink);border-radius:999px;padding:7px 14px;font-size:13px;cursor:pointer;box-shadow:var(--shadow)}
.theme-btn:hover{border-color:var(--accent);color:var(--accent)}
.hero{margin-top:14px;border:1px solid color-mix(in srgb,var(--accent) 28%,var(--line));background:linear-gradient(135deg,#10213d 0%,#1d4e91 54%,#257de0 100%);color:#f4f8ff;border-radius:28px;padding:clamp(28px,4vw,48px);box-shadow:0 30px 70px -42px rgba(20,55,130,.9)}
.hero .eyebrow{display:inline-flex;gap:8px;align-items:center;font-size:13px;color:#dceaff;background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.2);padding:5px 13px;border-radius:999px}
.hero .eyebrow::before{content:"";width:7px;height:7px;border-radius:50%;background:#8fb9ff}
.hero h1{margin:16px 0 10px;font-size:clamp(27px,4.2vw,46px);line-height:1.14;letter-spacing:-.025em;font-weight:850}
.hero p{margin:0;max-width:92ch;color:#dce8ff;font-size:15.5px}
.hero p strong{color:#fff}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-top:26px}
.kpi{background:rgba(255,255,255,.09);border:1px solid rgba(255,255,255,.16);border-radius:16px;padding:16px 18px;backdrop-filter:blur(6px)}
.kpi strong{display:block;font-size:clamp(23px,3vw,35px);line-height:1.1;font-variant-numeric:tabular-nums;letter-spacing:-.02em}
.kpi span{display:block;margin-top:7px;font-size:12.5px;color:#d8e5ff}
nav.toc{display:flex;flex-wrap:wrap;gap:8px;margin:18px 0 0}
nav.toc a{font-size:12.5px;text-decoration:none;color:var(--soft);background:var(--surface);border:1px solid var(--line);padding:6px 11px;border-radius:999px}
nav.toc a:hover{color:var(--accent);border-color:var(--accent)}
section{scroll-margin-top:18px}
h2.sec{margin:40px 0 6px;font-size:clamp(21px,2.4vw,28px);letter-spacing:-.015em}
.sec-sub{margin:0 0 18px;color:var(--muted);font-size:.92rem;max-width:96ch}
.findings{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}
.finding{background:var(--surface);border:1px solid var(--line);border-top:4px solid var(--accent);border-radius:17px;padding:17px 18px;box-shadow:var(--shadow)}
.finding:nth-child(2){border-top-color:#f47230}.finding:nth-child(3){border-top-color:#00b894}.finding:nth-child(4){border-top-color:#6a4ce2}
.finding h3{margin:0 0 7px;font-size:15px}
.finding p{margin:0;color:var(--soft);font-size:13.3px}
.finding b.big{display:block;color:var(--accent);font-size:1.42rem;line-height:1.15;margin-bottom:6px;font-variant-numeric:tabular-nums}
.finding:nth-child(2) b.big{color:#f47230}.finding:nth-child(3) b.big{color:#00a888}.finding:nth-child(4) b.big{color:#6a4ce2}
.grid{display:grid;gap:16px}.g2{grid-template-columns:repeat(2,minmax(0,1fr))}.g3{grid-template-columns:repeat(3,minmax(0,1fr))}.g4{grid-template-columns:repeat(4,minmax(0,1fr))}
.card{background:var(--surface);border:1px solid var(--line);border-radius:19px;padding:18px 20px;box-shadow:var(--shadow);min-width:0}
.card h3{margin:0 0 4px;font-size:15.5px;display:flex;align-items:center;gap:8px}
.card .cap{margin:0 0 8px;color:var(--muted);font-size:12.3px}
.chart{width:100%;height:350px}
.chart.tall{height:380px}
.table-wrap{overflow:auto;max-height:620px;border:1px solid var(--line);border-radius:15px;background:var(--surface);box-shadow:var(--shadow);margin:8px 0 18px}
table{width:100%;border-collapse:collapse;font-size:13.2px}
thead th{position:sticky;top:0;z-index:2;background:var(--surface-2);color:var(--ink);text-align:left;font-size:12.3px;letter-spacing:.01em;padding:11px 13px;border-bottom:1px solid var(--line-strong);white-space:nowrap}
tbody td{padding:10px 13px;border-bottom:1px solid var(--line);vertical-align:top}
tbody tr:nth-child(even){background:color-mix(in srgb,var(--surface-2) 55%,var(--surface))}
tbody tr:hover{background:var(--accent-soft)}
tbody tr:last-child td{border-bottom:0}
.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.strong{font-weight:700;white-space:nowrap}
.muted{color:var(--muted)}.small{font-size:12px}
.tag{display:inline-flex;align-items:center;border-radius:999px;padding:2px 8px;font-size:11.5px;font-weight:700;background:var(--surface-2);border:1px solid var(--line);color:var(--soft);white-space:nowrap}
.tag.ai{color:#fff;background:linear-gradient(90deg,#257de0,#00a888);border-color:transparent}
.job-link{color:var(--ink);text-decoration:none;font-weight:650}
.job-link:hover{color:var(--accent);text-decoration:underline}
.example-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
.example-card ul{list-style:none;margin:8px 0 0;padding:0}
.example-card li{padding:9px 0;border-bottom:1px dashed var(--line);font-size:13px}
.example-card li:last-child{border-bottom:0}
.example-card .meta{color:var(--muted);font-size:12px}
.filters{display:grid;grid-template-columns:1.6fr .8fr .8fr auto;gap:10px;align-items:center;margin:8px 0 14px}
.filters input,.filters select{width:100%;border:1px solid var(--line-strong);background:var(--surface);color:var(--ink);border-radius:11px;padding:10px 12px;font:inherit;font-size:13.5px}
.check{display:inline-flex;gap:7px;align-items:center;color:var(--soft);font-size:13.5px;white-space:nowrap}
.record-count{color:var(--muted);font-size:13px;margin:0 0 8px}
.note{border-left:4px solid var(--accent);background:var(--accent-soft);border-radius:0 14px 14px 0;padding:13px 16px;color:var(--soft);font-size:13.3px;margin:14px 0}
.warn{border-left-color:#f2a600;background:color-mix(in srgb,#f2a600 13%,var(--surface))}
footer{margin-top:38px;padding-top:18px;border-top:1px solid var(--line);color:var(--muted);font-size:12.5px;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
@media(max-width:1050px){.g3,.g4,.findings,.kpis{grid-template-columns:repeat(2,1fr)}.example-grid{grid-template-columns:1fr}.filters{grid-template-columns:1fr 1fr}}
@media(max-width:680px){.wrap{padding:16px 14px 50px}.g2,.g3,.g4,.findings,.kpis{grid-template-columns:1fr}.chart{height:300px}.filters{grid-template-columns:1fr}.hero{border-radius:20px}table{font-size:12.5px}}
</style>
</head>
<body>
<div class="wrap">
  <div class="top-actions">
    <a class="back" href="../../index.html">← 返回招聘分析首页</a>
    <button class="theme-btn" id="theme-toggle" type="button">切换深色</button>
  </div>

  <header class="hero">
    <span class="eyebrow">客户端开发岗位多维拆解 · 12 家大厂公开 JD · 2026-12-28 快照</span>
    <h1>客户端开发不是只有 Android：岗位族、平台、门槛、城市与 AI 交叉全景</h1>
    <p id="hero-text">正在计算…</p>
    <div class="kpis">
      <div class="kpi"><strong id="kpi-strict">–</strong><span>严格客户端研发岗</span></div>
      <div class="kpi"><strong id="kpi-wide">–</strong><span>含纯 Web/大前端的相邻宽口径</span></div>
      <div class="kpi"><strong id="kpi-ai">–</strong><span>标题即 AI / Agent / 端智能方向</span></div>
      <div class="kpi"><strong id="kpi-city">–</strong><span>岗位-城市计数（多城市重复计）</span></div>
    </div>
    <nav class="toc">
      <a href="#positions">岗位/类别</a><a href="#platform">平台/技能</a><a href="#company-city">公司/城市</a>
      <a href="#threshold">门槛/批次</a><a href="#examples">代表岗位</a><a href="#all-jobs">全量明细</a><a href="#method">口径</a>
    </nav>
  </header>

  <section>
    <h2 class="sec">核心判断</h2>
    <p class="sec-sub">所有数字均由 30,768 条已发布 JD 索引与正文分片复算；饼图只展示可互斥分桶的主维度，多标签维度明确标注为提及构成。</p>
    <div class="findings" id="findings"></div>
  </section>

  <section id="positions">
    <h2 class="sec">一、到底是哪些岗位：岗位族与职能类别</h2>
    <p class="sec-sub">岗位族按标题平台信号、官网类别和 JD 正文强信号做排他归类；职能类别按“做什么技术工作”二次归类。</p>
    <div class="grid g2">
      <div class="card"><h3>客户端岗位族分布</h3><p class="cap">排他口径；每岗只进入一个主族</p><div class="chart" data-pie="family"></div></div>
      <div class="card"><h3>职能类别分布</h3><p class="cap">业务研发、游戏、架构性能、安全、测试等</p><div class="chart" data-pie="kind"></div></div>
      <div class="card"><h3>官网职位大类</h3><p class="cap">各招聘官网原始 category 字段合并尾部</p><div class="chart" data-pie="category"></div></div>
      <div class="card"><h3>职级 / 资历分布</h3><p class="cap">仅按标题中的高级、资深、专家、架构师等识别</p><div class="chart" data-pie="seniority"></div></div>
    </div>
    <div class="table-wrap"><table id="family-table"></table></div>
  </section>

  <section id="platform">
    <h2 class="sec">二、平台生态与技能要求</h2>
    <p class="sec-sub">平台与技能是多标签：一个 JD 可同时提到 Android、iOS、鸿蒙、音视频和 AI。饼图展示“标签提及次数”的构成，渗透率请看下表。</p>
    <div class="grid g2">
      <div class="card"><h3>平台生态标签提及构成</h3><p class="cap">标题 + JD 正文多标签；不是排他岗位数</p><div class="chart" data-pie="platform"></div></div>
      <div class="card"><h3>技能簇标签提及构成</h3><p class="cap">语言、框架、引擎、专项能力多标签</p><div class="chart tall" data-pie="skill"></div></div>
      <div class="card"><h3>客户端 × AI 交叉岗占比</h3><p class="cap">仅统计标题明确写 AI / 大模型 / Agent / 端智能的岗位</p><div class="chart" data-pie="ai"></div></div>
      <div class="card"><h3>业务场景分布</h3><p class="cap">按标题、部门字段与岗位族识别；游戏优先归游戏</p><div class="chart" data-pie="domain"></div></div>
    </div>
    <h3 style="margin:22px 0 8px;font-size:17px">平台渗透率表</h3>
    <div class="table-wrap"><table id="platform-table"></table></div>
    <h3 style="margin:22px 0 8px;font-size:17px">高频技能标签 TOP 14</h3>
    <div class="table-wrap"><table id="skill-table"></table></div>
  </section>

  <section id="company-city">
    <h2 class="sec">三、公司与城市：需求在哪里</h2>
    <p class="sec-sub">公司按岗位归属排他计数；城市按 JD 列出的工作地计数，同一岗位若有北京/上海/深圳会在三个城市各计一次。</p>
    <div class="grid g3">
      <div class="card"><h3>公司分布</h3><p class="cap">严格客户端岗位数</p><div class="chart" data-pie="company"></div></div>
      <div class="card"><h3>城市分布 TOP</h3><p class="cap">多城市岗位会重复计数</p><div class="chart" data-pie="city"></div></div>
      <div class="card"><h3>城市能级分布</h3><p class="cap">按岗位-城市计数</p><div class="chart" data-pie="tier"></div></div>
    </div>
    <h3 style="margin:22px 0 8px;font-size:17px">公司 × 岗位族矩阵</h3>
    <div class="table-wrap"><table id="matrix-table"></table></div>
    <h3 style="margin:22px 0 8px;font-size:17px">重点城市与主要岗位族</h3>
    <div class="table-wrap"><table id="city-table"></table></div>
  </section>

  <section id="threshold">
    <h2 class="sec">四、招聘批次、学历与经验门槛</h2>
    <p class="sec-sub">学历和经验从 JD 要求段及部分官网返回的“本科 · 3年以上”元数据解析；腾讯公开正文中要求段缺失，因此“未注明”主要来自该来源。</p>
    <div class="grid g3">
      <div class="card"><h3>招聘批次 / 用工类型</h3><p class="cap">优先识别实习、校招/应届；来源频道辅助判断社招</p><div class="chart" data-pie="recruit"></div></div>
      <div class="card"><h3>学历门槛</h3><p class="cap">取 JD 中最低明确学历；“本科及以上”归本科</p><div class="chart" data-pie="degree"></div></div>
      <div class="card"><h3>经验门槛</h3><p class="cap">取年限区间下限；无明确年限归未注明</p><div class="chart" data-pie="experience"></div></div>
    </div>
    <div class="note warn"><strong>薪资口径说明：</strong>12 家公司官网公开 JD 分片未返回可统一复算的薪资字段，因此本报告不编造薪资饼图；若需要薪资维度，应另接 BOSS 直聘列表/详情数据并与官网 JD 按公司+标题+城市匹配。</div>
  </section>

  <section id="examples">
    <h2 class="sec">五、代表岗位：每个岗位族在招什么</h2>
    <p class="sec-sub">以下为各岗位族抽样的真实公开 JD，点击岗位标题可直达原始页面。</p>
    <div class="example-grid" id="example-cards"></div>
    <h3 style="margin:24px 0 8px;font-size:17px">客户端 × AI 代表岗位</h3>
    <div class="table-wrap"><table id="ai-table"></table></div>
  </section>

  <section id="all-jobs">
    <h2 class="sec">六、全量岗位明细筛选</h2>
    <p class="sec-sub">嵌入本次严格口径识别出的全部岗位；可按关键词、公司、岗位族筛选，也可只看 AI 交叉岗。</p>
    <div class="filters">
      <input id="f-q" type="search" placeholder="搜索岗位名 / 城市 / 部门关键词，如：Android、鸿蒙、游戏、性能、北京">
      <select id="f-company"></select>
      <select id="f-family"></select>
      <label class="check"><input id="f-ai" type="checkbox">仅 AI 交叉岗</label>
    </div>
    <p class="record-count" id="record-count"></p>
    <div class="table-wrap" style="max-height:720px"><table id="record-table"></table></div>
  </section>

  <section id="method">
    <h2 class="sec">七、口径、误差与使用建议</h2>
    <div class="grid g2">
      <div class="card">
        <h3>纳入与排除</h3>
        <p class="small muted" style="margin:6px 0 0">严格口径要求标题同时命中客户端/移动/桌面/游戏引擎/跨端等名词与研发词；排除产品、运营、客服、销售、纯服务端/后端。纯 Web 前端、H5、普通大前端单列为相邻宽口径，不与原生客户端混算。仅标题出现“Linux 内核/服务器”但没有客户端/桌面/终端语境的岗位不纳入。</p>
      </div>
      <div class="card">
        <h3>多标签与计数</h3>
        <p class="small muted" style="margin:6px 0 0">岗位族、公司、职级、学历、经验为单岗单值；平台、技能、城市为多标签。城市饼图的合计会大于岗位数；平台/技能饼图的百分比是标签提及构成，不等同于岗位渗透率，渗透率以表格为准。</p>
      </div>
      <div class="card">
        <h3>已知数据缺口</h3>
        <p class="small muted" style="margin:6px 0 0">腾讯 JD 分片的要求段多为空，导致学历/经验“未注明”偏高；不同公司招聘批次字段不统一，社招部分依赖来源频道与 URL 推断。发布日期包含长青岗位，不能直接等同于最新发布时间。</p>
      </div>
      <div class="card">
        <h3>怎么用结论</h3>
        <p class="small muted" style="margin:6px 0 0">求职/转岗优先看“岗位族 × 城市 × 技能表”：Android/游戏/通用客户端提供基本盘，iOS 与鸿蒙在标题口径下更分散但正文中常以多端双修出现；AI 交叉岗数量不大但代表客户端架构、端智能、AI 应用与 Agent 工具链的新需求。</p>
      </div>
    </div>
    <div class="note">复算脚本：<code>scripts/build_client_deep_dive_report.py</code>；结构化结果：<code>reports/2026-12-28/client-deep-dive.json</code>。上一版《客户端招聘需求-鸿蒙iOS安卓桌面.html》保留为快速概览，本页为修正口径后的扩展多维版。</div>
  </section>

  <footer><span>客户端开发岗位多维分析 · 12 来源 · 30,768 JD · ECharts 离线渲染</span><span>生成日期：2026-12-29</span></footer>
</div>

<script id="report-data" type="application/json">__DATA_JSON__</script>
<script>
(function(){
  "use strict";
  const D = JSON.parse(document.getElementById('report-data').textContent);
  const LIGHT = ['#257de0','#f47230','#00b894','#f2a600','#ee7fac','#008a17','#6a4ce2','#ec4647'];
  const DARK  = ['#338ced','#e76624','#00a888','#d28e05','#e24d8b','#0aac23','#9887ef','#eb6263'];
  const chartInstances = [];

  function themeMode(){
    const saved = localStorage.getItem('client-report-theme');
    if(saved === 'light' || saved === 'dark') return saved;
    return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }
  function palette(){ return themeMode() === 'dark' ? DARK : LIGHT; }
  function cssVar(name){ return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
  function esc(s){
    return String(s ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  }
  function pct(part, total){ return total ? (part / total * 100).toFixed(1) + '%' : '0%'; }

  function normalizePieData(data){
    return (data || []).map(x => Array.isArray(x) ? {name: x[0], value: x[1]} : x);
  }
  function pieOption(data, multi){
    const pieData = normalizePieData(data);
    const text = cssVar('--ink') || '#191919';
    const muted = cssVar('--muted') || '#666';
    const line = cssVar('--surface') || '#fff';
    return {
      color: palette(),
      tooltip: {
        trigger: 'item',
        backgroundColor: cssVar('--surface') || '#fff',
        borderColor: cssVar('--line') || '#e4e7ec',
        textStyle: {color: text, fontSize: 12},
        formatter: function(p){
          const suffix = multi ? ' 次标签提及 · ' : ' 岗 · ';
          return '<b>' + esc(p.name) + '</b><br>' + p.value.toLocaleString() + suffix + p.percent.toFixed(1) + '%';
        }
      },
      legend: {type:'plain', bottom: 0, width: '94%', icon:'circle', itemWidth: 8, itemHeight: 8, itemGap: 9,
        textStyle: {color: muted, fontSize: 10.5}},
      series: [{
        type: 'pie', radius: ['43%','69%'], center: ['50%','44%'],
        avoidLabelOverlap: true,
        itemStyle: {borderColor: line, borderWidth: 2, borderRadius: 5},
        label: {color: text, fontSize: 11, formatter: p => p.percent >= 5 ? p.percent.toFixed(0) + '%' : ''},
        labelLine: {length: 10, length2: 8, lineStyle: {color: cssVar('--line-strong') || '#ccc'}},
        emphasis: {scale: true, scaleSize: 5, label: {show: true, fontWeight: 700, formatter: '{b}\n{d}%'}},
        data: pieData
      }]
    };
  }

  function renderCharts(){
    chartInstances.forEach(c => c.dispose());
    chartInstances.length = 0;
    document.querySelectorAll('[data-pie]').forEach(el => {
      const key = el.getAttribute('data-pie');
      const data = D.charts[key] || [];
      if(!window.echarts) { el.textContent = '图表库未加载'; return; }
      const c = echarts.init(el, null, {renderer:'svg'});
      c.setOption(pieOption(data, key === 'platform' || key === 'skill'));
      chartInstances.push(c);
    });
  }

  function fillHero(){
    document.getElementById('kpi-strict').textContent = D.strictN;
    document.getElementById('kpi-wide').textContent = D.wideN;
    document.getElementById('kpi-ai').textContent = D.aiN;
    document.getElementById('kpi-city').textContent = D.multiCityAssignments;
    const topF = D.charts.family[0], topC = D.charts.company[0], topCity = D.charts.city[0];
    const top3Families = D.charts.family.slice(0,3).map(x => x[0] + ' ' + x[1]).join('、');
    document.getElementById('hero-text').innerHTML =
      '本次从 <strong>' + D.totalJd.toLocaleString() + '</strong> 条 JD 中识别出 <strong>' + D.strictN +
      '</strong> 个严格客户端研发岗；若把纯 Web 前端/大前端作为相邻池，宽口径为 <strong>' + D.wideN +
      '</strong> 个。岗位族前三为 <strong>' + esc(top3Families) + '</strong>；公司集中在 <strong>' + esc(topC[0]) +
      '（' + topC[1] + '）</strong>，工作地最多为 <strong>' + esc(topCity[0]) + '（' + topCity[1] + ' 次）</strong>。';

    const findings = [
      ['岗位结构', '三类基本盘', '通用/业务客户端、Android、游戏客户端构成最大池子；iOS、鸿蒙大量以 Android/iOS/鸿蒙多端双修或正文技能出现，单看标题会低估。'],
      ['平台信号', D.platformMentionTotal + ' 个平台标签', '平台/技能为多标签：Android、iOS、游戏引擎、桌面与跨端常常同时出现在同一 JD；鸿蒙绝对量小，但在多端岗位中是明确增量技能。'],
      ['公司城市', topC[0] + ' / ' + topCity[0], '字节岗位覆盖移动 OS、AI 应用、游戏、桌面 OS 与安全；腾讯和网易贡献大量游戏客户端；北京、深圳、上海、杭州合计占绝大多数。'],
      ['AI 交叉', D.aiN + ' 个标题级 AI 岗', 'AI 不是替代客户端，而是改写需求：AI Agent 客户端、端智能、AI Coding 工具、桌面 Agent Sandbox、游戏 AIGC 与多端 AI 应用都在招。']
    ];
    document.getElementById('findings').innerHTML = findings.map((f,i) =>
      '<div class="finding"><b class="big">' + esc(f[1]) + '</b><h3>' + esc(f[0]) + '</h3><p>' + esc(f[2]) + '</p></div>'
    ).join('');
  }

  function renderFamilyTable(){
    const rows = D.tables.family;
    document.getElementById('family-table').innerHTML =
      '<thead><tr><th>岗位族</th><th class="num">岗位数</th><th class="num">占比</th><th class="num">AI 岗</th><th>主要公司</th><th>代表岗位名</th></tr></thead><tbody>' +
      rows.map(r => '<tr><td class="strong">' + esc(r.name) + '</td><td class="num"><b>' + r.jobs + '</b></td><td class="num">' + r.share + '%</td><td class="num">' + r.ai + '</td><td>' + esc(r.topCompanies) + '</td><td class="muted small">' + r.examples.map(esc).join('<br>') + '</td></tr>').join('') +
      '</tbody>';
  }
  function renderPlatformTable(){
    document.getElementById('platform-table').innerHTML =
      '<thead><tr><th>平台/生态标签</th><th class="num">命中岗位</th><th class="num">岗位渗透率</th><th class="num">标签提及构成</th><th>解释</th></tr></thead><tbody>' +
      D.tables.platform.map(r => '<tr><td class="strong">' + esc(r.name) + '</td><td class="num"><b>' + r.jobs + '</b></td><td class="num">' + r.penetration + '%</td><td class="num">' + r.mentionShare + '%</td><td class="muted small">同一岗位可命中多个平台，渗透率之和可超过 100%</td></tr>').join('') +
      '</tbody>';
  }
  function renderSkillTable(){
    document.getElementById('skill-table').innerHTML =
      '<thead><tr><th>技能标签</th><th class="num">命中岗位</th><th class="num">渗透率</th><th>观察</th></tr></thead><tbody>' +
      D.tables.skill.map((r,i) => '<tr><td class="strong">' + esc(r.name) + '</td><td class="num"><b>' + r.jobs + '</b></td><td class="num">' + r.penetration + '%</td><td class="muted small">' + (i < 5 ? '高频基础/专项要求' : '细分技能簇') + '</td></tr>').join('') +
      '</tbody>';
  }
  function renderMatrix(){
    const m = D.tables.companyMatrix;
    document.getElementById('matrix-table').innerHTML =
      '<thead><tr><th>公司</th><th class="num">合计</th>' + m.families.map(f => '<th class="num">' + esc(f.replace(' / ', '/').replace('客户端','')) + '</th>').join('') + '</tr></thead><tbody>' +
      m.rows.map(r => '<tr><td class="strong">' + esc(r.company) + '</td><td class="num"><b>' + r.total + '</b></td>' + r.values.map(v => '<td class="num">' + (v || '<span class="muted">·</span>') + '</td>').join('') + '</tr>').join('') +
      '</tbody>';
  }
  function renderCityTable(){
    document.getElementById('city-table').innerHTML =
      '<thead><tr><th>城市</th><th class="num">岗位-城市计数</th><th>主要岗位族</th></tr></thead><tbody>' +
      D.tables.city.map(r => '<tr><td class="strong">' + esc(r.city) + '</td><td class="num"><b>' + r.jobs + '</b></td><td>' + esc(r.topFamilies) + '</td></tr>').join('') +
      '</tbody>';
  }
  function renderExamples(){
    const preferred = D.charts.family.map(x => x[0]);
    document.getElementById('example-cards').innerHTML = preferred.filter(name => D.examples[name]).map(name => {
      const items = D.examples[name].slice(0,5);
      return '<div class="card example-card"><h3>' + esc(name) + ' <span class="tag">' + (D.tables.family.find(x=>x.name===name)||{}).jobs + ' 岗</span></h3><ul>' +
        items.map(e => '<li><a class="job-link" href="' + esc(e.url) + '" target="_blank" rel="noopener">' + esc(e.company) + ' · ' + esc(e.title) + '</a> ' + (e.ai ? '<span class="tag ai">AI</span>' : '') + '<div class="meta">' + esc(e.city || '城市未标注') + '</div></li>').join('') +
        '</ul></div>';
    }).join('');
    document.getElementById('ai-table').innerHTML =
      '<thead><tr><th>公司</th><th>岗位</th><th>岗位族</th><th>职能</th><th>城市</th></tr></thead><tbody>' +
      D.aiExamples.slice(0,60).map(e => '<tr><td class="strong">' + esc(e.company) + '</td><td><a class="job-link" href="' + esc(e.url) + '" target="_blank" rel="noopener">' + esc(e.title) + '</a></td><td><span class="tag">' + esc(e.family) + '</span></td><td class="muted">' + esc(e.kind) + '</td><td class="muted">' + esc(e.city) + '</td></tr>').join('') +
      '</tbody>';
  }

  let filtered = D.records.slice();
  function initFilters(){
    const companies = [...new Set(D.records.map(r => r.company))].sort();
    const families = D.charts.family.map(x => x[0]);
    document.getElementById('f-company').innerHTML = '<option value="">全部公司</option>' + companies.map(c => '<option>' + esc(c) + '</option>').join('');
    document.getElementById('f-family').innerHTML = '<option value="">全部岗位族</option>' + families.map(f => '<option>' + esc(f) + '</option>').join('');
    ['f-q','f-company','f-family','f-ai'].forEach(id => document.getElementById(id).addEventListener('input', renderRecords));
  }
  function renderRecords(){
    const q = document.getElementById('f-q').value.trim().toLowerCase();
    const company = document.getElementById('f-company').value;
    const family = document.getElementById('f-family').value;
    const aiOnly = document.getElementById('f-ai').checked;
    filtered = D.records.filter(r => {
      if(company && r.company !== company) return false;
      if(family && r.family !== family) return false;
      if(aiOnly && !r.ai) return false;
      if(q){
        const hay = [r.title,r.company,r.family,r.kind,r.seniority,r.degree,r.experience,r.domain,r.cohort,r.cities.join(' '),r.platforms.join(' '),r.skills.join(' ')].join(' ').toLowerCase();
        if(!hay.includes(q)) return false;
      }
      return true;
    });
    const shown = filtered.slice(0,200);
    document.getElementById('record-count').textContent = '筛选出 ' + filtered.length + ' 个岗位' + (filtered.length > 200 ? '，下表显示前 200 个；请用关键词或筛选缩小范围。' : '。');
    document.getElementById('record-table').innerHTML =
      '<thead><tr><th>公司</th><th>岗位</th><th>岗位族</th><th>职能</th><th>城市</th><th>资历</th><th>学历/经验</th><th>发布</th></tr></thead><tbody>' +
      shown.map(r => '<tr><td class="strong">' + esc(r.company) + '</td><td><a class="job-link" href="' + esc(r.url) + '" target="_blank" rel="noopener">' + esc(r.title) + '</a>' + (r.ai ? ' <span class="tag ai">AI</span>' : '') + '</td><td><span class="tag">' + esc(r.family) + '</span></td><td class="muted small">' + esc(r.kind) + '</td><td class="muted small">' + esc(r.cities.join('/') || '—') + '</td><td>' + esc(r.seniority) + '</td><td class="small muted">' + esc(r.degree) + ' · ' + esc(r.experience) + '</td><td class="muted small">' + esc(r.date || '—') + '</td></tr>').join('') +
      '</tbody>';
  }

  function renderAll(){
    document.documentElement.dataset.theme = themeMode();
    renderCharts();
    fillHero();
    renderFamilyTable(); renderPlatformTable(); renderSkillTable(); renderMatrix(); renderCityTable();
    renderExamples(); initFilters(); renderRecords();
  }

  document.getElementById('theme-toggle').addEventListener('click', function(){
    const next = themeMode() === 'dark' ? 'light' : 'dark';
    localStorage.setItem('client-report-theme', next);
    document.documentElement.dataset.theme = next;
    this.textContent = next === 'dark' ? '切换浅色' : '切换深色';
    renderCharts();
  });
  if(window.matchMedia){
    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', e => {
      if(!localStorage.getItem('client-report-theme')){
        document.documentElement.dataset.theme = e.matches ? 'dark' : 'light';
        renderCharts();
      }
    });
  }
  window.addEventListener('resize', () => chartInstances.forEach(c => c.resize()));
  document.getElementById('theme-toggle').textContent = themeMode() === 'dark' ? '切换浅色' : '切换深色';
  function boot(){
    renderAll();
  }
  if(document.readyState === 'loading'){
    document.addEventListener('DOMContentLoaded', boot, {once:true});
  } else {
    boot();
  }
})();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    collect()
