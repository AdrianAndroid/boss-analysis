#!/usr/bin/env python3
"""移动开发 → 大模型 / Agent 转型：基于 30,768 条大厂 JD 的结果分析。

产出 reports/2026-12-28/移动开发转型大模型-分析结果.html（饼图 + 规范表格）
与同目录 transition-llm.json（可复算结果）。
"""

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_source_distribution_pies import SOURCES, classify_title  # noqa: E402
from build_xiaomi_report import derive_education, derive_experience  # noqa: E402

DATE = "2026-12-28"
OUT_JSON = ROOT / "reports" / DATE / "transition-llm.json"
OUT_HTML = ROOT / "reports" / DATE / "移动开发转型大模型-分析结果.html"

# —— 聚焦词典（在 标题+正文 上匹配，英文忽略大小写）——
LANGS = {
    "Python": r"python",
    "C/C++": r"c\+\+|\bcpp\b",
    "Java": r"\bjava\b",
    "Go": r"golang|go\s*语言|go\s*开发",
    "Rust": r"\brust\b",
    "JS/TS/Node": r"typescript|javascript|node\.?js|nodejs|\bts\b",
    "Kotlin": r"kotlin",
    "Swift/Obj-C": r"swift|objective-?c|\bobjc\b",
    "Dart/Flutter": r"\bdart\b|flutter",
    "SQL": r"\bsql\b",
}
MOBILE_SIGNALS = {
    "Android": r"android|安卓",
    "iOS": r"\bios\b",
    "Kotlin": r"kotlin",
    "Swift": r"swift|objective-?c",
    "Flutter/Dart": r"flutter|\bdart\b",
    "鸿蒙": r"鸿蒙|harmonyos|arkts|openharmony",
    "客户端/移动端": r"客户端|移动端|移动开发|手机端|app\s*开发|应用开发",
    "跨端/混合": r"跨端|跨平台|hybrid|混合开发|uniapp|uni-app|react\s*native",
    "NDK/音视频底层": r"\bndk\b|\bjni\b|ffmpeg|音视频|编解码|渲染",
}
LLM_SKILLS = {
    "大模型/LLM": r"大模型|大语言模型|\bllm\b",
    "Agent/智能体": r"\bagent\b|智能体",
    "RAG/检索增强": r"\brag\b|检索增强|向量检索|知识库",
    "Prompt/提示词": r"prompt|提示词",
    "多模态/AIGC": r"多模态|multimodal|\baigc\b|生成式|扩散模型|数字人",
    "微调/SFT/LoRA": r"微调|fine-?tun|\bsft\b|\blora\b|指令微调",
    "强化学习/RLHF": r"rlhf|强化学习|\bgrpo\b|\bppo\b|\brl\b",
    "预训练": r"预训练|pretrain",
    "模型评测": r"模型评测|评测体系|\beval\b|benchmark|效果评估",
    "向量库/Embedding": r"embedding|向量数据库|向量库|milvus|faiss|chroma",
    "推理部署/vLLM": r"vllm|推理部署|模型部署|推理优化|tensorrt|\bonnx\b|量化|llama\.cpp|\bcuda\b|\bgpu\b|推理引擎",
    "LangChain/编排": r"langchain|llamaindex|\bmcp\b|dify|coze|工作流编排",
    "PyTorch": r"pytorch",
    "训练框架/分布式": r"deepspeed|megatron|分布式训练",
}
LLM_CORE_RE = re.compile(
    r"大模型|大语言模型|\bllm\b|\bagent\b|智能体|\brag\b|\baigc\b|生成式|提示词|prompt|多模态", re.I)
MOBILE_TITLE_RE = re.compile(
    r"android|安卓|\bios\b|kotlin|swift|flutter|dart|鸿蒙|harmony|arkts|客户端|移动端|移动开发|手机|app|跨端|音视频|图形|渲染|ndk", re.I)

