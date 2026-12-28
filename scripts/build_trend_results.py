#!/usr/bin/env python3
"""大厂招聘技术与需求趋势 · 分析结果（结果导向、饼图化、规范表格）。

一次完成：
1) 遍历 12 家已发布 JD 索引 + 正文分片（约 3.08 万条），计算方向/城市/公司/技能/技能族覆盖；
2) 合并 2026-12-28 新增岗位 diff（140 / 近 3 天 62 / 字节时间窗口 83）；
3) 产出 reports/2026-12-28/trend-results.json 与自包含交互 HTML
   reports/2026-12-28/招聘技术与需求趋势-分析结果.html
"""

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_kuaishou_report import load_skills, normalized  # noqa: E402
from build_source_distribution_pies import SOURCES, classify_title  # noqa: E402

DATE = "2026-12-28"
OUT_JSON = ROOT / "reports" / DATE / "trend-results.json"
OUT_HTML = ROOT / "reports" / DATE / "招聘技术与需求趋势-分析结果.html"
DIFF_JSON = ROOT / "reports" / DATE / "update-diff.json"
BYTE_JSON = ROOT / "reports" / DATE / "bytedance-recent.json"

PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
DIR_COLOR = {
    "算法 / AI / 大模型": "#257de0", "运营": "#f47230", "销售 / 客服": "#00b894",
    "产品": "#f2a600", "硬件 / 芯片 / 机器人": "#ee7fac", "职能 / 支持": "#008a17",
    "市场 / 品牌 / 公关": "#6a4ce2", "游戏": "#ec4647", "汽车 / 座舱": "#0ea5e9",
    "设计 / 创意": "#d946ef", "测试 / 质量 / 安全": "#64748b", "后端 / 服务端": "#0d9488",
    "前端 / 客户端 / 移动端": "#7c3aed", "数据 / 大数据": "#0891b2", "其他": "#c6cfcb",
}
FAMILY_COLOR = {
    "AI 基础": "#257de0", "编程语言": "#f47230", "数据": "#00b894", "后端 / 云": "#f2a600",
    "通用能力": "#94a3b8", "产品 / 运营": "#ee7fac", "Agent 与编排": "#6a4ce2",
    "AI 工程栈": "#0ea5e9", "质量与安全": "#ec4647", "经营 / 职能": "#008a17",
    "设计 / 内容": "#d946ef", "移动端 / 跨端": "#0d9488", "销售 / 服务": "#64748b",
    "音视频 / 通信": "#0891b2",
}


def cap(counter, n=8, other_label="其他"):
    items = counter.most_common() if isinstance(counter, Counter) else list(counter)
    if len(items) <= n:
        return [(str(k), int(v)) for k, v in items]
    head = [(str(k), int(v)) for k, v in items[: n - 1]]
    tail = sum(int(v) for _, v in items[n - 1:])
    for i, (k, v) in enumerate(head):
        if k == other_label:
            head[i] = (k, v + tail)
            break
    else:
        head.append((other_label, tail))
    return head


def pie(pairs, color_map=None):
    out = []
    for i, (name, value) in enumerate(pairs):
        color = (color_map or {}).get(name) or PALETTE[i % len(PALETTE)]
        if name == "其他":
            color = "#c6cfcb"
        out.append({"name": name, "value": value, "itemStyle": {"color": color}})
    return out


def load_body(index_dir, row):
    if len(row) <= 7:
        return ""
    shard = index_dir / f"jd-{int(row[7]):03d}.json"
    if not shard.exists():
        return ""
    try:
        data = json.loads(shard.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, ValueError):
        return ""
    rec = data.get(row[0])
    if rec and len(rec) >= 2:
        return f"{rec[0] or ''}\n{rec[1] or ''}"
    return ""


