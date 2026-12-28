#!/usr/bin/env python3
"""汇总 12 家公司已发布的 JD 索引，生成「每个来源的分布饼图」交互看板。

数据来源是已提交的 reports/<日期>/*-jd/data/index.json（每行 8~9 个字段，
不依赖本机 gitignore 的原始 checkpoint）。产出：
  reports/<date>/来源岗位分布.html

维度：职位类别（官网）/ 岗位方向（标题统一归类）/ 工作城市 / 发布月份 / 来源内分组。
另含全来源发布月份趋势柱状图（时间序列不用饼图）。

用法：python3 scripts/build_source_distribution_pies.py [--date 2026-12-28]
"""

import argparse
import json
import re
import sys
from collections import Counter, OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_direction_report import classify_direction  # noqa: E402

SNAPSHOT_DEFAULT = "2026-12-28"
APP_JS = ROOT / "scripts" / "source_distribution_app.js"
ECHARTS_REL = "../assets/echarts-6.0.0/echarts.min.js"

# key, 展示名, 索引相对路径（全部是已发布的 JD 阅读分片索引）
SOURCES = [
    ("bytedance", "字节跳动", "reports/2026-12-22/bytedance-jd/data/index.json"),
    ("kuaishou", "快手", "reports/2026-12-22/kuaishou-jd/data/index.json"),
    ("alibaba", "阿里巴巴", "reports/2026-12-25/alibaba-jd/data/index.json"),
    ("baidu", "百度", "reports/2026-12-25/baidu-jd/data/index.json"),
    ("xiaomi", "小米", "reports/2026-12-26/xiaomi-jd/data/index.json"),
    ("tencent", "腾讯", "reports/2026-12-26/tencent-jd/data/index.json"),
    ("netease", "网易", "reports/2026-12-26/netease-jd/data/index.json"),
    ("meituan", "美团", "reports/2026-12-26/meituan-jd/data/index.json"),
    ("jd", "京东", "reports/2026-12-26/jd-jd/data/index.json"),
    ("moonshot", "月之暗面", "reports/2026-12-26/moonshot-jd/data/index.json"),
    ("minimax", "MiniMax", "reports/2026-12-26/minimax-jd/data/index.json"),
    ("pdd", "拼多多", "reports/2026-12-26/pdd-jd/data/index.json"),
]

PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
MONTH_RE = re.compile(r"(\d{4})[-/.](\d{1,2})")

# 标题里强信号的专项方向优先于宽泛桶（修正共享分类器把「嵌入式/游戏客户端」误路由的问题）。
STRONG_SPECIFIC = [
    ("游戏", re.compile(r"游戏|unity|unreal|cocos|ue4|ue5|game", re.I)),
    ("汽车 / 座舱", re.compile(r"汽车|座舱|车载|自动驾驶|智能驾驶|智驾|车联网|三电|底盘|动力电池|电机", re.I)),
    ("硬件 / 芯片 / 机器人", re.compile(
        r"芯片|半导体|硬件|电路|pcb|机器人|具身|人形|fpga|asic|射频|天线|传感器|嵌入式|固件|驱动开发|散热|结构工程师", re.I)),
]


def classify_title(title):
    for label, rex in STRONG_SPECIFIC:
        if rex.search(title or ""):
            return label
    return classify_direction(title or "")


def month_of(value):
    m = MONTH_RE.search(str(value or ""))
    return f"{m.group(1)}-{int(m.group(2)):02d}" if m else ""


def norm_city(value):
    city = str(value or "").strip()
    # 合并「北京 / 北京市」「上海 / 上海市」等同城异写。
    if len(city) > 2 and city.endswith("市"):
        city = city[:-1]
    return city


def top_pairs(counter, cap=8):
    """取前 cap-1 项，其余并入「其他」；若头部已含同名「其他」则合并，避免重名扇区。"""
    items = counter.most_common()
    if len(items) <= cap:
        return [[k, int(v)] for k, v in items]
    head = [[k, int(v)] for k, v in items[: cap - 1]]
    tail = sum(int(v) for _, v in items[cap - 1:])
    for pair in head:
        if pair[0] == "其他":
            pair[1] += tail
            break
    else:
        if tail:
            head.append(["其他", tail])
    return head


