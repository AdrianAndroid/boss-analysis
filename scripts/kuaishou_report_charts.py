"""Build accessible HTML charts for the Kuaishou recruitment snapshot."""

from collections import Counter
from datetime import date, timedelta
from html import escape

COLORS = ("#2169a8", "#007d74", "#9b4d17", "#7253a1", "#566b7b")
ROLE_SERIES = ("工程类", "算法类", "产品类", "运营类", "其他类别")
PLACEMENT = '<div id="ks-recent-charts"></div>'

STYLES = """
<style>
.ks-figure{margin:18px 0 24px;padding:18px;background:#f4f8fc;border:1px solid #dce6f0;border-radius:12px}
.ks-figure h3{margin:0 0 5px;padding:0}
.ks-figure p{font-size:13px;color:#46566a}
.ks-legend{display:flex;flex-wrap:wrap;gap:6px 14px;margin:10px 0;color:#364559;font-size:12px}
.ks-legend span{display:flex;align-items:center;gap:5px}
.ks-legend i{display:inline-block;width:10px;height:10px;border-radius:2px;background:var(--color)}
.ks-columns{display:grid;grid-template-columns:repeat(var(--groups),minmax(0,1fr));gap:14px;text-align:center}
.ks-column-bars{height:170px;display:flex;align-items:flex-end;justify-content:center;gap:4px;border-bottom:1px solid #a8bdcf;background:repeating-linear-gradient(to top,transparent 0,transparent 39px,#e1e9f0 40px,#e1e9f0 41px)}
.ks-stack{width:min(56%,58px);height:var(--size);display:flex;flex-direction:column-reverse;position:relative}
.ks-stack b{position:absolute;bottom:100%;width:100%;padding-bottom:2px;font:600 13px/1.15 system-ui}
.ks-segment{background:var(--color);height:var(--size)}
.ks-time{display:block;font-size:12px;line-height:1.3;margin-top:6px}
.ks-time em{display:block;font-style:normal;color:#53677d}
.ks-pair{display:grid;grid-template-columns:minmax(88px,1fr) minmax(0,3.1fr);gap:10px;margin:8px 0;align-items:center}
.ks-pair strong{font-size:13px}
.ks-lanes{display:grid;gap:3px}
.ks-lane{display:grid;grid-template-columns:minmax(0,1fr) 94px;align-items:center;gap:9px;font-size:12px}
.ks-track{height:8px;background:#dce6f0;border-radius:3px}
.ks-track i{display:block;height:100%;width:var(--size);background:var(--color);border-radius:3px}
.ks-lane span:last-child{font-variant-numeric:tabular-nums;color:#31445a}
.ks-figure details{font-size:12px;margin-top:12px}
.ks-figure summary{cursor:pointer;color:#245d91}
.ks-figure th,.ks-figure td{font-size:12px;padding:5px 7px}
@media(max-width:540px){.ks-figure{padding:12px}.ks-columns{gap:5px}.ks-column-bars{height:128px}.ks-time{font-size:11px}.ks-pair{grid-template-columns:88px minmax(0,1fr);gap:6px}.ks-lane{grid-template-columns:minmax(0,1fr) 79px;gap:5px}}
</style>
"""


def legend(labels):
    return '<div class="ks-legend" aria-hidden="true">' + ''.join(
        f'<span><i style="--color:{color}"></i>{escape(label)}</span>'
        for label, color in zip(labels, COLORS)
    ) + '</div>'


def figure(title, caption, graphic, data_table=""):
    detail = f'<details><summary>查看图表原始数值</summary>{data_table}</details>' if data_table else ""
    return (f'<figure class="ks-figure"><h3>{escape(title)}</h3><p>{escape(caption)}</p>'
            f'{graphic}{detail}</figure>')


def columns(rows, series):
    peak = max(sum(values) for _, _, values in rows) or 1
    groups = []
    for label, note, values in rows:
        total = sum(values)
        parts = ''.join(f'<i class="ks-segment" style="--color:{color};--size:{n/total:.3%}"></i>'
                        for n, color in zip(values, COLORS) if n and total)
        groups.append(
            '<div><div class="ks-column-bars">'
            f'<div class="ks-stack" style="--size:{.86*total/peak:.3%}"><b>{total}</b>{parts}</div>'
            f'</div><span class="ks-time">{escape(label)}<em>{escape(note)}</em></span></div>'
        )
    return legend(series) + f'<div class="ks-columns" aria-hidden="true" style="--groups:{len(rows)}">' + ''.join(groups) + '</div>'


def exact_table(headers, rows):
    def tr(tag, values):
        return "<tr>" + "".join(f"<{tag}>{escape(str(value))}</{tag}>" for value in values) + "</tr>"
    return '<div class="table-wrap"><table><thead>' + tr("th", headers) + "</thead><tbody>" + "".join(
        tr("td", values) for values in rows
    ) + "</tbody></table></div>"


def pairs(rows, denominators, series):
    bars = []
    for label, values in rows:
        lines = ''.join(
            f'<div class="ks-lane" aria-label="{escape(series[i])} {n}，{n/d:.1%}">'
            f'<span class="ks-track" aria-hidden="true"><i style="--color:{COLORS[i]};--size:{n/d:.3%}"></i></span>'
            f'<span>{n} · {n/d:.1%}</span></div>'
            for i, (n, d) in enumerate(zip(values, denominators))
        )
        bars.append(f'<div class="ks-pair"><strong>{escape(label)}</strong><div class="ks-lanes">{lines}</div></div>')
    return legend(series) + ''.join(bars)