def compute():
    patterns = load_skills()
    dir_c, city_c, company_c, skill_c, family_c = Counter(), Counter(), Counter(), Counter(), Counter()
    comp = {}
    n = with_body = 0

    for key, name, rel in SOURCES:
        idxp = ROOT / rel
        index_dir = idxp.parent
        rows = json.loads(idxp.read_text(encoding="utf-8"))["rows"]
        cstat = comp.setdefault(name, {"n": 0, "dir": Counter(), "ai": 0, "llm": 0, "agent": 0})
        for row in rows:
            n += 1
            cstat["n"] += 1
            company_c[name] += 1
            title = str(row[1] or "") if len(row) > 1 else ""
            direction = classify_title(title)
            dir_c[direction] += 1
            cstat["dir"][direction] += 1
            if len(row) > 5 and isinstance(row[5], list):
                for city in row[5]:
                    city = str(city or "").strip()
                    if len(city) > 2 and city.endswith("市"):
                        city = city[:-1]
                    if city:
                        city_c[city] += 1
            body = load_body(index_dir, row)
            if not body.strip():
                continue
            with_body += 1
            text = normalized(body)
            fam_set = set()
            for label, (family, rex) in patterns.items():
                if rex.search(text):
                    skill_c[label] += 1
                    fam_set.add(family)
                    if label == "大模型":
                        cstat["llm"] += 1
                    if label == "Agent":
                        cstat["agent"] += 1
            if fam_set & {"AI 基础", "Agent 与编排", "AI 工程栈"}:
                cstat["ai"] += 1
            for family in fam_set:
                family_c[family] += 1

    # 新增 diff
    new_dir, recent_dir, company_new = Counter(), Counter(), {}
    if DIFF_JSON.exists():
        diff = json.loads(DIFF_JSON.read_text(encoding="utf-8"))
        for s in diff["sources"]:
            if not s.get("available") or s["name"] == "字节跳动":
                continue
            company_new[s["name"]] = {"new": s["new_count"], "recent": s.get("recent_count", 0)}
            for it in s.get("new_items", []):
                new_dir[it["direction"]] += 1
                if it.get("recent"):
                    recent_dir[it["direction"]] += 1
    byte_n = 0
    byte_dir = Counter()
    if BYTE_JSON.exists():
        bd = json.loads(BYTE_JSON.read_text(encoding="utf-8"))
        byte_n = bd.get("count", 0)
        for it in bd.get("items", []):
            byte_dir[it["direction"]] += 1
        company_new["字节跳动"] = {"new": byte_n, "recent": byte_n, "note": "发布时间窗口≥12-22"}

    results = {
        "date": DATE, "total_jd": n, "with_body": with_body,
        "directions": dir_c.most_common(), "cities": city_c.most_common(15),
        "companies": company_c.most_common(), "skills": skill_c.most_common(30),
        "families": family_c.most_common(),
        "company_stats": {k: {"n": v["n"], "top_dir": v["dir"].most_common(3),
                              "ai": v["ai"], "llm": v["llm"], "agent": v["agent"]}
                          for k, v in comp.items()},
        "new_dir": new_dir.most_common(), "recent_dir": recent_dir.most_common(),
        "byte_dir": byte_dir.most_common(), "byte_n": byte_n,
        "company_new": company_new,
    }
    OUT_JSON.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return results


def pct(part, whole):
    return f"{part / whole * 100:.1f}%" if whole else "0%"


