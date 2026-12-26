"""Build accessible HTML charts for the Kuaishou recruitment snapshot."""

from collections import Counter
from datetime import date, timedelta
from html import escape
import json

COLORS = ("#0f766e", "#3178c6", "#d99a2b", "#8a63c9", "#8a9a96")
ROLE_SERIES = ("工程类", "算法类", "产品类", "运营类", "其他类别")


def legend(labels):
    return '<div class="ks-legend" aria-hidden="true">' + ''.join(
        f'<span><i style="--color:{color}"></i>{escape(label)}</span>'
        for label, color in zip(labels, COLORS)
    ) + '</div>'


def figure(title, caption, graphic, data_table=""):
    return (f'<figure class="ks-figure"><h3>{escape(title)}</h3><p>{escape(caption)}</p>'
            f'{graphic}{data_table}</figure>')


def echarts(kind, data, fallback):
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return (f'<div class="chart-visual" data-chart="{kind}">'
            f'<div class="chart-host" aria-hidden="true"></div>'
            f'<script type="application/json">{payload}</script>'
            f'<div class="chart-fallback">{fallback}</div></div>')


def columns(rows, series):
    peak = max((sum(values) for _, _, values in rows), default=0) or 1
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
    fallback = f'<div class="ks-columns" aria-hidden="true" style="--groups:{len(rows)}">{"".join(groups)}</div>'
    return legend(series) + echarts("columns", {
        "rows": [(label, values) for label, _, values in rows], "series": series, "colors": COLORS
    }, fallback)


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
            f'<div class="ks-lane" aria-label="{escape(series[i])} {n}，{share(n, d):.1%}">'
            f'<span class="ks-track" aria-hidden="true"><i style="--color:{COLORS[i]};--size:{share(n, d):.3%}"></i></span>'
            f'<span>{n} · {share(n, d):.1%}</span></div>'
            for i, (n, d) in enumerate(zip(values, denominators))
        )
        bars.append(f'<div class="ks-pair"><strong>{escape(label)}</strong><div class="ks-lanes">{lines}</div></div>')
    return legend(series) + echarts("paired", {
        "rows": rows, "bases": denominators, "series": series, "colors": COLORS
    }, ''.join(bars))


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

    counts = [len(members) for _, _, members in weeks]
    pattern = " → ".join(map(str, counts))
    engineering = (roles_prev["工程类"], roles_recent["工程类"])
    algorithm = (roles_prev["算法类"], roles_recent["算法类"])
    prompt = (
        f"国内社招最近四个 7 天区间的更新数依次为 **{pattern} 条**。"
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
        f"最近 14 天的 {len(engineers)} 条工程 JD 中，"
        f"{kling} 条标题明确提到可灵，涉及数据平台、训练推理、运维与评测。"
        f"这组 JD 的技能覆盖包括 {details}。同期产品与运营共 {len(operations)} 条，"
        f"其中 {analysis} 条提到数据分析。"
    )
    scope = (
        "图表统计截至采集时仍可见的职位。更新时间可能由刷新已有岗位产生，"
        "这里把它用于观察更新集中在哪些岗位。最后一段包括采集日，采集日可能尚未结束。"
    )
    return prompt, reading, scope, charts


def share(count, total):
    return count / total if total else 0


def bar_rows(rows, total):
    peak = max((count for _, count in rows), default=0)
    fallback = '<div class="bar-list">' + ''.join(
        f'<div class="bar-row"><span>{escape(label)}</span>'
        f'<span class="track" aria-hidden="true"><i style="--size:{share(count, peak):.3%}"></i></span>'
        f'<span class="bar-value"><b>{count:,}</b> <small>{share(count, total):.1%}</small></span></div>'
        for label, count in rows
    ) + '</div>'
    return echarts("bars", {"rows": rows, "total": total}, fallback)


def pie_rows(rows, total=None):
    """Render a pie chart of label→count pairs. total defaults to the sum."""
    if total is None:
        total = sum(count for _, count in rows)
    fallback = '<div class="bar-list">' + ''.join(
        f'<div class="bar-row"><span>{escape(label)}</span>'
        f'<span class="bar-value"><b>{count:,}</b> <small>{share(count, total):.1%}</small></span></div>'
        for label, count in rows
    ) + '</div>'
    return echarts("pie", {"rows": rows, "total": total}, fallback)


def heatmap(row_name, headings, rows, bases=None):
    """Render a matrix with within-column percentages when denominators are supplied."""
    peak = max((value for _, values in rows for value in values), default=0)
    headings = tuple(headings)
    many = len(headings) > 4
    css_class = "heatmap many-columns" if many else "heatmap"
    headers = ''.join(f'<th scope="col">{escape(label)}</th>' for label in headings)
    body = []
    for name, values in rows:
        cells = []
        for i, value in enumerate(values):
            rate = share(value, bases[i]) if bases is not None else share(value, peak)
            tint = 0.09 + min(0.46, rate * 0.75) if value else 0
            rate_label = f'<small>{rate:.1%}</small>' if bases is not None else ''
            label = f'<small class="cell-label" aria-hidden="true">{escape(headings[i])}</small>' if many else ''
            cells.append(f'<td>{label}<span style="--tint:{tint:.3f}"><b>{value:,}</b>{rate_label}</span></td>')
        body.append(f'<tr><th scope="row">{escape(name)}</th>{"".join(cells)}</tr>')
    fallback = (
        f'<div class="table-wrap"><table class="{css_class}"><thead><tr>'
        f'<th scope="col">{escape(row_name)}</th>{headers}</tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table></div>'
    )

    return echarts("heatmap", {"rows": rows, "headings": headings, "bases": bases}, fallback)


def grid(charts):
    return '<div class="chart-grid">' + ''.join(charts) + '</div>'


def section(title, content, intro=""):
    description = f'<p class="section-intro">{intro}</p>' if intro else ''
    return f'<section class="report-section"><h2>{escape(title)}</h2>{description}{content}</section>'


def ranked(counts, limit=None):
    return sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:limit]
