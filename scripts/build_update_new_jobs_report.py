#!/usr/bin/env python3
"""构建 2026-12-28 全大厂招聘数据更新报告：这几天新增了什么类型的岗位。

输入：
  reports/2026-12-28/update-diff.json           （scripts/diff_source_updates.py 产出）
  reports/2026-12-28-bytedance-recent.json       （字节按发布时间窗口的新增，单独口径）
产出：
  reports/2026-12-28/招聘数据更新-新增岗位类型.html
"""

import html
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATE = "2026-12-28"
DIFF = ROOT / "reports" / DATE / "update-diff.json"
BYTE_RECENT = ROOT / "reports" / DATE / "bytedance-recent.json"
OUT = ROOT / "reports" / DATE / "招聘数据更新-新增岗位类型.html"

PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
DIR_COLOR = {
    "算法 / AI / 大模型": "#257de0", "运营": "#f47230", "销售 / 客服": "#00b894",
    "产品": "#f2a600", "硬件 / 芯片 / 机器人": "#ee7fac", "职能 / 支持": "#008a17",
    "市场 / 品牌 / 公关": "#6a4ce2", "游戏": "#ec4647", "汽车 / 座舱": "#0ea5e9",
    "设计 / 创意": "#d946ef", "测试 / 质量 / 安全": "#64748b", "后端 / 服务端": "#0d9488",
    "前端 / 客户端 / 移动端": "#7c3aed", "数据 / 大数据": "#0891b2", "其他": "#c6cfcb",
}


def esc(v):
    return html.escape(str(v if v is not None else ""))


def cap_pairs(counter, cap=8):
    items = counter.most_common()
    if len(items) <= cap:
        return items
    head = items[: cap - 1]
    tail = sum(n for _, n in items[cap - 1:])
    for i, (k, n) in enumerate(head):
        if k == "其他":
            head[i] = (k, n + tail)
            break
    else:
        head.append(("其他", tail))
    return head


def donut_data(pairs):
    return [{"name": k, "value": n,
              "itemStyle": {"color": DIR_COLOR.get(k, PALETTE[i % len(PALETTE)]) if k != "其他" else "#c6cfcb"}}
            for i, (k, n) in enumerate(pairs)]