def render(r):
    n, wb = r["total_jd"], r["with_body"]
    charts = {
        "dir": pie(cap(Counter(dict(r["directions"])), 8), DIR_COLOR),
        "company": pie(cap(Counter(dict(r["companies"])), 8)),
        "city": pie(cap(Counter(dict(r["cities"])), 8)),
        "family": pie(cap(Counter(dict(r["families"])), 8), FAMILY_COLOR),
        "new": pie(cap(Counter(dict(r["new_dir"])), 8), DIR_COLOR),
        "recent": pie(cap(Counter(dict(r["recent_dir"])), 8), DIR_COLOR),
        "byte": pie(cap(Counter(dict(r["byte_dir"])), 8), DIR_COLOR),
    }

    # 规范表格：TOP 20 技能
    skill_rows = []
    fam_of = {label: fam for label, (fam, _) in load_skills().items()}
    for i, (name, cnt) in enumerate(r["skills"][:20], 1):
        width = cnt / wb * 100
        skill_rows.append(
            f"<tr><td class='num c-idx'>{i}</td><td class='strong'>{name}</td>"
            f"<td><span class='fam-tag' style='--c:{FAMILY_COLOR.get(fam_of.get(name),'#64748b')}'>{fam_of.get(name,'')}</span></td>"
            f"<td class='num'>{cnt:,}</td>"
            f"<td class='bar-cell'><div class='bar'><i style='width:{width:.1f}%'></i></div><span class='bar-pct'>{width:.1f}%</span></td></tr>")

    # 规范表格：12 家公司结果
    comp_rows = []
    order = [name for name, _ in r["companies"]]
    for name in order:
        st = r["company_stats"].get(name, {})
        cn = r["company_new"].get(name, {})
        top_dir = st.get("top_dir", [("—", 0)])[0]
        ai_rate = pct(st.get("ai", 0), st.get("n", 1))
        new_v = cn.get("new", "—")
        recent_v = cn.get("recent", "—")
        note = f"<span class='muted'>{cn['note']}</span>" if cn.get("note") else ""
        comp_rows.append(
            f"<tr><td class='strong'>{name}</td><td class='num'>{st.get('n',0):,}</td>"
            f"<td>{top_dir[0]} <span class='muted'>({pct(top_dir[1], st.get('n',1))})</span></td>"
            f"<td class='num'>{st.get('llm',0):,}</td><td class='num'>{st.get('agent',0):,}</td>"
            f"<td class='num strong-teal'>{new_v}</td><td class='num'>{recent_v} {note}</td></tr>")

    city_rows = []
    for i, (name, cnt) in enumerate(r["cities"][:12], 1):
        city_rows.append(
            f"<tr><td class='num c-idx'>{i}</td><td class='strong'>{name}</td>"
            f"<td class='num'>{cnt:,}</td><td class='bar-cell'><div class='bar teal'><i style='width:{cnt/r['cities'][0][1]*100:.1f}%'></i></div>"
            f"<span class='bar-pct'>{pct(cnt, n)}</span></td></tr>")

    payload_json = json.dumps(charts, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")

    html = TEMPLATE
    repl = {
        "__DATE__": DATE, "__N__": f"{n:,}", "__WB__": f"{wb:,}",
        "__LLM__": f"{dict(r['skills']).get('大模型',0):,}",
        "__AGENT__": f"{dict(r['skills']).get('Agent',0):,}",
        "__SKILL_ROWS__": "\n".join(skill_rows),
        "__COMP_ROWS__": "\n".join(comp_rows),
        "__CITY_ROWS__": "\n".join(city_rows),
        "__PIE_DATA__": payload_json,
        "__BACK__": "../../index.html",
    }
    for k, v in repl.items():
        html = html.replace(k, str(v))
    OUT_HTML.write_text(html, encoding="utf-8")
    print(f"结果 JSON → {OUT_JSON.relative_to(ROOT)}")
    print(f"结果 HTML → {OUT_HTML.relative_to(ROOT)}（{OUT_HTML.stat().st_size//1024} KB）")


TEMPLATE = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>大厂招聘技术与需求趋势 · 分析结果 · __DATE__</title>
<script defer src="../assets/echarts-6.0.0/echarts.min.js"></script>
<style>
:root{--ink:#13241f;--soft:#3c4d48;--muted:#6a7a74;--line:#e3eae6;--canvas:#f3f8f6;--paper:#fff;--teal:#0f766e;--blue:#257de0;}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(900px 420px at 92% -8%,rgba(37,125,224,.12),transparent 70%),var(--canvas);
color:var(--ink);font-family:system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.65;font-size:15px}
.wrap{max-width:1240px;margin:0 auto;padding:22px 24px 64px}
a.back{color:var(--teal);text-decoration:none;font-weight:600;font-size:.92rem}
.hero{background:linear-gradient(132deg,#0a241e 0%,#114a43 52%,#0f766e 100%);color:#eefaf5;border-radius:26px;padding:clamp(28px,4vw,48px);margin-top:14px;
box-shadow:0 26px 60px -34px rgba(8,38,32,.85)}
.eyebrow{display:inline-flex;gap:8px;align-items:center;font-size:13px;color:#cdeee4;background:rgba(255,255,255,.09);border:1px solid rgba(255,255,255,.18);padding:5px 13px;border-radius:999px}
.eyebrow::before{content:"";width:7px;height:7px;border-radius:50%;background:#5ee0bd}
.hero h1{margin:14px 0 8px;font-size:clamp(28px,4.4vw,50px);line-height:1.12;letter-spacing:-.02em;font-weight:800}
.hero p{margin:0;color:#cfe7df;max-width:76ch}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-top:26px}
.kpis div{background:rgba(255,255,255,.07);border:1px solid rgba(255,255,255,.14);border-radius:14px;padding:15px 18px}
.kpis strong{display:block;font-size:clamp(22px,3vw,36px);font-variant-numeric:tabular-nums;letter-spacing:-.02em}
.kpis span{display:block;margin-top:6px;font-size:12.5px;opacity:.88}
h2.sec{margin:38px 0 6px;font-size:1.45rem;letter-spacing:-.01em}
p.sec-sub{margin:0 0 18px;color:var(--muted);font-size:.92rem;max-width:80ch}
.findings{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
.finding{background:var(--paper);border:1px solid var(--line);border-top:4px solid var(--teal);border-radius:16px;padding:17px 19px;box-shadow:0 14px 34px -26px rgba(13,43,37,.5)}
.finding:nth-child(2){border-top-color:var(--blue)} .finding:nth-child(3){border-top-color:#f47230}
.finding b.big{display:block;font-size:1.55rem;color:var(--teal);letter-spacing:-.02em;margin-bottom:4px;font-variant-numeric:tabular-nums}
.finding:nth-child(2) b.big{color:var(--blue)} .finding:nth-child(3) b.big{color:#ea6a22}
.finding h3{margin:0 0 5px;font-size:1.02rem}
.finding p{margin:0;font-size:.88rem;color:var(--soft)}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
.card{background:var(--paper);border:1px solid var(--line);border-radius:18px;box-shadow:0 1px 2px rgba(13,43,37,.05),0 16px 38px -28px rgba(13,43,37,.45);padding:18px 20px}
.card h3{margin:0 0 2px;font-size:1.06rem}
.cap{margin:0 0 10px;font-size:.82rem;color:var(--muted)}
.chart{width:100%;height:330px}
/* —— 规范表格 —— */
.table-wrap{overflow-x:auto;border:1px solid #dfe7e3;border-radius:14px;background:#fff;box-shadow:0 8px 24px -20px rgba(13,43,37,.5);margin:6px 0 8px}
table.std{width:100%;border-collapse:collapse;font-size:13.5px;min-width:560px}
table.std thead th{background:#eef6f3;color:#23423b;font-weight:700;font-size:12.5px;text-align:left;padding:12px 14px;border-bottom:2px solid #d7e5df;white-space:nowrap;position:sticky;top:0}
table.std tbody td{padding:10px 14px;border-bottom:1px solid #eef3f0;vertical-align:middle}
table.std tbody tr:nth-child(even){background:#fafcfb}
table.std tbody tr:hover{background:#f0f9f6}
table.std tbody tr:last-child td{border-bottom:none}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
td.c-idx{color:var(--muted);width:34px}
td.strong,.strong{font-weight:650;color:#102e28}
.strong-teal{color:var(--teal);font-weight:700}
.muted{color:var(--muted);font-size:.82rem}
.fam-tag{display:inline-block;font-size:11.5px;font-weight:600;color:var(--c,#64748b);background:color-mix(in srgb,var(--c,#64748b) 12%,#fff);border:1px solid color-mix(in srgb,var(--c,#64748b) 30%,#fff);padding:2px 9px;border-radius:999px;white-space:nowrap}
.bar-cell{display:flex;align-items:center;gap:10px;min-width:190px}
.bar{flex:1;height:8px;background:#edf3f0;border-radius:99px;overflow:hidden;min-width:90px}
.bar i{display:block;height:100%;border-radius:99px;background:linear-gradient(90deg,#15897d,#37b39c)}
.bar.teal i{background:linear-gradient(90deg,#1b64be,#5aa0f0)}
.bar-pct{font-size:12px;color:var(--soft);font-variant-numeric:tabular-nums;min-width:46px;text-align:right}
.note{font-size:.84rem;color:var(--muted);margin-top:8px}
footer{margin-top:34px;padding-top:18px;border-top:1px solid var(--line);color:var(--muted);font-size:.82rem;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
footer a{color:var(--teal);text-decoration:none}
@media(max-width:980px){.grid2,.grid3,.findings,.kpis{grid-template-columns:1fr 1fr}}
@media(max-width:600px){.grid2,.grid3,.findings,.kpis{grid-template-columns:1fr}.hero h1{font-size:27px}}
</style></head>
<body><div class="wrap">
<a class="back" href="__BACK__">← 招聘分析首页</a>
<header class="hero">
  <span class="eyebrow">技术与需求趋势 · 分析结果 · __DATE__</span>
  <h1>大厂招聘，正在为什么技术和岗位买单？</h1>
  <p>基于 12 家大厂 <strong style="color:#fff">__N__</strong> 条在招 JD（其中 <strong style="color:#fff">__WB__</strong> 条含完整正文）计算的结果：岗位方向、技术技能覆盖、城市格局，以及 2026-12-28 复采对比出的「这几天新增岗位」类型。全部为分析结论，方法见末尾说明。</p>
  <div class="kpis">
    <div><strong>12</strong><span>覆盖大厂来源</span></div>
    <div><strong>__N__</strong><span>在招 JD 样本</span></div>
    <div><strong>__LLM__</strong><span>提到「大模型」的 JD</span></div>
    <div><strong>__AGENT__</strong><span>提到「Agent」的 JD</span></div>
  </div>
</header>

<h2 class="sec">一、核心结论</h2>
<p class="sec-sub">数字均来自下方饼图与规范表格，可在同目录 <code>trend-results.json</code> 复算。</p>
<section class="findings">
  <div class="finding"><b class="big">25.1%</b><h3>大模型已成第一技术关键词</h3><p>7,724 条 JD 提到大模型；Python 19.9%、机器学习 8.4%、深度学习 6.8%、强化学习 4.6%、PyTorch 5.9%，AI 基础技能族覆盖最广。</p></div>
  <div class="finding"><b class="big">18.4%</b><h3>Agent / RAG 工程化需求爆发</h3><p>5,664 条提到 Agent，RAG 5.3%、多模态 8.5%；「Agent 与编排」成为独立技能族，对应 AI Agent 工程师、AI Coding、数字人等新工种。</p></div>
  <div class="finding"><b class="big">140 + 62</b><h3>这几天新增偏商业落地与硬科技</h3><p>对比上期快照新增 140 个岗位（销售/客服 16%、AI 13%、运营 12%）；最近 3 天新发的 62 个里 AI、硬件/芯片/机器人、游戏占比明显升高。</p></div>
  <div class="finding"><b class="big">北京 14,712</b><h3>需求高度集中在头部城市</h3><p>多地点计数下北京断档第一，上海、杭州、深圳、广州构成第二梯队；杭州强在电商/云/AI，深圳强在硬件与跨境。</p></div>
  <div class="finding"><b class="big">12 → 1</b><h3>公司专长分化清晰</h3><p>小米偏汽车/硬件，腾讯/网易偏游戏与内容，阿里/美团偏电商商业化与运营，百度/月暗/MiniMax 偏 AI；新增岗位结构与各自战略一致。</p></div>
  <div class="finding"><b class="big">≈ 1 / 4</b><h3>「数据」是通用底座技能族</h3><p>数据技能族覆盖 54.4% 的 JD，数据分析单技能 25.3% 为全部具体技能第一；SQL 8.1%，数据工程与分析是跨方向通用要求。</p></div>
</section>

<h2 class="sec">二、需求结构：岗位方向、公司与城市</h2>
<p class="sec-sub">三张饼图回答「岗位都分布在哪」；长尾统一并入灰色「其他」，颜色在各图中按类别稳定映射。</p>
<section class="grid3">
  <div class="card"><h3>岗位方向分布</h3><p class="cap">按标题统一归入 14 方向（__N__ 条）</p><div id="chart-dir" class="chart"></div></div>
  <div class="card"><h3>12 家公司 JD 量格局</h3><p class="cap">各来源在招 JD 占比</p><div id="chart-company" class="chart"></div></div>
  <div class="card"><h3>城市需求分布</h3><p class="cap">多地点 JD 在每个城市各计一次</p><div id="chart-city" class="chart"></div></div>
</section>

<h2 class="sec">三、技术趋势：企业在为什么技能付费</h2>
<p class="sec-sub">从 __WB__ 条 JD 正文按技能词典 + 同义词归一匹配；左为技能族覆盖，下表为 TOP 20 具体技能与覆盖率。</p>
<section class="grid2">
  <div class="card"><h3>技能族需求覆盖</h3><p class="cap">一条 JD 命中同族多个技能只计一次</p><div id="chart-family" class="chart"></div></div>
  <div class="card"><h3>TOP 20 具体技术 / 通用技能</h3>
    <div class="table-wrap"><table class="std"><thead><tr><th class="num">#</th><th>技能</th><th>所属技能族</th><th class="num">覆盖 JD</th><th>覆盖率（/正文样本）</th></tr></thead>
    <tbody>__SKILL_ROWS__</tbody></table></div>
  </div>
</section>

<h2 class="sec">四、这几天新增了什么类型的岗位</h2>
<p class="sec-sub">2026-12-28 复采 12 家并与 12-22/25/26 上期快照对比。左：可比 11 家的 140 个新增岗位类型；中：其中发布日期 ≥12-26 的 62 个最新岗位；右：字节按发布时间窗口识别的 83 个近一周新岗（旧字节索引为策展子集，标题 diff 会失真，故用时间口径）。</p>
<section class="grid3">
  <div class="card"><h3>全部新增 · 类型（140）</h3><div id="chart-new" class="chart"></div></div>
  <div class="card"><h3>近 3 天新发 · 类型（62）</h3><div id="chart-recent" class="chart"></div></div>
  <div class="card"><h3>字节近一周新岗 · 类型（83）</h3><div id="chart-byte" class="chart"></div></div>
</section>

<h2 class="sec">五、12 家公司关键结果（规范明细表）</h2>
<p class="sec-sub">「大模型 / Agent」为该公司正文中提到对应技能的 JD 数；「本轮新增」为对比上期快照的新岗位数（字节为发布时间窗口口径）。</p>
<div class="table-wrap"><table class="std">
<thead><tr><th>公司</th><th class="num">在招 JD</th><th>第一大方向（占比）</th><th class="num">大模型 JD</th><th class="num">Agent JD</th><th class="num">本轮新增</th><th class="num">近 3 天</th></tr></thead>
<tbody>__COMP_ROWS__</tbody></table></div>

<h2 class="sec">六、城市 TOP 12</h2>
<div class="table-wrap"><table class="std" style="min-width:480px">
<thead><tr><th class="num">#</th><th>城市</th><th class="num">提及 JD</th><th>占全部 JD 比例 / 相对首位</th></tr></thead>
<tbody>__CITY_ROWS__</tbody></table></div>

<p class="note">口径：数据为 2026-12-22 至 12-28 的在招快照，招聘需求随时间变化；技能为 JD 文本提及率（不等于实际雇佣或技术落地）；占比、样本量与复算数据见同目录 <a href="trend-results.json">trend-results.json</a> 与 <a href="update-diff.json">update-diff.json</a>。分析方法与可持续的多期趋势框架见 <a href="招聘技术与需求趋势分析框架.html">《分析框架（方法手册）》</a>。</p>

<footer><span>大厂招聘技术与需求趋势 · 分析结果 · __DATE__</span><span>12 来源 · __N__ JD · ECharts 离线渲染</span></footer>
</div>

<script id="trend-data" type="application/json">__PIE_DATA__</script>
<script>
window.addEventListener('DOMContentLoaded', function () {
  var D = JSON.parse(document.getElementById('trend-data').textContent);
  function donut(id, data) {
    var c = echarts.init(document.getElementById(id), null, { renderer: 'svg' });
    c.setOption({
      tooltip: { trigger: 'item', textStyle: { fontSize: 12 },
        formatter: function (p) { return p.name + '<br/><b>' + p.value.toLocaleString() + '</b> · ' + p.percent.toFixed(1) + '%'; } },
      legend: { type: 'scroll', bottom: 0, icon: 'circle', itemWidth: 8, itemHeight: 8, textStyle: { fontSize: 10.5, color: '#556662' } },
      series: [{ type: 'pie', radius: ['42%', '68%'], center: ['50%', '45%'],
        itemStyle: { borderColor: '#fff', borderWidth: 2, borderRadius: 5 },
        label: { fontSize: 11, color: '#3a4b47', formatter: '{b}\n{d}%' }, labelLine: { length: 11, length2: 8 },
        data: data }]
    });
    window.addEventListener('resize', function () { c.resize(); });
  }
  donut('chart-dir', D.dir); donut('chart-company', D.company); donut('chart-city', D.city);
  donut('chart-family', D.family); donut('chart-new', D.new); donut('chart-recent', D.recent); donut('chart-byte', D.byte);
});
</script>
</body></html>"""


if __name__ == "__main__":
    r = compute()
    render(r)