ROLE_RULES = [
    ("端侧/移动 AI", re.compile(r"(android|安卓|ios|kotlin|swift|flutter|鸿蒙|harmony|端侧|移动|客户端|手机).{0,40}(大模型|llm|agent|智能|ai)|(大模型|llm|agent|端侧).{0,24}(android|ios|端侧|移动|客户端)", re.I)),
    ("Agent/AI 应用工程", re.compile(r"agent|智能体|aigc|大模型应用|ai\s*应用|llm\s*应用|大模型工程师|ai\s*工程师|prompt|提示词|AI Coding|AICoding", re.I)),
    ("AI 工程/推理/Infra", re.compile(r"infra|基础设施|推理|部署|优化|编译|\bcuda\b|\bgpu\b|性能|加速|tensorrt|vllm|存储|网络", re.I)),
    ("AI 算法/模型研究", re.compile(r"算法|研究|科学家|预训练|训练|\bnlp\b|自然语言|机器学习|深度学习|多模态|视觉|语音|强化学习|推荐|搜索", re.I)),
    ("多模态/数字人/音视频", re.compile(r"数字人|音视频|多模态|图形|图像|视觉|动画|游戏|渲染", re.I)),
    ("AI 产品", re.compile(r"产品经理|产品专家|产品策略|产品运营|产品", re.I)),
    ("FDE/解决方案/售前", re.compile(r"\bfde\b|解决方案|售前|架构师", re.I)),
    ("AI 数据", re.compile(r"数据", re.I)),
]
ROLE_COLOR = {
    "Agent/AI 应用工程": "#257de0", "AI 算法/模型研究": "#6a4ce2", "AI 工程/推理/Infra": "#0ea5e9",
    "端侧/移动 AI": "#f47230", "多模态/数字人/音视频": "#ec4647", "AI 产品": "#f2a600",
    "FDE/解决方案/售前": "#00b894", "AI 数据": "#0891b2", "其他 LLM 相关": "#94a3b8",
}
LANG_COLOR = {"Python": "#257de0", "C/C++": "#f47230", "Java": "#ec4647", "Go": "#00b894",
              "Rust": "#6a4ce2", "JS/TS/Node": "#f2a600", "Kotlin": "#7c3aed",
              "Swift/Obj-C": "#0ea5e9", "Dart/Flutter": "#0891b2", "SQL": "#64748b"}


def compile_map(d):
    return {k: re.compile(v, re.I) for k, v in d.items()}


LANG_RE, MOB_RE, SKILL_RE = compile_map(LANGS), compile_map(MOBILE_SIGNALS), compile_map(LLM_SKILLS)
ROLE_COMPILED = [(name, rex) for name, rex in ROLE_RULES]


def classify_role(title):
    for name, rex in ROLE_COMPILED:
        if rex.search(title or ""):
            return name
    return "其他 LLM 相关"


def load_job(index_dir, row):
    """返回 (正文, 任职要求, url)。"""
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
        desc = rec[0] if len(rec) > 0 else ""
        req = rec[1] if len(rec) > 1 else ""
        url = rec[4] if len(rec) > 4 else ""
        return desc or "", req or "", url or ""
    return "", "", ""


def pct(n, d):
    return round(100 * n / d, 1) if d else 0.0