def load_rows(rel):
    data = json.loads((ROOT / rel).read_text(encoding="utf-8"))
    return data.get("snapshot", ""), data.get("rows", [])


def aggregate_source(key, name, snapshot, rows):
    cats, dirs, cities, months, groups = (Counter() for _ in range(5))
    for row in rows:
        # 行契约：[key, title, category, speciality, cohort, cities, date, part, publicId?]
        title = str(row[1] or "") if len(row) > 1 else ""
        category = str(row[2] or "").strip() if len(row) > 2 else ""
        group = str(row[4] or "").strip() if len(row) > 4 else ""
        city_list = row[5] if len(row) > 5 else []
        date_value = row[6] if len(row) > 6 else ""

        cats[category or "官网未分类"] += 1
        dirs[classify_title(title)] += 1
        groups[group or "未标注"] += 1
        if isinstance(city_list, (list, tuple)):
            for city in city_list:
                city = norm_city(city)
                if city:
                    cities[city] += 1
        elif isinstance(city_list, str) and city_list.strip():
            cities[norm_city(city_list)] += 1
        month = month_of(date_value)
        months[month or "未标注日期"] += 1

    dims = OrderedDict([
        ("category", top_pairs(cats)),
        ("direction", top_pairs(dirs)),
        ("city", top_pairs(cities)),
        ("month", top_pairs(months)),
        ("cohort", top_pairs(groups)),
    ])
    month_series = OrderedDict(sorted((k, v) for k, v in months.items() if k != "未标注日期"))
    return {
        "key": key, "name": name, "snapshot": snapshot,
        "count": len(rows), "dims": dims,
        "_month_all": month_series,
        "_undated": months.get("未标注日期", 0),
    }


def build_payload(date_label):
    sources = []
    trend_months = Counter()
    undated = 0
    total_rows = 0
    snapshots = []

    for key, name, rel in SOURCES:
        snapshot, rows = load_rows(rel)
        snapshots.append(snapshot)
        src = aggregate_source(key, name, snapshot, rows)
        for month, value in src.pop("_month_all").items():
            trend_months[month] += value
        undated += src.pop("_undated")
        sources.append(src)
        total_rows += len(rows)

    # 总览：直接汇总全部原始行，避免「其他」二次合并误差。
    all_cats, all_dirs, all_cities, all_months, all_groups = (Counter() for _ in range(5))
    for _, _, rel in SOURCES:
        _, rows = load_rows(rel)
        for row in rows:
            all_cats[str(row[2] or "").strip() or "官网未分类"] += 1
            all_dirs[classify_title(str(row[1] or ""))] += 1
            group = str(row[4] or "").strip() if len(row) > 4 else ""
            all_groups[group or "未标注"] += 1
            city_list = row[5] if len(row) > 5 else []
            if isinstance(city_list, (list, tuple)):
                for city in city_list:
                    city = norm_city(city)
                    if city:
                        all_cities[city] += 1
            month = month_of(row[6] if len(row) > 6 else "")
            all_months[month or "未标注日期"] += 1

    overall = {
        "count": total_rows,
        "dims": {
            "category": top_pairs(all_cats),
            "direction": top_pairs(all_dirs),
            "city": top_pairs(all_cities),
            "month": top_pairs(all_months),
            "cohort": top_pairs(all_groups),
        },
    }

    # 每个维度的稳定颜色种子：总览该维度前 7 个实体名。
    color_seeds = {dim: [name for name, _ in overall["dims"][dim] if name != "其他"][:7]
                   for dim in ("category", "direction", "city", "month", "cohort")}

    # 趋势只展开最近 6 个月，更早（含 2018 年起的常青岗原始发布时间）合并为一栏。
    months_sorted = sorted(trend_months)
    recent = months_sorted[-6:]
    trend_rows = []
    if recent:
        cutoff = recent[0]
        older = sum(v for m, v in trend_months.items() if m < cutoff)
        if older:
            trend_rows.append([f"{cutoff} 之前", older])
        trend_rows.extend([[m, trend_months[m]] for m in recent])
    trend = {"months": trend_rows, "undated": undated}
    payload = {
        "generated": date_label,
        "palette": PALETTE,
        "colorSeeds": color_seeds,
        "sources": sources,
        "overall": overall,
        "trend": trend,
        "snapshotRange": f"{min(s for s in snapshots if s)} ~ {max(s for s in snapshots if s)}",
    }
    return payload