def main():
    diff = json.loads(DIFF.read_text(encoding="utf-8"))
    byte_recent = json.loads(BYTE_RECENT.read_text(encoding="utf-8")) if BYTE_RECENT.exists() else None

    sources = [s for s in diff["sources"] if s.get("available")]
    comparable = [s for s in sources if s["name"] != "字节跳动"]

    all_items, recent_items = [], []
    for s in comparable:
        for it in s.get("new_items", []):
            it = dict(it)
            it["_src"] = s["name"]
            all_items.append(it)
            if it.get("recent"):
                recent_items.append(it)

    dir_all = Counter(i["direction"] for i in all_items)
    dir_recent = Counter(i["direction"] for i in recent_items)
    dir_byte = Counter(i["direction"] for i in byte_recent["items"]) if byte_recent else Counter()

    company_new = sorted(((s["name"], s["new_count"], s.get("recent_count", 0))
                         for s in comparable if s["new_count"]), key=lambda x: -x[1])

    chart_payload = {
        "allDonut": donut_data(cap_pairs(dir_all)),
        "recentDonut": donut_data(cap_pairs(dir_recent)),
        "byteDonut": donut_data(cap_pairs(dir_byte)),
        "companyBar": {"names": [c[0] for c in company_new],
                       "new": [c[1] for c in company_new],
                       "recent": [c[2] for c in company_new]},
    }

    total_new = len(all_items)
    total_recent = len(recent_items)
    byte_n = byte_recent["count"] if byte_recent else 0

    # —— 服务端渲染各来源明细卡片 ——
    cards = []
    for s in sorted(comparable, key=lambda x: -x["new_count"]):
        items = s.get("new_items", [])
        if not items:
            continue
        dc = Counter(i["direction"] for i in items)
        chips = "".join(
            f'<span class="chip" style="--c:{DIR_COLOR.get(d, "#9aa9a5")}">'
            f'<i style="background:{DIR_COLOR.get(d, "#9aa9a5")}"></i>{esc(d)} <b>{n}</b></span>'
            for d, n in dc.most_common(8))
        rows = []
        for it in items:
            cities = "/".join(it.get("cities", [])[:2])
            date = it.get("date") or "—"
            title = esc(it["title"])
            if it.get("url"):
                title = f'<a href="{esc(it["url"])}" target="_blank" rel="noopener">{title} ↗</a>'
            rows.append(
                f"<tr><td class='t-title'>{title}</td>"
                f"<td><span class='tag' style='color:{DIR_COLOR.get(it['direction'], '#555')};'>&bull; {esc(it['direction'])}</span></td>"
                f"<td class='num'>{esc(date)}</td><td class='muted'>{esc(cities)}</td></tr>")
        cards.append(f"""
        <details class="src-card" {'open' if s['new_count'] >= 8 else ''}>
          <summary><span class="src-name">{esc(s['name'])}</span>
            <span class="src-meta">新增 <b>{s['new_count']}</b> · 近3天日期 <b>{s.get('recent_count',0)}</b>
            · 新采集 {s['fresh_count']:,} / 旧基线 {s['old_count']:,}</span></summary>
          <div class="chips">{chips}</div>
          <div class="table-wrap"><table><thead><tr><th>新增岗位标题</th><th>类型</th><th>发布日期</th><th>城市</th></tr></thead>
          <tbody>{''.join(rows)}</tbody></table></div>
        </details>""")

    byte_examples = ""
    if byte_recent:
        brows = []
        for it in byte_recent["items"]:
            brows.append(
                f"<tr><td class='t-title'>{esc(it['title'])}</td>"
                f"<td><span class='tag' style='color:{DIR_COLOR.get(it['direction'],'#555')};'>&bull; {esc(it['direction'])}</span></td>"
                f"<td class='num'>{esc(it['date'])}</td></tr>")
        byte_examples = f"""
        <div class="card byte-card">
          <h3>字节跳动 · 按发布时间识别的真正新岗（{byte_n} 个，窗口 ≥ 2026-12-22）</h3>
          <p class="cap">字节旧 JD 索引是策展子集（9,332），与新抓全量（10,000）做标题 diff 会虚高到 1,334；
          因此字节改用原始 <code>publish_time</code> 时间窗口。下方为该窗口内岗位，类型见左图。</p>
          <div class="table-wrap tall"><table><thead><tr><th>岗位</th><th>类型</th><th>发布日期</th></tr></thead>
          <tbody>{''.join(brows)}</tbody></table></div>
        </div>"""

    html_doc = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>招聘数据更新 · 这几天新增了什么岗位 · {DATE}</title>
