#!/usr/bin/env python3
"""客户端招聘需求结果：鸿蒙 / iOS / 安卓 / 桌面端 / 跨端 / 游戏客户端。

从 12 家 30,768 条 JD（含正文）精确识别「客户端研发岗」，输出
reports/2026-12-28/客户端招聘需求-鸿蒙iOS安卓桌面.html + client-roles.json。
"""

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_source_distribution_pies import SOURCES  # noqa: E402

DATE = "2026-12-28"
OUT_JSON = ROOT / "reports" / DATE / "client-roles.json"
OUT_HTML = ROOT / "reports" / DATE / "客户端招聘需求-鸿蒙iOS安卓桌面.html"

# 平台生态信号（标题+正文，多标签）
PLATFORMS = {
    "鸿蒙/HarmonyOS": r"鸿蒙|harmonyos|openharmony|arkts|harmony",
    "iOS": r"\bios\b|swift|objective-?c|\bobjc\b",
    "安卓/Android": r"android|安卓|kotlin|\bndk\b|\bjni\b",
    "桌面端(Win/Mac/Linux)": r"桌面端|桌面客户端|桌面开发|pc\s*客户端|pc\s*\+|windows|win32|\bwpf\b|\bqt\b|electron|macos|linux\s*桌面|客户端架构",
    "跨端(Flutter/RN/小程序)": r"flutter|\bdart\b|react\s*native|\brn\b|uniapp|uni-app|kotlin\s*multiplatform|\bkmp\b|跨平台|跨端|hybrid|混合开发|小程序",
    "游戏客户端": r"游戏客户端|游戏.*客户端|unity|unreal|\bue[45]\b|cocos|逆战|游戏开发",
}
PLAT_RE = {k: re.compile(v, re.I) for k, v in PLATFORMS.items()}
PLAT_COLOR = {
    "鸿蒙/HarmonyOS": "#ec4647", "iOS": "#0ea5e9", "安卓/Android": "#257de0",
    "桌面端(Win/Mac/Linux)": "#6a4ce2", "跨端(Flutter/RN/小程序)": "#00b894",
    "游戏客户端": "#f47230", "通用客户端/移动": "#94a3b8",
}
# 标题判定：客户端/平台名词
CLIENT_NOUN = re.compile(
    r"客户端|移动端|移动开发|android|安卓|\bios\b|鸿蒙|harmony|arkts|flutter|跨端|跨平台|"
    r"桌面|windows|macos|\bqt\b|electron|游戏客户端|\bapp\s*开发|手机\s*(os|客户端|开发)|端开发|端组|pc\s*[+＋]", re.I)
# 必须是研发/技术岗
ENG_TOKEN = re.compile(r"开发|研发|工程师|架构师|developer|programmer|技术专家|研发专家|开发工程师", re.I)
# 即使含 app/手机 等词也排除的非研发岗
NEG = re.compile(r"产品经理|产品运营|用户运营|内容运营|商家运营|商户运营|客服|销售|商务|招聘经理|"
                 r"人力资源|\bHR\b|财务|法务|市场|品牌|增长经理|运营经理|配送|顾问(?!架构)|经理-\s*手机|手机客服|交付管理|"
                 r"服务端|后端|server", re.I)
# 「岗位本身是 AI 方向」只看标题，避免正文里泛泛提到 AI 造成虚高
TITLE_AI = re.compile(r"大模型|大语言模型|\bllm\b|\bagent\b|智能体|\baigc\b|生成式|提示词|多模态|人工智能|"
                      r"AI\s*(方向|应用|Native|Coding|Agent|OS)|端侧|AI\s*$|AI[ /\-]", re.I)

# 主方向排他优先级（标题明确平台时）
PRIMARY_ORDER = ["鸿蒙/HarmonyOS", "iOS", "安卓/Android", "桌面端(Win/Mac/Linux)",
                 "跨端(Flutter/RN/小程序)", "游戏客户端"]