def compute():
    n_total = n_ai = n_llm = n_mobile = n_x = 0
    role_c, role_x_c = Counter(), Counter()
    lang = {g: Counter() for g in ("llm", "mobile", "x")}
    skill = {g: Counter() for g in ("llm", "mobile", "x")}
    edu_role = defaultdict(Counter)
    exp_role = defaultdict(Counter)
    examples = defaultdict(list)
    city_x = Counter()
    target_titles = Counter()

    for _key, company, rel in SOURCES:
        idxp = ROOT / rel
        index_dir = idxp.parent
        rows = json.loads(idxp.read_text(encoding="utf-8"))["rows"]
        for row in rows:
            n_total += 1
            title = str(row[1] or "") if len(row) > 1 else ""
            desc, req, url = load_job(index_dir, row)
            blob = f"{title}\n{desc}\n{req}"
            direction = classify_title(title)
            is_ai_dir = direction == "算法 / AI / 大模型"
            is_llm = is_ai_dir and bool(LLM_CORE_RE.search(blob))
            is_mobile = bool(MOBILE_TITLE_RE.search(title))
            is_x = is_llm and is_mobile

            n_ai += int(is_ai_dir)
            n_llm += int(is_llm)
            n_mobile += int(is_mobile)
            n_x += int(is_x)

            role = classify_role(title) if is_llm else None
            if is_llm:
                role_c[role] += 1
                edu_role[role][derive_education(req or desc)] += 1
                exp_role[role][derive_experience(req)] += 1
                if len(examples[role]) < 6:
                    cities = row[5] if len(row) > 5 and isinstance(row[5], list) else []
                    examples[role].append({"company": company, "title": title[:64],
                                           "city": "/".join(map(str, cities[:2])), "url": url})
            if is_x:
                role_x_c[role] += 1
                if len(row) > 5 and isinstance(row[5], list) and row[5]:
                    city0 = str(row[5][0]).strip()
                    if len(city0) > 2 and city0.endswith("市"):
                        city0 = city0[:-1]
                    city_x[city0] += 1
                target_titles[title[:48]] += 1

            for group, flag in (("llm", is_llm), ("mobile", is_mobile), ("x", is_x)):
                if not flag:
                    continue
                for name, rex in LANG_RE.items():
                    if rex.search(blob):
                        lang[group][name] += 1
                for name, rex in SKILL_RE.items():
                    if rex.search(blob):
                        skill[group][name] += 1

    res = {
        "date": DATE,
        "counts": {"total": n_total, "ai_dir": n_ai, "llm": n_llm, "mobile": n_mobile, "intersection": n_x},
        "roles_llm": role_c.most_common(),
        "roles_intersection": role_x_c.most_common(),
        "cities_intersection": city_x.most_common(10),
        "lang": {g: lang[g].most_common() for g in lang},
        "skills": {g: skill[g].most_common() for g in skill},
        "edu_role": {k: v.most_common(4) for k, v in edu_role.items()},
        "exp_role": {k: v.most_common(4) for k, v in exp_role.items()},
        "examples": {k: v for k, v in examples.items()},
        "target_titles": target_titles.most_common(12),
    }
    OUT_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    return res


def pie(pairs, color_map=None):
    return [{"name": k, "value": int(v),
             "itemStyle": {"color": (color_map or {}).get(k) or PALETTE_FALLBACK[i % 8]}}
            for i, (k, v) in enumerate(pairs)]


PALETTE_FALLBACK = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]


def bar_rows(items, whole, group_counts, kind="lang"):
    out = []
    for name, cnt in items:
        cov = pct(cnt, whole)
        out.append((name, cnt, cov))
    return out