CSS = """
:root{--ink:#16201d;--ink-soft:#3a4b47;--muted:#66756f;--line:#e2eae6;--canvas:#f4f8f6;--paper:#fff;
--accent:#0f766e;--blue:#257de0;--radius:18px;--shadow:0 1px 2px rgba(13,43,37,.05),0 14px 34px -24px rgba(13,43,37,.35);}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(900px 420px at 90% -8%,rgba(37,125,224,.12),transparent 70%),var(--canvas);
color:var(--ink);font-family:system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.6;}
.wrap{max-width:1280px;margin:0 auto;padding:22px 24px 64px}
a.back{display:inline-block;margin-bottom:14px;color:var(--accent);text-decoration:none;font-size:.92rem;font-weight:600}
.hero{background:linear-gradient(132deg,#0c2a24 0%,#12504a 52%,#0f766e 100%);color:#f2fbf7;border-radius:26px;
padding:clamp(26px,4vw,46px);box-shadow:0 26px 60px -34px rgba(8,38,32,.85),inset 0 1px 0 rgba(255,255,255,.08)}
.eyebrow{display:inline-flex;gap:8px;align-items:center;font-size:13px;color:#cdeee4;background:rgba(255,255,255,.09);
border:1px solid rgba(255,255,255,.18);padding:5px 13px;border-radius:999px}
.eyebrow::before{content:"";width:7px;height:7px;border-radius:50%;background:#5ee0bd;box-shadow:0 0 0 4px rgba(126,224,189,.18)}
.hero h1{margin:14px 0 6px;font-size:clamp(30px,4.4vw,52px);line-height:1.1;letter-spacing:-.03em;font-weight:800}
.hero p.sub{margin:0;color:#cfe7df;font-size:clamp(14px,1.6vw,18px);max-width:70ch}
.kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-top:26px}
.kpis div{background:rgba(255,255,255,.07);border:1px solid rgba(255,255,255,.14);border-radius:14px;padding:14px 18px}
.kpis strong{display:block;font-size:clamp(24px,3.2vw,38px);line-height:1.05;letter-spacing:-.03em;font-variant-numeric:tabular-nums}
.kpis span{display:block;margin-top:6px;font-size:13px;opacity:.88}
.controls{position:sticky;top:0;z-index:20;display:flex;flex-wrap:wrap;gap:12px;align-items:center;
margin:22px 0 18px;padding:12px 14px;background:rgba(255,255,255,.92);backdrop-filter:blur(8px);
border:1px solid var(--line);border-radius:16px;box-shadow:var(--shadow)}
.tabs{display:flex;flex-wrap:wrap;gap:6px}
.dim-tab{border:1px solid var(--line);background:var(--paper);color:var(--ink-soft);font:inherit;font-size:.88rem;font-weight:600;
padding:7px 14px;border-radius:999px;cursor:pointer;transition:all .15s}
.dim-tab:hover{border-color:var(--accent);color:var(--accent)}
.dim-tab.active{background:var(--accent);border-color:var(--accent);color:#fff}
.controls select{margin-left:auto;font:inherit;font-size:.9rem;padding:8px 12px;border:1px solid var(--line);
border-radius:10px;background:var(--paper);color:var(--ink);max-width:260px}
.note{font-size:.8rem;color:var(--muted);flex-basis:100%;margin:2px 2px 0}
.detail{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(280px,.85fr);gap:16px;align-items:stretch;scroll-margin-top:150px}
.card{background:var(--paper);border:1px solid var(--line);border-radius:var(--radius);box-shadow:var(--shadow);padding:18px 20px}
.card h2{margin:0 0 2px;font-size:1.12rem}
.card .cap{margin:0 0 10px;font-size:.82rem;color:var(--muted)}
#hero-pie{width:100%;height:440px}
.rank{list-style:none;margin:6px 0 0;padding:0;display:flex;flex-direction:column;gap:9px}
.rank li{display:grid;grid-template-columns:minmax(110px,150px) 1fr auto;gap:10px;align-items:center;font-size:.86rem}
.rank-name{display:inline-flex;align-items:center;gap:7px;color:var(--ink-soft);min-width:0}
.rank-name i{width:9px;height:9px;border-radius:3px;flex:none}
.rank-bar{height:8px;background:#eef3f0;border-radius:99px;overflow:hidden}
.rank-bar b{display:block;height:100%;border-radius:99px}
.rank-val{display:inline-flex;gap:7px;align-items:baseline;font-variant-numeric:tabular-nums}
.rank-val b{font-size:.9rem}.rank-val small{color:var(--muted);font-size:.76rem;min-width:42px;text-align:right}
details.table-view{margin-top:14px}
details.table-view summary{cursor:pointer;font-size:.85rem;font-weight:600;color:var(--accent)}
.table-wrap{max-height:320px;overflow:auto;margin-top:8px;border:1px solid var(--line);border-radius:10px}
table{border-collapse:collapse;width:100%;font-size:.84rem}
th,td{padding:7px 12px;border-bottom:1px solid var(--line);text-align:left;white-space:nowrap}
th{position:sticky;top:0;background:#f1f7f4;color:var(--ink-soft);font-weight:700}
td:last-child,th:last-child{text-align:right;font-variant-numeric:tabular-nums}
.section-title{margin:34px 0 4px;font-size:1.35rem;letter-spacing:-.01em}
.section-sub{margin:0 0 16px;color:var(--muted);font-size:.9rem}
.mini-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}
.mini-card{text-align:left;font:inherit;cursor:pointer;background:var(--paper);border:1px solid var(--line);
border-radius:16px;box-shadow:var(--shadow);padding:14px 14px 6px;transition:transform .15s,border-color .15s}
.mini-card:hover{transform:translateY(-2px);border-color:var(--accent)}
.mini-head{display:flex;justify-content:space-between;gap:8px;align-items:baseline}
.mini-head b{font-size:.98rem}
.mini-head em{font-style:normal;font-size:.74rem;color:var(--muted);white-space:nowrap}
.mini-chart{display:block;width:100%;height:210px}
.trend-card{margin-top:16px}
#trend-chart{width:100%;height:340px}
.method{margin-top:30px;font-size:.86rem;color:var(--ink-soft)}
.method ul{padding-left:20px}.method li{margin:5px 0}
.method a{color:var(--accent)}
footer{margin-top:26px;color:var(--muted);font-size:.8rem;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
@media(max-width:1020px){.mini-grid{grid-template-columns:repeat(2,1fr)}.detail{grid-template-columns:1fr}.kpis{grid-template-columns:repeat(2,1fr)}}
@media(max-width:640px){.mini-grid{grid-template-columns:1fr}.controls select{margin-left:0;width:100%}#hero-pie{height:360px}.rank li{grid-template-columns:120px 1fr auto}}
"""