TITLE_PLAT_HINT = {
    "鸿蒙/HarmonyOS": re.compile(r"鸿蒙|harmony|arkts", re.I),
    "iOS": re.compile(r"\bios\b|swift", re.I),
    "安卓/Android": re.compile(r"android|安卓", re.I),
    "桌面端(Win/Mac/Linux)": re.compile(r"桌面|windows|macos|\bqt\b|electron|pc\b", re.I),
    "跨端(Flutter/RN/小程序)": re.compile(r"flutter|跨端|跨平台|uniapp|小程序|react\s*native", re.I),
    "游戏客户端": re.compile(r"游戏客户端|游戏.*客户端|unity|unreal|逆战", re.I),
}


def load_job(index_dir, row):
    if len(row) <= 7:
        return "", "", ""
    shard = index_dir / f"jd-{int(row[7]):03d}.json"
    if not shard.exists():
        return "", "", ""
    try:
        rec = json.loads(shard.read_text(encoding="utf-8")).get(row[0])
    except (json.JSONDecodeError, OSError, ValueError):
        return "", "", ""
    if isinstance(rec, list) and rec:
        return (rec[0] or "") if len(rec) > 0 else "", (rec[1] or "") if len(rec) > 1 else "", (rec[4] if len(rec) > 4 else "")
    return "", "", ""


def primary_track(title, blob_hits):
    for name in PRIMARY_ORDER:
        if TITLE_PLAT_HINT[name].search(title):
            return name
    for name in PRIMARY_ORDER:  # 标题太泛时用正文信号，按优先级
        if name in blob_hits:
            return name
    return "通用客户端/移动"


def main():
    plat_mention_all = Counter()      # 全样本平台生态提及（需求广度）
    client_n = 0
    track_c = Counter()               # 客户端研发岗主方向（排他）
    plat_in_client = Counter()        # 客户端岗平台多标签
    company_c = Counter()
    company_plat = defaultdict(Counter)
    city_c = Counter()
    ai_client = 0
    examples = defaultdict(list)
    ai_examples = []

    for _key, company, rel in SOURCES:
        idxp = ROOT / rel
        index_dir = idxp.parent
        rows = json.loads(idxp.read_text(encoding="utf-8"))["rows"]
        for row in rows:
            title = str(row[1] or "") if len(row) > 1 else ""
            desc, req, url = load_job(index_dir, row)
            blob = f"{title}\n{desc}\n{req}"
            hits = [name for name, rex in PLAT_RE.items() if rex.search(blob)]
            for name in hits:
                plat_mention_all[name] += 1

            is_client_eng = bool(CLIENT_NOUN.search(title)) and bool(ENG_TOKEN.search(title)) and not NEG.search(title)
            if not is_client_eng:
                continue
            client_n += 1
            track = primary_track(title, hits)
            track_c[track] += 1
            company_c[company] += 1
            for name in hits:
                plat_in_client[name] += 1
                company_plat[company][name] += 1
            is_ai = bool(TITLE_AI.search(title))
            if is_ai:
                ai_client += 1
                if len(ai_examples) < 14:
                    cities = row[5] if len(row) > 5 and isinstance(row[5], list) else []
                    ai_examples.append({"company": company, "title": title[:70],
                                        "city": "/".join(map(str, cities[:2])), "url": url, "track": track})
            if len(row) > 5 and isinstance(row[5], list):
                for c in row[5]:
                    c = str(c or "").strip()
                    if len(c) > 2 and c.endswith("市"):
                        c = c[:-1]
                    if c:
                        city_c[c] += 1
            if len(examples[track]) < 8:
                cities = row[5] if len(row) > 5 and isinstance(row[5], list) else []
                examples[track].append({"company": company, "title": title[:70],
                                        "city": "/".join(map(str, cities[:2])), "url": url, "ai": is_ai})

    result = {
        "date": DATE, "total_jd": 30768, "client_eng": client_n, "ai_client": ai_client,
        "tracks": track_c.most_common(), "plat_in_client": plat_in_client.most_common(),
        "plat_mention_all": plat_mention_all.most_common(),
        "companies": company_c.most_common(),
        "company_plat": {k: v.most_common() for k, v in company_plat.items()},
        "cities": city_c.most_common(12),
        "examples": {k: v for k, v in examples.items()},
        "ai_examples": ai_examples,
    }
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    render(result)
    print(f"客户端研发岗 {client_n} · 含AI信号 {ai_client}")
    print("主方向:", track_c.most_common())
    print("JSON →", OUT_JSON.relative_to(ROOT))
    print("HTML →", OUT_HTML.relative_to(ROOT), f"({OUT_HTML.stat().st_size//1024} KB)")