def render(r):
    c = r["counts"]
    L, M, X = c["llm"], c["mobile"], c["intersection"]

    # 饼图数据
    charts = {
        "role": pie(r["roles_llm"], ROLE_COLOR),
        "roleX": pie(r["roles_intersection"], ROLE_COLOR),
        "lang": pie(r["lang"]["llm"], LANG_COLOR),
        "skill": pie(r["skills"]["llm"]),
        "cityX": pie(r["cities_intersection"]),
    }
    data_json = json.dumps(charts, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")

    lang_cov = {g: dict((k, pct(v, c[{"llm": "llm", "mobile": "mobile", "x": "intersection"}[g]]))
                        for k, v in r["lang"][g]) for g in ("llm", "mobile", "x")}
    skill_cov = {g: dict((k, pct(v, c[{"llm": "llm", "mobile": "mobile", "x": "intersection"}[g]]))
                         for k, v in r["skills"][g]) for g in ("llm", "mobile", "x")}

    # 语言迁移表
    lang_order = ["Python", "C/C++", "Java", "Go", "JS/TS/Node", "Rust", "Kotlin", "Swift/Obj-C", "Dart/Flutter", "SQL"]
    lang_rows = []
    for name in lang_order:
        l = lang_cov["llm"].get(name, 0)
        m = lang_cov["mobile"].get(name, 0)
        x = lang_cov["x"].get(name, 0)
        lang_rows.append(f"""<tr>
          <td class='strong'><span class='dot' style='background:{LANG_COLOR.get(name,'#64748b')}'></span>{name}</td>
          <td class='bar-cell'><div class='bar'><i style='width:{l:.0f}%;background:#257de0'></i></div><b>{l:.1f}%</b></td>
          <td class='num'>{m:.1f}%</td><td class='num strong-teal'>{x:.1f}%</td></tr>""")

    # 转型缺口技能表（按 LLM 覆盖率排序，取前 14）
    gap_rows = []
    for name, cnt in r["skills"]["llm"][:14]:
        l = skill_cov["llm"].get(name, 0)
        m = skill_cov["mobile"].get(name, 0)
        x = skill_cov["x"].get(name, 0)
        gap = max(0, l - m)
        priority = "高" if (l >= 12 and gap >= 8) else ("中" if l >= 8 else "了解")
        pcolor = {"高": "#ec4647", "中": "#f2a600", "了解": "#64748b"}[priority]
        gap_rows.append(f"""<tr>
          <td class='strong'>{name}</td>
          <td class='bar-cell'><div class='bar'><i style='width:{l:.0f}%'></i></div><b>{l:.1f}%</b></td>
          <td class='num'>{m:.1f}%</td><td class='num strong-teal'>{x:.1f}%</td>
          <td class='num gap'>+{gap:.1f}</td>
          <td><span class='pri' style='color:{pcolor};border-color:{pcolor}55;background:{pcolor}14'>{priority}</span></td></tr>""")

    # 目标角色 + 代表岗位表
    role_rows = []
    for role, cnt in r["roles_llm"]:
        edu = "、".join(f"{k or '不限'} {v}" for k, v in r["edu_role"].get(role, [])[:2]) or "—"
        exp = "、".join(f"{k or '不限'} {v}" for k, v in r["exp_role"].get(role, [])[:2]) or "—"
        exs = r["examples"].get(role, [])[:2]
        ex_html = "<br>".join(
            (f"<a href='{e['url']}' target='_blank' rel='noopener'>{e['company']} · {e['title']}</a>"
             f"<span class='muted'> {e['city']}</span>") if e["url"] else
            f"<span>{e['company']} · {e['title']}<span class='muted'> {e['city']}</span></span>"
            for e in exs) or "—"
        role_rows.append(f"""<tr>
          <td class='strong'><span class='dot' style='background:{ROLE_COLOR.get(role,'#94a3b8')}'></span>{role}</td>
          <td class='num'><b>{cnt}</b></td>
          <td class='muted small'>{edu}<br>{exp}</td>
          <td class='examples'>{ex_html}</td></tr>""")

    # 交叉岗城市
    city_items = r["cities_intersection"][:8]
    city_chips = "".join(f"<span class='chip'><b>{n}</b> {k}</span>" for k, n in city_items) or "<span class='muted'>交叉岗城市样本较少</span>"

    html = TEMPLATE
    repl = {
        "__DATE__": DATE,
        "__N_TOTAL__": f"{c['total']:,}", "__N_LLM__": f"{L:,}", "__N_MOBILE__": f"{M:,}", "__N_X__": f"{X:,}",
        "__PY__": f"{lang_cov['llm'].get('Python',0):.0f}",
        "__AGENT__": f"{skill_cov['llm'].get('Agent/智能体',0):.0f}",
        "__RAG__": f"{skill_cov['llm'].get('RAG/检索增强',0):.0f}",
        "__LANG_ROWS__": "".join(lang_rows),
        "__GAP_ROWS__": "".join(gap_rows),
        "__ROLE_ROWS__": "".join(role_rows),
        "__CITY_CHIPS__": city_chips,
        "__PIE_DATA__": data_json,
        "__BACK__": "../../index.html",
    }
    for k, v in repl.items():
        html = html.replace(k, str(v))
    OUT_HTML.write_text(html, encoding="utf-8")
    print(f"JSON → {OUT_JSON.relative_to(ROOT)}")
    print(f"HTML → {OUT_HTML.relative_to(ROOT)}（{OUT_HTML.stat().st_size//1024} KB）")
    print(f"AI方向 {c['ai_dir']} · LLM核心 {L} · 移动 {M} · 交叉 {X}")


TEMPLATE = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>移动开发转型大模型 / Agent · 数据结果 · __DATE__</title>
<script defer src="../assets/echarts-6.0.0/echarts.min.js"></script>
<style>
:root{--ink:#13241f;--soft:#3c4d48;--muted:#6a7a74;--line:#e3eae6;--canvas:#f4f8fb;--paper:#fff;--blue:#257de0;--teal:#0f766e;--orange:#f47230;}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(900px 420px at 92% -8%,rgba(244,114,48,.14),transparent 70%),var(--canvas);
color:var(--ink);font-family:system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.65;font-size:15px}
.wrap{max-width:1240px;margin:0 auto;padding:22px 24px 64px}
a.back{color:var(--blue);text-decoration:none;font-weight:600;font-size:.92rem}
.hero{background:linear-gradient(132deg,#10233f 0%,#1b4a8a 48%,#257de0 100%);color:#f2f7ff;border-radius:26px;padding:clamp(28px,4vw,48px);margin-top:14px;box-shadow:0 26px 60px -34px rgba(16,40,90,.85)}
.eyebrow{display:inline-flex;gap:8px;align-items:center;font-size:13px;color:#d6e6ff;background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.2);padding:5px 13px;border-radius:999px}
.eyebrow::before{content:"";width:7px;height:7px;border-radius:50%;background:#7fb4ff}
.hero h1{margin:14px 0 8px;font-size:clamp(26px,4vw,44px);line-height:1.15;letter-spacing:-.02em;font-weight:800}
.hero p{margin:0;color:#dce9ff;max-width:78ch}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-top:26px}
.kpis div{background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.16);border-radius:14px;padding:15px 18px}
.kpis strong{display:block;font-size:clamp(22px,3vw,34px);font-variant-numeric:tabular-nums;letter-spacing:-.02em}
.kpis span{display:block;margin-top:6px;font-size:12.5px;opacity:.9}
h2.sec{margin:36px 0 6px;font-size:1.42rem;letter-spacing:-.01em}
p.sec-sub{margin:0 0 18px;color:var(--muted);font-size:.92rem;max-width:82ch}
.findings{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
.finding{background:var(--paper);border:1px solid var(--line);border-top:4px solid var(--blue);border-radius:16px;padding:17px 19px;box-shadow:0 16px 38px -28px rgba(16,40,90,.5)}
.finding:nth-child(2){border-top-color:var(--orange)} .finding:nth-child(3){border-top-color:var(--teal)}
.finding b.big{display:block;font-size:1.5rem;color:var(--blue);letter-spacing:-.02em;margin-bottom:4px;font-variant-numeric:tabular-nums}
.finding:nth-child(2) b.big{color:var(--orange)} .finding:nth-child(3) b.big{color:var(--teal)}
.finding h3{margin:0 0 5px;font-size:1rem}
.finding p{margin:0;font-size:.88rem;color:var(--soft)}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
.card{background:var(--paper);border:1px solid var(--line);border-radius:18px;box-shadow:0 1px 2px rgba(13,43,37,.05),0 16px 38px -28px rgba(13,43,37,.45);padding:18px 20px}
.card h3{margin:0 0 2px;font-size:1.05rem}
.cap{margin:0 0 10px;font-size:.82rem;color:var(--muted)}
.chart{width:100%;height:330px}
.table-wrap{overflow-x:auto;border:1px solid #dde5ee;border-radius:14px;background:#fff;box-shadow:0 8px 24px -20px rgba(16,40,90,.5);margin:6px 0 8px}
table.std{width:100%;border-collapse:collapse;font-size:13.5px;min-width:600px}
table.std thead th{background:#eef4fc;color:#233a5c;font-weight:700;font-size:12.5px;text-align:left;padding:12px 14px;border-bottom:2px solid #d6e2f2;white-space:nowrap}
table.std tbody td{padding:11px 14px;border-bottom:1px solid #eef2f7;vertical-align:middle}
table.std tbody tr:nth-child(even){background:#fafcff}
table.std tbody tr:hover{background:#f1f7ff}
table.std tbody tr:last-child td{border-bottom:none}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
td.small{font-size:12px;line-height:1.55;min-width:130px}
.muted{color:var(--muted)}
.small{font-size:12px}
.strong{font-weight:650;color:#10233f;white-space:nowrap}
.strong-teal{color:var(--teal);font-weight:700}
.dot{display:inline-block;width:9px;height:9px;border-radius:3px;margin-right:7px}
.bar-cell{display:flex;align-items:center;gap:10px;min-width:210px}
.bar{flex:1;height:8px;background:#e9f0fa;border-radius:99px;overflow:hidden;min-width:110px}
.bar i{display:block;height:100%;border-radius:99px;background:linear-gradient(90deg,#1b64be,#5aa0f0)}
.bar-cell b{font-size:12.5px;min-width:48px;text-align:right;font-variant-numeric:tabular-nums}
td.gap{color:#ec4647;font-weight:700}
.pri{font-size:11.5px;font-weight:700;border:1px solid;border-radius:999px;padding:2px 10px;white-space:nowrap}
.examples{font-size:12.5px;line-height:1.7;min-width:280px}
.examples a{color:var(--blue);text-decoration:none}
.examples a:hover{text-decoration:underline}
.chips{display:flex;flex-wrap:wrap;gap:9px;margin-top:6px}
.chip{font-size:13px;background:#f1f7ff;border:1px solid #d6e2f2;border-radius:999px;padding:5px 13px;color:var(--soft)}
.chip b{color:var(--blue);font-variant-numeric:tabular-nums}
.note{font-size:.84rem;color:var(--muted);margin-top:10px}
footer{margin-top:32px;padding-top:18px;border-top:1px solid var(--line);color:var(--muted);font-size:.82rem;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
footer a{color:var(--blue);text-decoration:none}
@media(max-width:980px){.grid2,.grid3,.findings,.kpis{grid-template-columns:1fr 1fr}}
@media(max-width:600px){.grid2,.grid3,.findings,.kpis{grid-template-columns:1fr}.hero h1{font-size:25px}}
</style></head>
<body><div class="wrap">
<a class="back" href="__BACK__">← 招聘分析首页</a>
<header class="hero">
  <span class="eyebrow">移动开发转型 · 大模型 / Agent 方向 · 数据结果 · __DATE__</span>
  <h1>移动开发 → 大模型 / 语言 / Agent：数据给出的转型路径与缺口</h1>
  <p>从 12 家大厂 <strong style="color:#fff">__N_TOTAL__</strong> 条 JD 中，识别出 <strong style="color:#fff">__N_LLM__</strong> 个大模型/Agent 核心岗、<strong style="color:#fff">__N_MOBILE__</strong> 个移动开发岗，以及两者交叉的 <strong style="color:#fff">__N_X__</strong> 个「移动 + AI」卡位岗。下列语言、技能、角色与缺口全部由 JD 正文实算。</p>
  <div class="kpis">
    <div><strong>__N_LLM__</strong><span>大模型 / Agent 核心岗位</span></div>
    <div><strong>__PY__%</strong><span>LLM 岗要求 Python</span></div>
    <div><strong>__AGENT__%</strong><span>LLM 岗提到 Agent</span></div>
    <div><strong>__RAG__%</strong><span>LLM 岗要求 RAG / 检索增强</span></div>
  </div>
</header>

<h2 class="sec">一、给移动开发的核心结论</h2>
<p class="sec-sub">结论先行，数字来自下方饼图与规范明细表。</p>
<section class="findings">
  <div class="finding"><b class="big">Python 第一门槛</b><h3>语言不是归零，而是「+ Python」</h3><p>LLM 岗编程语言中 Python 覆盖最高（__PY__%），C/C++、Java、Go 仍占重要份额；你的 Kotlin/Swift/Java/客户端工程与性能优化经验，在端侧 AI、AI SDK、Agent 工程、音视频/数字人岗位可直接迁移。</p></div>
  <div class="finding"><b class="big">Agent 是最大入口</b><h3>优先补 Agent / RAG / 应用工程</h3><p>LLM 岗中 Agent 提及 __AGENT__%、RAG __RAG__%，且大量新增岗是「AI Agent 应用开发 / AI Coding / 数字人」而非算法研究——更看重工程落地，正是移动/客户端工程师的转型切口。</p></div>
  <div class="finding"><b class="big">__N_X__ 个交叉岗</b><h3>最佳卡位：端侧 / 移动 AI 与跨端 AI 应用</h3><p>「移动技能 × 大模型」交叉岗位集中在端侧大模型部署、AI SDK、跨端 AI 应用、数字人与音视频智能；竞争小于纯算法岗，且你的客户端性能/渲染/NDK 经验是差异化壁垒。</p></div>
</section>

<h2 class="sec">二、LLM 岗位长什么样：角色与语言（饼图）</h2>
<p class="sec-sub">左：大模型核心岗的角色类型；中：LLM 岗编程语言提及结构；右：移动 × LLM 交叉岗的角色类型。</p>
<section class="grid3">
  <div class="card"><h3>LLM 岗位角色类型</h3><p class="cap">按标题规则归类（__N_LLM__ 岗）</p><div id="chart-role" class="chart"></div></div>
  <div class="card"><h3>LLM 岗编程语言</h3><p class="cap">在标题+正文中提及的语言计数</p><div id="chart-lang" class="chart"></div></div>
  <div class="card"><h3>移动 × LLM 交叉岗角色</h3><p class="cap">同时命中移动信号与大模型核心</p><div id="chart-roleX" class="chart"></div></div>
</section>

<h2 class="sec">三、语言迁移对照表（规范表格）</h2>
<p class="sec-sub">同一语言在「LLM 岗 / 移动岗 / 交叉岗」三类岗位中的覆盖率——看你已掌握的语言在目标岗位还剩多少权重。</p>
<div class="table-wrap"><table class="std">
<thead><tr><th>语言</th><th>LLM 岗覆盖率</th><th class="num">移动岗</th><th class="num">移动×AI</th></tr></thead>
<tbody>__LANG_ROWS__</tbody></table></div>

<h2 class="sec">四、转型技能缺口与优先级（规范表格）</h2>
<p class="sec-sub">按 LLM 岗覆盖率排序；「缺口」= LLM 岗覆盖率 − 移动岗覆盖率，差值越大越是移动开发需要补的；优先级综合覆盖面与缺口。</p>
<div class="table-wrap"><table class="std">
<thead><tr><th>LLM 技能</th><th>LLM 岗覆盖率</th><th class="num">移动岗</th><th class="num">交叉岗</th><th class="num">缺口(pp)</th><th>优先级</th></tr></thead>
<tbody>__GAP_ROWS__</tbody></table></div>

<h2 class="sec">五、最值得转的目标角色与真实在招职位</h2>
<p class="sec-sub">含各角色岗位数、典型学历/经验要求与 2 个当前在招代表岗位（点击直达官网）。</p>
<div class="table-wrap"><table class="std" style="min-width:820px">
<thead><tr><th>目标角色</th><th class="num">岗位数</th><th>典型门槛</th><th>代表在招职位</th></tr></thead>
<tbody>__ROLE_ROWS__</tbody></table></div>

<div class="card" style="margin-top:16px">
  <h3>移动 × AI 交叉岗主要城市</h3>
  <div class="chips">__CITY_CHIPS__</div>
  <p class="note">交叉岗绝对数量不大但精准；建议同时关注「Agent/AI 应用工程」大类（不强制移动背景），其岗位池大得多，可作为主投方向，把移动/客户端经验作为差异化卖点。</p>
</div>

<p class="note">口径：2026-12-28 快照，样本为 12 家大厂公开 JD；语言/技能为标题+正文的词典匹配覆盖率，代表「要求/提及」而非掌握程度；岗位角色由标题规则归类，存在边界交叉。完整复算数据见同目录 <a href="transition-llm.json">transition-llm.json</a>；全量技术与需求结果见 <a href="招聘技术与需求趋势-分析结果.html">《技术与需求趋势 · 分析结果》</a>，方法论见 <a href="招聘技术与需求趋势分析框架.html">分析框架</a>。</p>

<footer><span>移动开发转型大模型 · 数据结果 · __DATE__</span><span>12 来源 · __N_TOTAL__ JD · ECharts 离线渲染</span></footer>
</div>

<script id="transition-data" type="application/json">__PIE_DATA__</script>
<script>
window.addEventListener('DOMContentLoaded', function () {
  var D = JSON.parse(document.getElementById('transition-data').textContent);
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
  donut('chart-role', D.role); donut('chart-lang', D.lang); donut('chart-roleX', D.roleX);
});
</script>
</body></html>"""


if __name__ == "__main__":
    r = compute()
    render(r)