<script defer src="../assets/echarts-6.0.0/echarts.min.js"></script>
<style>
:root{{--ink:#16201d;--soft:#3a4b47;--muted:#66756f;--line:#e2eae6;--canvas:#f4f8f6;--paper:#fff;--accent:#0f766e;}}
*{{box-sizing:border-box}}
body{{margin:0;background:radial-gradient(900px 420px at 90% -8%,rgba(37,125,224,.12),transparent 70%),var(--canvas);
color:var(--ink);font-family:system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.6;}}
.wrap{{max-width:1240px;margin:0 auto;padding:22px 24px 60px}}
a.back{{color:var(--accent);text-decoration:none;font-weight:600;font-size:.92rem}}
.hero{{background:linear-gradient(132deg,#0c2a24 0%,#12504a 52%,#0f766e 100%);color:#f2fbf7;border-radius:26px;
padding:clamp(26px,4vw,46px);margin-top:14px;box-shadow:0 26px 60px -34px rgba(8,38,32,.85)}}
.eyebrow{{display:inline-flex;gap:8px;align-items:center;font-size:13px;color:#cdeee4;background:rgba(255,255,255,.09);
border:1px solid rgba(255,255,255,.18);padding:5px 13px;border-radius:999px}}
.eyebrow::before{{content:"";width:7px;height:7px;border-radius:50%;background:#5ee0bd}}
.hero h1{{margin:14px 0 6px;font-size:clamp(28px,4.2vw,48px);line-height:1.12;letter-spacing:-.02em;font-weight:800}}
.hero p{{margin:0;color:#cfe7df;max-width:74ch}}
.kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-top:26px}}
.kpis div{{background:rgba(255,255,255,.07);border:1px solid rgba(255,255,255,.14);border-radius:14px;padding:14px 18px}}
.kpis strong{{display:block;font-size:clamp(22px,3vw,34px);font-variant-numeric:tabular-nums;letter-spacing:-.02em}}
.kpis span{{display:block;margin-top:6px;font-size:12.5px;opacity:.88}}
h2.sec{{margin:34px 0 4px;font-size:1.4rem}}
p.sec-sub{{margin:0 0 16px;color:var(--muted);font-size:.92rem}}
.grid2{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}
.grid3{{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}}
.card{{background:var(--paper);border:1px solid var(--line);border-radius:18px;box-shadow:0 1px 2px rgba(13,43,37,.05),0 14px 34px -24px rgba(13,43,37,.35);padding:18px 20px}}
.card h3{{margin:0 0 2px;font-size:1.05rem}}
.cap{{margin:0 0 8px;font-size:.82rem;color:var(--muted)}}
.chart{{width:100%;height:340px}}
.chart.tall{{height:420px}}
.findings{{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin:18px 0 4px}}
.findings div{{background:var(--paper);border:1px solid var(--line);border-left:4px solid var(--accent);border-radius:14px;padding:15px 18px;box-shadow:var(--shadow,0 14px 34px -24px rgba(13,43,37,.35))}}
.findings b{{color:var(--accent)}}
.src-card{{background:var(--paper);border:1px solid var(--line);border-radius:16px;margin:12px 0;padding:0 18px;box-shadow:0 10px 26px -22px rgba(13,43,37,.4)}}
.src-card summary{{cursor:pointer;list-style:none;display:flex;flex-wrap:wrap;gap:10px;align-items:baseline;padding:15px 0;font-size:1.02rem}}
.src-card summary::-webkit-details-marker{{display:none}}
.src-name{{font-weight:800;font-size:1.08rem}}
.src-meta{{color:var(--muted);font-size:.84rem}}
.src-meta b{{color:var(--ink)}}
.chips{{display:flex;flex-wrap:wrap;gap:8px;margin:4px 0 12px}}
.chip{{display:inline-flex;align-items:center;gap:6px;font-size:.8rem;background:#f3f7f5;border:1px solid var(--line);border-radius:999px;padding:4px 11px;color:var(--soft)}}
.chip i{{width:8px;height:8px;border-radius:3px}}
.chip b{{font-variant-numeric:tabular-nums}}
.table-wrap{{overflow:auto;border:1px solid var(--line);border-radius:10px;margin-bottom:14px}}
.table-wrap.tall{{max-height:560px}}
table{{border-collapse:collapse;width:100%;font-size:.85rem}}
th,td{{padding:8px 12px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}}
th{{position:sticky;top:0;background:#f1f7f4;color:var(--soft);font-weight:700;z-index:1}}
td.num{{white-space:nowrap;font-variant-numeric:tabular-nums;color:var(--soft)}}
td.muted{{color:var(--muted);white-space:nowrap}}
.t-title{{min-width:260px}}
.t-title a{{color:var(--ink);text-decoration:none}}
.t-title a:hover{{color:var(--accent);text-decoration:underline}}
.tag{{white-space:nowrap;font-size:.8rem}}
.method{{font-size:.86rem;color:var(--soft)}}
.method li{{margin:6px 0}}
footer{{margin-top:28px;color:var(--muted);font-size:.8rem;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}}
@media(max-width:960px){{.grid2,.grid3,.findings,.kpis{{grid-template-columns:1fr}}}}
</style></head>
<body><div class="wrap">
<a class="back" href="../../index.html">← 招聘分析首页</a>
<header class="hero">
  <span class="eyebrow">全大厂数据更新 · {DATE}</span>
  <h1>这几天，大厂新增了什么岗位？</h1>
  <p>重新拉取 12 家招聘官网，与 2026-12-22 / 25 / 26 的上次快照逐项对比：{total_new} 个新岗位标题、其中 {total_recent} 个发布日期就在最近 3 天；字节因基线口径单独按发布时间统计 {byte_n} 个。用饼图看新增岗位的类型结构。</p>
  <div class="kpis">
    <div><strong>12</strong><span>更新的招聘来源</span></div>
    <div><strong>{total_new}</strong><span>可比来源新增岗位（标题级 diff）</span></div>
    <div><strong>{total_recent}</strong><span>发布日期 ≥ 12-26 的新岗</span></div>
    <div><strong>{byte_n}</strong><span>字节近一周真正新发（时间窗口）</span></div>
  </div>
</header>

<section class="findings">
  <div><b>AI 仍是最强技术主线</b><p>近 3 天严格新发的 {total_recent} 个岗位中，算法 / AI / 大模型 8 个居技术类第一；若拉长到快照 diff 的 {total_new} 个，AI 方向 18 个（13%），仅次于销售/客服与运营类商业岗。</p></div>
  <div><b>新增明显偏商业化与一线</b><p>整个 diff 口径里销售/客服 23（16%）、运营 17（12%），阿里一家就贡献 81 个新增且大量是 1688 大客户经理、淘宝闪购商家/物流运营、阿里云销售运营。</p></div>
  <div><b>硬科技与游戏在新鲜尾部更突出</b><p>最近 3 天的新岗里硬件/芯片/机器人 6 个（10%）、游戏 5 个，占比明显高于整体 diff——新放出的技术岗更集中在芯片、Agent、数字人、游戏策划。</p></div>
</section>

<h2 class="sec">新增岗位类型饼图</h2>
<p class="sec-sub">左：11 家可比来源相对上次快照的全部新增；右：其中发布日期在 2026-12-26 之后的「最新鲜」岗位。切片取前 7 类，其余并入「其他」。</p>
<section class="grid2">
  <div class="card"><h3>全部新增 · 类型分布（{total_new}）</h3><p class="cap">标题级快照 diff，含近期新放出与重新上架的岗位名。</p><div id="chart-all" class="chart"></div></div>
  <div class="card"><h3>近 3 天发布 · 类型分布（{total_recent}）</h3><p class="cap">只统计带明确发布日期且 ≥ 2026-12-26 的岗位。</p><div id="chart-recent" class="chart"></div></div>
</section>

<h2 class="sec">各来源新增数量</h2>
<p class="sec-sub">阿里巴巴本轮新增最多（81），其次小米、美团、腾讯、网易；京东、快手本轮零新增。字节因口径不同见下方专卡。</p>
<section class="card"><div id="chart-company" class="chart"></div></section>

<h2 class="sec">字节跳动专口：按发布时间识别新岗</h2>
{byte_examples}
<section class="grid2" style="margin-top:16px">
  <div class="card"><h3>字节近一周新岗类型（{byte_n}）</h3><div id="chart-byte" class="chart"></div></div>
  <div class="card method"><h3>为什么字节单独算？</h3>
    <p class="cap">旧的字节 JD 索引是《字节岗位需求与门槛》使用的策展子集（9,332 条，含方向二次归类）；本次公开接口全量为 10,000 条且含海外岗。直接做标题集合 diff 会得到 1,334 个「差异」，其中绝大多数是过去未纳入阅读器的存量岗，而非这几天新发。</p>
    <p class="cap">因此字节改用原始 <code>publish_time</code>：只保留 ≥ 2026-12-22 发布的 {byte_n} 个岗位，这是可核验的「近一周真正新发布」口径。其余公司的旧索引与新 checkpoint 同口径，使用快照 diff。</p>
  </div>
</section>

<h2 class="sec">各来源新增岗位明细</h2>
<p class="sec-sub">点击展开每家的新岗位标题、归类、发布日期、城市与官网链接；标签颜色对应岗位类型。</p>
{''.join(cards)}

<section class="card method" style="margin-top:22px">
  <h2>数据口径与注意事项</h2>
  <ul>
    <li><b>更新方式</b>：2026-12-28 用 ego-browser 复用各官网会话/匿名同源接口重新拉取 12 家；百度/阿里为在本仓库全新复采（旧 checkpoint 已归档为 <code>checkpoint.20261225.bak.json</code>），其余 8 家修正采集器根目录（原硬编码到另一检出 <code>/Users/zhaojian/code/boss-analysis</code>）后复采；快手无自动更新器，沿用 12-22 快照故新增为 0。</li>
    <li><b>新增判定</b>：新 checkpoint 的岗位标题做 NFKC/大小写/标点归一后，与已发布旧 JD 索引的标题集合比对；标题变化的重新上架岗也会算作「新标题」，因此数字代表「新出现的岗位名/岗位」，不等同于公司净增编制。</li>
    <li><b>「近 3 天」子集</b>只包含带可解析发布日期且 ≥ 2026-12-26 的记录；美团索引不含日期字段（3,413 条），其 16 个新增无法进入日期子集。</li>
    <li><b>样本权重</b>：拼多多仅 36 条校招、月之暗面 114、MiniMax 328，新增 1–3 个的随机波动大；阿里/小米/腾讯/网易的新增更能反映短期方向。</li>
    <li>岗位类型由标题按统一 14 方向关键词归类（强专项：游戏、汽车/座舱、硬件/芯片/机器人优先），「其他」为标题不含强信号的岗位，多为综合/职能/海外岗。</li>
  </ul>
  <p>返回 <a href="../../index.html">招聘分析首页</a> 或查看 <a href="来源岗位分布.html">12 家来源分布饼图（2026-12-28）</a>。</p>
</section>

<footer><span>招聘数据更新 · 新增岗位类型 · {DATE}</span><span>12 家来源 · 对比 12-22/25/26 快照 · ECharts 离线渲染</span></footer>
</div>

<script id="chart-data" type="application/json">{json.dumps(chart_payload, ensure_ascii=False, separators=(',',':')).replace('<','\\u003c')}</script>
<script>
window.addEventListener('DOMContentLoaded', function () {{
  var D = JSON.parse(document.getElementById('chart-data').textContent);
  var PALETTE = {json.dumps(PALETTE)};
  function base() {{ return {{ color: PALETTE, tooltip: {{ trigger: 'item', textStyle: {{ fontSize: 12 }} }} }}; }}
  function donut(el, data) {{
    var c = echarts.init(document.getElementById(el), null, {{ renderer: 'svg' }});
    c.setOption({{
      color: PALETTE,
      tooltip: {{ trigger: 'item', formatter: function(p){{ return p.name + '<br/><b>' + p.value + '</b> 个 · ' + p.percent.toFixed(1) + '%'; }} }},
      legend: {{ type: 'scroll', bottom: 0, icon: 'circle', textStyle: {{ fontSize: 11, color: '#556662' }} }},
      series: [{{ type: 'pie', radius: ['42%','68%'], center: ['50%','46%'],
        itemStyle: {{ borderColor: '#fff', borderWidth: 2, borderRadius: 5 }},
        label: {{ fontSize: 11, color: '#3a4b47', formatter: '{{b}}\\n{{d}}%' }}, labelLine: {{ length: 12, length2: 8 }},
        data: data }}]
    }});
    window.addEventListener('resize', function(){{ c.resize(); }});
  }}
  donut('chart-all', D.allDonut);
  donut('chart-recent', D.recentDonut);
  donut('chart-byte', D.byteDonut);
  var bc = echarts.init(document.getElementById('chart-company'), null, {{ renderer: 'svg' }});
  bc.setOption({{
    color: ['#0f766e', '#257de0'],
    tooltip: {{ trigger: 'axis', axisPointer: {{ type: 'shadow' }} }},
    legend: {{ top: 0, data: ['快照 diff 新增', '其中近 3 天日期'] }},
    grid: {{ left: 70, right: 24, top: 40, bottom: 30 }},
    xAxis: {{ type: 'value', splitLine: {{ lineStyle: {{ color: '#e7e7e7' }} }}, axisLabel: {{ color: '#666' }} }},
    yAxis: {{ type: 'category', data: D.companyBar.names.slice().reverse(), axisLine: {{ lineStyle: {{ color: '#c2c2c2' }} }}, axisLabel: {{ color: '#3a4b47', fontSize: 12 }} }},
    series: [
      {{ name: '快照 diff 新增', type: 'bar', data: D.companyBar.new.slice().reverse(), barMaxWidth: 16,
         itemStyle: {{ borderRadius: [0,5,5,0] }}, label: {{ show: true, position: 'right', fontSize: 11 }} }},
      {{ name: '其中近 3 天日期', type: 'bar', data: D.companyBar.recent.slice().reverse(), barMaxWidth: 16,
         itemStyle: {{ borderRadius: [0,5,5,0] }} }}
    ]
  }});
  window.addEventListener('resize', function(){{ bc.resize(); }});
}});
</script>
</body></html>"""
    OUT.write_text(html_doc, encoding="utf-8")
    print(f"报告 → {OUT.relative_to(ROOT)}（{OUT.stat().st_size//1024} KB）")
    print(f"可比新增 {total_new} · 近3天 {total_recent} · 字节 {byte_n} · 来源卡片 {len(cards)}")


if __name__ == "__main__":
    main()