def pie(pairs):
    return [{"name": k, "value": int(v), "itemStyle": {"color": PLAT_COLOR.get(k, "#94a3b8")}} for k, v in pairs]


def render(r):
    charts = {
        "track": pie(r["tracks"]),
        "mention": pie(r["plat_mention_all"]),
        "company": pie(r["companies"]),
        "city": pie(r["cities"][:8]),
    }
    data_json = json.dumps(charts, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")

    # 平台需求总表
    mention = dict(r["plat_mention_all"])
    in_client = dict(r["plat_in_client"])
    track = dict(r["tracks"])
    plat_rows = []
    for name in ["鸿蒙/HarmonyOS", "iOS", "安卓/Android", "桌面端(Win/Mac/Linux)",
                 "跨端(Flutter/RN/小程序)", "游戏客户端", "通用客户端/移动"]:
        if name == "通用客户端/移动":
            plat_rows.append(
                "<tr><td class='strong'><span class='dot' style='background:#94a3b8'></span>通用客户端/移动</td>"
                f"<td class='num'><b>{track.get(name, 0)}</b></td>"
                "<td class='num muted'>—</td><td class='num muted'>—</td>"
                "<td><span class='muted small'>标题仅写「客户端/移动端」，未注明具体平台</span></td></tr>")
            continue
        plat_rows.append(f"""<tr>
          <td class='strong'><span class='dot' style='background:{PLAT_COLOR[name]}'></span>{name}</td>
          <td class='num'><b>{track.get(name, 0)}</b></td>
          <td class='num'>{in_client.get(name, 0)}</td>
          <td class='num'>{mention.get(name, 0):,}</td>
          <td class='bar-cell'><div class='bar'><i style='width:{min(100, mention.get(name,0)/r['plat_mention_all'][0][1]*100):.1f}%'></i></div>
          <span class='bar-pct'>{mention.get(name,0)/r['total_jd']*100:.1f}%</span></td></tr>""")

    # 公司 × 平台矩阵
    plat_cols = ["鸿蒙/HarmonyOS", "iOS", "安卓/Android", "桌面端(Win/Mac/Linux)", "跨端(Flutter/RN/小程序)", "游戏客户端"]
    matrix_rows = []
    for company, total in r["companies"]:
        cp = dict(r["company_plat"].get(company, []))
        cells = "".join(f"<td class='num'>{cp.get(p, '') or '·'}</td>" for p in plat_cols)
        matrix_rows.append(f"<tr><td class='strong'>{company}</td><td class='num'><b>{total}</b></td>{cells}</tr>")
    matrix_head = "".join(f"<th class='num'>{p.split('(')[0].split('/')[0]}</th>" for p in plat_cols)

    # 代表岗位
    track_cards = []
    for name, items in r["examples"].items():
        rows = "".join(
            f"<li><a href='{e['url']}' target='_blank' rel='noopener'>{e['company']} · {e['title']}</a>"
            f"<span class='muted'> {e['city']}</span>{'<em class=ai-tag>AI</em>' if e['ai'] else ''}</li>"
            for e in items[:5] if e["url"])
        if rows:
            track_cards.append(f"<div class='card ex-card'><h3><span class='dot' style='background:{PLAT_COLOR.get(name,'#94a3b8')}'></span>{name} "
                               f"<span class='muted small'>{r['tracks'] and dict(r['tracks']).get(name,'')} 岗 · 代表职位</span></h3><ul class='job-list'>{rows}</ul></div>")

    ai_rows = "".join(
        f"<tr><td class='strong'>{e['company']}</td><td><a href='{e['url']}' target='_blank' rel='noopener'>{e['title']}</a></td>"
        f"<td><span class='track-tag' style='color:{PLAT_COLOR.get(e['track'],'#64748b')}'>{e['track'].split('(')[0]}</span></td>"
        f"<td class='muted'>{e['city']}</td></tr>"
        for e in r["ai_examples"] if e["url"])

    city_chips = "".join(f"<span class='chip'><b>{n}</b> {k}</span>" for k, n in r["cities"][:10])

    html = TEMPLATE
    for token, value in {
        "__DATE__": DATE,
        "__TOTAL__": f"{r['total_jd']:,}",
        "__CLIENT_N__": str(r["client_eng"]),
        "__AI_N__": str(r["ai_client"]),
        "__HARMONY__": str(track.get("鸿蒙/HarmonyOS", 0)),
        "__IOS__": str(track.get("iOS", 0)),
        "__ANDROID__": str(track.get("安卓/Android", 0)),
        "__DESKTOP__": str(track.get("桌面端(Win/Mac/Linux)", 0)),
        "__PLAT_ROWS__": "".join(plat_rows),
        "__MATRIX_HEAD__": matrix_head,
        "__MATRIX_ROWS__": "".join(matrix_rows),
        "__TRACK_CARDS__": "".join(track_cards),
        "__AI_ROWS__": ai_rows,
        "__CITY_CHIPS__": city_chips,
        "__PIE_DATA__": data_json,
        "__BACK__": "../../index.html",
    }.items():
        html = html.replace(token, str(value))
    OUT_HTML.write_text(html, encoding="utf-8")


TEMPLATE = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>客户端招聘需求 · 鸿蒙 / iOS / 安卓 / 桌面端 · __DATE__</title>
<script defer src="../assets/echarts-6.0.0/echarts.min.js"></script>
<style>
:root{--ink:#14202b;--soft:#3d4c5c;--muted:#6b7885;--line:#e3e9ef;--canvas:#f4f7fb;--paper:#fff;--indigo:#3b5bdb;}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(900px 420px at 92% -8%,rgba(59,91,219,.14),transparent 70%),var(--canvas);
color:var(--ink);font-family:system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.65;font-size:15px}
.wrap{max-width:1240px;margin:0 auto;padding:22px 24px 64px}
a.back{color:var(--indigo);text-decoration:none;font-weight:600;font-size:.92rem}
.hero{background:linear-gradient(132deg,#101d33 0%,#24408a 50%,#3b5bdb 100%);color:#f1f5ff;border-radius:26px;padding:clamp(28px,4vw,46px);margin-top:14px;box-shadow:0 26px 60px -34px rgba(20,40,110,.85)}
.eyebrow{display:inline-flex;gap:8px;align-items:center;font-size:13px;color:#d8e4ff;background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.2);padding:5px 13px;border-radius:999px}
.eyebrow::before{content:"";width:7px;height:7px;border-radius:50%;background:#8fb0ff}
.hero h1{margin:14px 0 8px;font-size:clamp(26px,4vw,44px);line-height:1.15;letter-spacing:-.02em;font-weight:800}
.hero p{margin:0;color:#dce7ff;max-width:80ch}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-top:26px}
.kpis div{background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.16);border-radius:14px;padding:15px 18px}
.kpis strong{display:block;font-size:clamp(22px,3vw,34px);font-variant-numeric:tabular-nums;letter-spacing:-.02em}
.kpis span{display:block;margin-top:6px;font-size:12.5px;opacity:.9}
h2.sec{margin:36px 0 6px;font-size:1.42rem;letter-spacing:-.01em}
p.sec-sub{margin:0 0 18px;color:var(--muted);font-size:.92rem;max-width:82ch}
.findings{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
.finding{background:var(--paper);border:1px solid var(--line);border-top:4px solid var(--indigo);border-radius:16px;padding:17px 19px;box-shadow:0 16px 38px -28px rgba(20,40,110,.5)}
.finding:nth-child(2){border-top-color:#ec4647}.finding:nth-child(3){border-top-color:#00b894}
.finding b.big{display:block;font-size:1.45rem;color:var(--indigo);margin-bottom:4px;font-variant-numeric:tabular-nums}
.finding:nth-child(2) b.big{color:#ec4647}.finding:nth-child(3) b.big{color:#00a383}
.finding h3{margin:0 0 5px;font-size:1rem}
.finding p{margin:0;font-size:.88rem;color:var(--soft)}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
.card{background:var(--paper);border:1px solid var(--line);border-radius:18px;box-shadow:0 1px 2px rgba(20,40,110,.05),0 16px 38px -28px rgba(20,40,110,.45);padding:18px 20px}
.card h3{margin:0 0 8px;font-size:1.04rem}
.cap{margin:0 0 10px;font-size:.82rem;color:var(--muted)}
.chart{width:100%;height:320px}
.table-wrap{overflow-x:auto;border:1px solid #dce4ee;border-radius:14px;background:#fff;box-shadow:0 8px 24px -20px rgba(20,40,110,.5);margin:6px 0 8px}
table.std{width:100%;border-collapse:collapse;font-size:13.5px}
table.std thead th{background:#eef3fc;color:#263a63;font-weight:700;font-size:12.5px;text-align:left;padding:12px 14px;border-bottom:2px solid #d6e0f2;white-space:nowrap;position:sticky;top:0}
table.std tbody td{padding:10px 14px;border-bottom:1px solid #eef2f7;vertical-align:middle}
table.std tbody tr:nth-child(even){background:#fafcff}
table.std tbody tr:hover{background:#f2f6ff}
table.std tbody tr:last-child td{border-bottom:none}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.strong{font-weight:650;color:#101d33;white-space:nowrap}
.muted{color:var(--muted)}.small{font-size:12px;font-weight:400}
.dot{display:inline-block;width:9px;height:9px;border-radius:3px;margin-right:7px}
.bar-cell{display:flex;align-items:center;gap:10px;min-width:200px}
.bar{flex:1;height:8px;background:#e9eef7;border-radius:99px;overflow:hidden;min-width:100px}
.bar i{display:block;height:100%;border-radius:99px;background:linear-gradient(90deg,#2b53c8,#6f95ff)}
.bar-pct{font-size:12px;color:var(--soft);font-variant-numeric:tabular-nums;min-width:48px;text-align:right}
.chips{display:flex;flex-wrap:wrap;gap:9px}
.chip{font-size:13px;background:#f1f5ff;border:1px solid #d8e2f7;border-radius:999px;padding:5px 13px;color:var(--soft)}
.chip b{color:var(--indigo);font-variant-numeric:tabular-nums}
.track-tag{font-size:12px;font-weight:700;white-space:nowrap}
.ex-grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.ex-card h3{display:flex;align-items:center;gap:4px}
.job-list{list-style:none;margin:6px 0 0;padding:0}
.job-list li{padding:9px 0;border-bottom:1px dashed var(--line);font-size:13px;line-height:1.55}
.job-list li:last-child{border-bottom:none}
.job-list a{color:var(--ink);text-decoration:none;font-weight:600}
.job-list a:hover{color:var(--indigo);text-decoration:underline}
.ai-tag{font-style:normal;font-size:10.5px;font-weight:800;color:#fff;background:linear-gradient(90deg,#257de0,#00b894);border-radius:5px;padding:1px 6px;margin-left:6px;vertical-align:middle}
.note{font-size:.84rem;color:var(--muted);margin-top:10px}
footer{margin-top:32px;padding-top:18px;border-top:1px solid var(--line);color:var(--muted);font-size:.82rem;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
footer a{color:var(--indigo);text-decoration:none}
@media(max-width:980px){.grid2,.grid3,.findings,.kpis,.ex-grid{grid-template-columns:1fr 1fr}}
@media(max-width:600px){.grid2,.grid3,.findings,.kpis,.ex-grid{grid-template-columns:1fr}.hero h1{font-size:25px}}
</style></head>
<body><div class="wrap">
<a class="back" href="__BACK__">← 招聘分析首页</a>
<header class="hero">
  <span class="eyebrow">客户端招聘需求 · 鸿蒙 / iOS / 安卓 / 桌面端 · __DATE__</span>
  <h1>客户端开发还有多少岗位？鸿蒙、iOS、安卓、桌面端一次看清</h1>
  <p>从 12 家大厂 <strong style="color:#fff">__TOTAL__</strong> 条 JD 中，按「平台/客户端名词 + 研发岗」精确识别出 <strong style="color:#fff">__CLIENT_N__</strong> 个客户端研发岗位（排除产品/运营/客服、服务端/后端等误匹配），其中 <strong style="color:#fff">__AI_N__</strong> 个岗位标题本身就是大模型 / Agent / 端侧 AI 方向——这是移动开发转型最直接的卡位池。</p>
  <div class="kpis">
    <div><strong>__CLIENT_N__</strong><span>客户端研发岗位</span></div>
    <div><strong>__HARMONY__</strong><span>鸿蒙 / HarmonyOS 主方向</span></div>
    <div><strong>__IOS__</strong><span>iOS 主方向</span></div>
    <div><strong>__ANDROID__</strong><span>安卓主方向（另有桌面 __DESKTOP__）</span></div>
  </div>
</header>

<h2 class="sec">一、核心结果</h2>
<section class="findings">
  <div class="finding"><b class="big">安卓基本盘最大</b><h3>Android 岗位数量领先</h3><p>精确口径下安卓/Android 是客户端第一大平台，叠加 Kotlin/NDK/音视频等生态技能；字节（移动 OS/剪映/TikTok）、小米（手机/汽车）需求最集中。</p></div>
  <div class="finding"><b class="big">鸿蒙是增量亮点</b><h3>鸿蒙岗位少但增速与战略权重高</h3><p>纯鸿蒙主方向岗位目前为数十个量级，但出现「Android / 鸿蒙」双修、ArkTS、原生鸿蒙 OS 相关岗（月之暗面等也在招），属于竞争小、政策与生态推动的增量窗口。</p></div>
  <div class="finding"><b class="big">__AI_N__ 个 AI 交叉岗</b><h3>客户端 × 大模型是转型卡位</h3><p>百度 PC+Mobile 端、月暗 Kimi 桌面端与 Android/鸿蒙、美团 AI Coding 移动端、字节移动 OS Agent/大模型客户端——客户端工程师正被 AI 应用与端侧智能重新需要。</p></div>
</section>

<h2 class="sec">二、平台分布饼图</h2>
<p class="sec-sub">左：客户端研发岗的主方向（排他归类）；中：全部 30,768 条 JD 中的平台生态技能提及（需求广度，多标签）；右：客户端岗位的公司分布。</p>
<section class="grid3">
  <div class="card"><h3>客户端岗位主方向</h3><p class="cap">__CLIENT_N__ 个精确客户端研发岗</p><div id="chart-track" class="chart"></div></div>
  <div class="card"><h3>平台技能需求提及（全样本）</h3><p class="cap">标题+正文多标签计数</p><div id="chart-mention" class="chart"></div></div>
  <div class="card"><h3>客户端岗位 · 公司分布</h3><p class="cap">按客户端研发岗数量</p><div id="chart-company" class="chart"></div></div>
</section>

<h2 class="sec">三、平台需求总表（规范表格）</h2>
<p class="sec-sub">「主方向岗位」按标题/优先级排他归类；「客户端岗中提及」为这些岗位正文里出现该平台信号的数量（多标签，如 Android+鸿蒙双修）；「全样本技能提及」是全部 JD 中的平台生态广度，末列是占 30,768 条的比例条。</p>
<div class="table-wrap"><table class="std">
<thead><tr><th>平台 / 方向</th><th class="num">主方向岗位</th><th class="num">客户端岗中提及</th><th class="num">全样本技能提及</th><th>占全部 JD</th></tr></thead>
<tbody>__PLAT_ROWS__</tbody></table></div>

<h2 class="sec">四、公司 × 平台需求矩阵</h2>
<p class="sec-sub">数字为该公司客户端研发岗正文中提到对应平台的岗位数（多标签）；· 表示本期未见。</p>
<div class="table-wrap"><table class="std">
<thead><tr><th>公司</th><th class="num">客户端岗</th>__MATRIX_HEAD__</tr></thead>
<tbody>__MATRIX_ROWS__</tbody></table></div>

<h2 class="sec">五、客户端 × AI 的真实在招岗位</h2>
<p class="sec-sub">从 <strong>__AI_N__</strong> 个标题即 AI / 大模型 / Agent / 端侧方向的客户端岗中选出的代表（点击直达官网），覆盖端侧大模型、AI 应用、AI Coding、桌面 AI 助手等转型方向。</p>
<div class="table-wrap"><table class="std" style="min-width:760px">
<thead><tr><th>公司</th><th>岗位</th><th>主方向</th><th>城市</th></tr></thead>
<tbody>__AI_ROWS__</tbody></table></div>

<h2 class="sec">六、分平台代表职位</h2>
<section class="ex-grid">__TRACK_CARDS__</section>

<h2 class="sec">七、客户端岗位城市 TOP 10</h2>
<div class="chips">__CITY_CHIPS__</div>

<p class="note">口径：2026-12-28 快照，样本为 12 家大厂公开 JD；客户端研发岗经「平台/客户端名词 + 研发词」双条件精确识别并排除产品/运营/客服等误匹配；平台技能为标题+正文的词典多标签匹配，代表要求/提及。完整复算数据见同目录 <a href="client-roles.json">client-roles.json</a>；移动开发转型大模型的技能缺口见 <a href="移动开发转型大模型-分析结果.html">转型专项报告</a>，全量趋势见 <a href="招聘技术与需求趋势-分析结果.html">技术与需求趋势结果</a>。</p>

<footer><span>客户端招聘需求（鸿蒙/iOS/安卓/桌面）· __DATE__</span><span>12 来源 · __TOTAL__ JD · ECharts 离线渲染</span></footer>
</div>

<script id="client-data" type="application/json">__PIE_DATA__</script>
<script>
window.addEventListener('DOMContentLoaded', function () {
  var D = JSON.parse(document.getElementById('client-data').textContent);
  function donut(id, data) {
    var c = echarts.init(document.getElementById(id), null, { renderer: 'svg' });
    c.setOption({
      tooltip: { trigger: 'item', textStyle: { fontSize: 12 },
        formatter: function (p) { return p.name + '<br/><b>' + p.value.toLocaleString() + '</b> · ' + p.percent.toFixed(1) + '%'; } },
      legend: { type: 'scroll', bottom: 0, icon: 'circle', itemWidth: 8, itemHeight: 8, textStyle: { fontSize: 10.5, color: '#556662' } },
      series: [{ type: 'pie', radius: ['42%', '68%'], center: ['50%', '45%'],
        itemStyle: { borderColor: '#fff', borderWidth: 2, borderRadius: 5 },
        label: { fontSize: 11, color: '#334155', formatter: '{b}\n{d}%' }, labelLine: { length: 11, length2: 8 },
        data: data }]
    });
    window.addEventListener('resize', function () { c.resize(); });
  }
  donut('chart-track', D.track); donut('chart-mention', D.mention); donut('chart-company', D.company);
});
</script>
</body></html>"""


if __name__ == "__main__":
    main()