def build_html(payload, date_label):
    data_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    app_js = APP_JS.read_text(encoding="utf-8")
    total = payload["overall"]["count"]
    n_sources = len(payload["sources"])
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>各来源岗位分布饼图 · {date_label}</title>
<meta name="description" content="{n_sources} 家招聘来源 {total:,} 条 JD 的类别、方向、城市与月份分布饼图。">
<style>{CSS}</style>
<script defer src="{ECHARTS_REL}"></script>
</head>
<body>
<div class="wrap">
  <a class="back" href="../../index.html">← 招聘分析首页</a>
  <header class="hero">
    <span class="eyebrow">来源岗位分布 · {date_label} 汇总</span>
    <h1>每家来源，都在招什么岗位</h1>
    <p class="sub">{n_sources} 个招聘来源、{total:,} 条完整 JD 索引：用饼图看职位类别、岗位方向、城市与发布月份结构；点任意来源卡片可下钻。</p>
    <div class="kpis">
      <div><strong>{n_sources}</strong><span>招聘来源（公司专题）</span></div>
      <div><strong>{total:,}</strong><span>汇总 JD 索引（条）</span></div>
      <div><strong>5</strong><span>分布维度（可切换）</span></div>
      <div><strong>{payload['snapshotRange']}</strong><span>各来源快照日期范围</span></div>
    </div>
  </header>

  <div class="controls" role="group" aria-label="分布维度与来源筛选">
    <div class="tabs" id="dim-tabs"></div>
    <select id="source-select" aria-label="选择来源">
      <option value="all">全部来源汇总</option>
    </select>
    <p class="note">*默认的「岗位方向」是跨来源统一关键词归类（同一 JD 只归一个方向，强专项优先），适合横向比较；「官网职位类别」沿用各家自己的 taxonomy（如研发/技术类/技术含义相近），更适合选中单个来源后查看。「来源内分组」是各专题阅读器第 5 个字段，口径不一。每个饼图取前 7 项，其余并入「其他」。</p>
  </div>

  <section class="detail" id="detail">
    <div class="card">
      <h2 id="hero-title">分布</h2>
      <p class="cap" id="hero-sub"></p>
      <div id="hero-pie" role="img" aria-label="所选维度的饼图"></div>
      <details class="table-view">
        <summary>查看数据表（无障碍视图）</summary>
        <div class="table-wrap"><table id="data-table"></table></div>
      </details>
    </div>
    <div class="card">
      <h2>占比排行</h2>
      <p class="cap">颜色与左侧饼图、下方各来源小图一致；长尾项统一为灰色。</p>
      <ul class="rank" id="rank-list"></ul>
    </div>
  </section>

  <h2 class="section-title">每个来源一张饼图</h2>
  <p class="section-sub">同一维度下，同一类别在所有饼图中使用同一颜色；点击卡片在上方下钻该来源。</p>
  <section class="mini-grid" id="mini-grid" aria-label="各来源分布饼图"></section>

  <h2 class="section-title">招聘岗位的时间趋势</h2>
  <p class="section-sub">按每条 JD 的发布/更新月份统计快照内仍在招的岗位；展开最近 6 个月，更早（最早可到 2018 年的常青岗原始发布日期）合并为「之前」。这是「在招岗位的时间结构」，不等同于跨期市场趋势——真正的趋势需要同一来源多期快照对比。美团 3,413 条索引未带日期，计入下方口径但不进时间轴。</p>
  <section class="card trend-card"><div id="trend-chart" role="img" aria-label="发布月份趋势柱状图"></div></section>

  <section class="card method">
    <h2>数据口径</h2>
    <ul>
      <li>数据来自仓库已发布的 12 个双栏 JD 索引（<code>reports/&lt;日期&gt;/*-jd/data/index.json</code>），合计 {total:,} 条；不依赖本机未入库的原始 checkpoint。</li>
      <li>「职位类别」直接采用各官网/专题字段；「岗位方向」由标题按 14 个统一方向做关键词归类（强专项：游戏、汽车/座舱、硬件/芯片/机器人优先匹配），同一 JD 只归一个方向。</li>
      <li>城市统计中多地点 JD 在每个城市各计一次，并合并「北京/北京市」等同城异写；月份从日期字段解析，{payload['trend']['undated']:,} 条无日期（主要是美团索引未含日期字段）不进入时间轴；早于近 6 个月的日期合并为一栏。</li>
      <li>各来源快照日期为 {payload['snapshotRange']}，跨来源数量对比受采集日期与去重口径影响；拼多多仅含校招 35 条，月之暗面/MiniMax 为 ATS 门户样本。</li>
    </ul>
    <p>返回 <a href="../../index.html">招聘分析首页</a> 或查看各公司独立专题与 JD 阅读器。</p>
  </section>

  <footer><span>各来源岗位分布饼图 · 汇总 {date_label}</span><span>12 个来源 · {total:,} 条 JD · ECharts 离线渲染</span></footer>
</div>

<script id="distribution-data" type="application/json">{data_json}</script>
<script>{app_js}</script>
</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=SNAPSHOT_DEFAULT)
    args = parser.parse_args()
    payload = build_payload(args.date)
    out = ROOT / "reports" / args.date / "来源岗位分布.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build_html(payload, args.date), encoding="utf-8")
    print(f"来源 {len(payload['sources'])} · JD {payload['overall']['count']:,}")
    for s in payload["sources"]:
        print(f"  {s['name']:6} {s['count']:6,}  snapshot={s['snapshot']}")
    print(f"报告 → {out.relative_to(ROOT)}（{out.stat().st_size // 1024} KB）")


if __name__ == "__main__":
    main()