def recent_charts(groups, snapshot):
    social, campus, interns = groups.values()
    as_of = date.fromisoformat(snapshot)
    weeks = []
    charts = []
    for offset in (3, 2, 1, 0):
        end = as_of - timedelta(days=offset * 7)
        start = end - timedelta(days=6)
        members = [j for j in social if start.isoformat() <= j["date"] <= end.isoformat()]
        weeks.append((start.strftime("%m-%d"), end.strftime("%m-%d"), members))

    week_rows = []
    for start, end, members in weeks:
        counts = Counter(j["category"] for j in members)
        values = [counts[name] for name in ROLE_SERIES[:-1]]
        week_rows.append((f"{start}—{end}", "", [*values, len(members) - sum(values)]))
    charts.append(figure(
        "国内社招最近四周更新情况",
        "每段为连续 7 天。柱高是截至采集时仍可见、且官网更新时间落在该周的 JD 数。",
        columns(week_rows, ROLE_SERIES),
        exact_table(["更新时间", *ROLE_SERIES, "合计"], [(label, *values, sum(values)) for label, _, values in week_rows]),
    ))

    previous = weeks[0][2] + weeks[1][2]
    recent = weeks[2][2] + weeks[3][2]
    period_names = (f"此前 14 天，共 {len(previous)} 条", f"最近 14 天，共 {len(recent)} 条")
    bases = (len(previous), len(recent))
    roles_prev, roles_recent = (Counter(j["category"] for j in sample) for sample in (previous, recent))
    roles = ("工程类", "算法类", "产品类", "运营类", "分析类", "职能类")
    charts.append(figure(
        "社招岗位结构的两期对比",
        "横条用各 14 天区间内的 JD 为分母。可同时看规模和构成变化。",
        pairs([(name, (roles_prev[name], roles_recent[name])) for name in roles], bases, period_names),
    ))

    skills_prev, skills_recent = (Counter(x for j in sample for x in j["hits"]) for sample in (previous, recent))
    top_skills = sorted(skills_recent, key=lambda key: (-skills_recent[key], key))[:9]
    charts.append(figure(
        "最近 14 天社招的高频技能",
        "展示最近 14 天覆盖最高的 9 个词，并与此前 14 天对比。岗位构成的变化也会影响技能占比。",
        pairs([(word, (skills_prev[word], skills_recent[word])) for word in top_skills], bases, period_names),
    ))

    months = sorted({j["date"][:7] for j in [*campus, *interns] if j["date"]})
    published = [Counter(j["date"][:7] for j in sample) for sample in (campus, interns)]
    campus_rows = [(month, "", [counts[month] for counts in published]) for month in months]
    charts.append(figure(
        "校招职位集中在哪几个月发布",
        "只使用校招官网的发布日期，范围为快照中仍存在的应届与留用实习 JD。",
        columns(campus_rows, ("应届", "留用实习")),
        exact_table(["发布日期", "应届", "留用实习", "合计"], [(label, *values, sum(values)) for label, _, values in campus_rows]),
    ))

    cities = Counter(city for members in groups.values() for j in members for city in j["locations"])
    city_rows = [
        (city, tuple(sum(city in j["locations"] for j in members) for members in groups.values()))
        for city, _ in sorted(cities.items(), key=lambda entry: (-entry[1], entry[0]))
    ]
    city_bases = tuple(map(len, groups.values()))
    city_series = tuple(groups)
    main_cities = pairs(city_rows[:6], city_bases, city_series)
    smaller_cities = pairs(city_rows[6:], city_bases, city_series)
    city_chart = (main_cities + f'<details><summary>展开其余 {len(city_rows)-6} 个城市</summary>'
                  f'{smaller_cities}</details>')
    charts.append(figure(
        "三类招聘的城市覆盖",
        "同一条 JD 如果提供多个地点，会同时计入各城市。横条按各入口 JD 总数归一。",
        city_chart,
    ))

    counts = [len(members) for _, _, members in weeks]
    pattern = " → ".join(map(str, counts))
    engineering = (roles_prev["工程类"], roles_recent["工程类"])
    algorithm = (roles_prev["算法类"], roles_recent["算法类"])
    prompt = (
        f"**最近一周更新最集中。** 国内社招最近四个 7 天区间的更新数依次为 **{pattern} 条**。"
        f"最近 14 天有 **{len(recent)} 条**，此前 14 天有 **{len(previous)} 条**。"
        f"其中工程类从 **{engineering[0]} 条增加到 {engineering[1]} 条**，算法类从 **{algorithm[0]} 条降到 {algorithm[1]} 条**。"
    )
    engineers = [j for j in recent if j["category"] == "工程类"]
    kling = sum("可灵" in j["title"] for j in engineers)
    engineering_skills = Counter(word for j in engineers for word in j["hits"])
    details = "、".join(f"{word} {engineering_skills[word]} 条"
                       for word in ("Python", "大模型", "稳定性", "分布式"))
    operations = [j for j in recent if j["category"] in ("产品类", "运营类")]
    analysis = sum("数据分析" in j["hits"] for j in operations)
    reading = (
        f"**这波工程更新集中在可灵相关职位。** 最近 14 天的 {len(engineers)} 条工程 JD 中，"
        f"{kling} 条标题明确提到可灵，涉及数据平台、训练推理、运维与评测。"
        f"这组 JD 的技能覆盖包括 {details}。同期产品与运营共 {len(operations)} 条，"
        f"其中 {analysis} 条提到数据分析。"
    )
    scope = (
        "图表统计截至采集时仍可见的职位。更新时间可能由刷新已有岗位产生，"
        "这里把它用于观察更新集中在哪些岗位。最后一段包括采集日，采集日可能尚未结束。"
    )
    return prompt, reading, scope, STYLES + "".join(charts)
