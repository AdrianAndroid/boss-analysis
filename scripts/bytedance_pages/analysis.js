"use strict";
(() => {
    const el = id => document.getElementById(id);
    const number = new Intl.NumberFormat("zh-CN");
    const percent = (n, d) => d ? 100 * n / d : 0;
    const pct = (n, d) => percent(n, d).toFixed(1) + "%";
    const escape = text => String(text).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
    const palette = ["#00796c", "#3a70b4", "#98529c", "#b25819", "#5d782c", "#af4664", "#45656d", "#5c54a0"];
    const gridLine = "#e2ecea";
    const ink = "#203941";
    const muted = "#516a72";
    const theme = {textStyle: {color: ink, fontFamily: "system-ui, PingFang SC, sans-serif"},
        aria: {enabled: true}, animationDuration: 320};
    const colors = new Map();
    const charts = {};
    let data, directions, chosen, visible;

    function option(id, config) {
        charts[id].setOption({...theme, ...config}, {notMerge: true});
    }

    function stat(value, text) {
        const box = document.createElement("article");
        box.className = "stat";
        const big = document.createElement("strong");
        big.textContent = value;
        const desc = document.createElement("p");
        desc.textContent = text;
        box.append(big, desc);
        return box;
    }

    function fillRank(id, rows) {
        el(id).replaceChildren(...rows.map(row => {
            const li = document.createElement("li");
            const button = document.createElement("button");
            button.type = "button";
            button.textContent = row.name;
            button.addEventListener("click", () => { selectRole(row); el("role-detail").scrollIntoView({block: "start"}); });
            const note = document.createElement("span");
            note.textContent = `${number.format(row.n)} 条 · ${row.score.toFixed(1)} 分`;
            li.append(button, note);
            return li;
        }));
    }

    function scatter() {
        const types = [...new Set(visible.map(row => row.category))];
        const series = types.map(category => ({
            name: category, type: "scatter",
            symbolSize: value => 10 + Math.sqrt(value[0]) * 0.85,
            itemStyle: {color: colors.get(category), opacity: 0.78},
            emphasis: {itemStyle: {opacity: 1}},
            data: visible.filter(row => row.category === category).map(row => ({
                name: row.name, value: [row.n, row.score],
                itemStyle: row.name === chosen.name ? {borderColor: ink, borderWidth: 2.5, opacity: 1} : {},
            })),
        }));
        if (el("scope").value === "all") series[0].markLine = {
            silent: true, symbol: "none", label: {show: false}, lineStyle: {type: "dashed", color: "#728d89"},
            data: [{xAxis: data.boundary.count}, {yAxis: data.boundary.score}],
        };
        option("scatter", {
            grid: {left: 56, right: 22, top: 67, bottom: 50},
            legend: {type: "scroll", top: 8, textStyle: {color: muted, fontSize: 11}},
            tooltip: {confine: true, formatter: p => {
                const r = directions.get(p.name);
                return `<strong>${escape(r.name)}</strong><br>岗位 ${number.format(r.n)} 条<br>门槛信号 ${r.score.toFixed(1)} / 100<br>年限覆盖 ${pct(r.annual,r.n)} · 学历覆盖 ${pct(r.degree,r.n)}`;
            }},
            xAxis: {type: "log", min: 1, name: "岗位数（对数刻度）", nameLocation: "middle", nameGap: 29, splitLine: {lineStyle: {color: gridLine}}},
            yAxis: {type: "value", name: "门槛信号", min: 0,
                max: Math.max(45, Math.ceil(Math.max(...visible.map(row => row.score)) / 10) * 10 + 5),
                splitLine: {lineStyle: {color: gridLine}}},
            series,
        });
        el("boundary").textContent = el("scope").value === "all"
            ? `参考线为样本至少 25 条的方向中，岗位量第 75 百分位（${data.boundary.count} 条）和门槛信号中位数（${data.boundary.score} 分）。`
            : "仅展示客户端、音视频、AI 应用与模型方向。同一 JD 只归入一个方向。";
    }

    function trend() {
        const selected = el("trend-scope").value === "selected";
        const rows = selected ? chosen.weeks : data.totals, n = selected ? chosen.n : data.n;
        const dated = selected ? chosen.dated : data.dated;
        el("dated").textContent = `${selected ? chosen.name : "全部岗位"}中，${number.format(dated)} / ${number.format(n)} 条有发布日期（${pct(dated,n)}）。图示当前快照中的发布日期分布。`;
        option("trend", {
            grid: {left: 48, right: 20, top: 25, bottom: 38},
            tooltip: {trigger: "axis", confine: true, valueFormatter: val => val + " 条"},
            xAxis: {type: "category", data: data.weeks, axisLabel: {fontSize: 11, color: muted}},
            yAxis: {type: "value", minInterval: 1, splitLine: {lineStyle: {color: gridLine}}},
            series: [{name: "JD 发布数", type: "bar", data: rows, barMaxWidth: 54,
                itemStyle: {color: "#138272", borderRadius: [5,5,0,0]}, label: {show: true, position: "top"}}],
        });
    }

    function horizontal(id, rows, n, color) {
        const ordered = rows.slice().reverse();
        option(id, {
            grid: {left: "3%", right: 55, top: 16, bottom: 30, containLabel: true},
            tooltip: {confine: true, formatter: p => `${escape(p.name)}<br>${p.data.num} / ${n} 条 · ${p.value.toFixed(1)}%`},
            xAxis: {type: "value", min: 0, max: 100, axisLabel: {formatter: "{value}%"}, splitLine: {lineStyle: {color: gridLine}}},
            yAxis: {type: "category", data: ordered.map(x => x[0]), axisLabel: {width: 122, overflow: "truncate", color: muted}},
            series: [{type: "bar", data: ordered.map(([, num]) => ({value: percent(num,n), num})),
                barMaxWidth: 15, itemStyle: {color, borderRadius: [0,3,3,0]},
                label: {show: true, position: "right", formatter: p => p.value.toFixed(1) + "%", fontSize: 10}}],
        });
    }

    function roleDetail() {
        el("role-select").value = chosen.name;
        el("role-heading").textContent = chosen.name;
        const summary = [`${number.format(chosen.n)} 条 JD`, `门槛信号 ${chosen.score.toFixed(1)} 分`,
            `年限表达 ${pct(chosen.annual,chosen.n)}`, `学历表达 ${pct(chosen.degree,chosen.n)}`];
        if (chosen.cities.length) summary.push("主要地点 " + chosen.cities.slice(0, 3).map(([name, n]) => `${name} ${n}`).join("、"));
        el("role-summary").textContent = summary.join(" · ");
        const skills = chosen.topSkills[el("skill-scope").value].slice(0, 12);
        if (skills.length) horizontal("skills", skills, chosen.n, "#138272");
        else option("skills", {title: {text: "该口径没有关键词命中", left: "center", top: "middle", textStyle: {color: muted, fontSize: 14}}});
        horizontal("signals", data.metrics.map((x, i) => [x[0], chosen.flags[i]]), chosen.n, "#3874ac");
        el("examples").replaceChildren(...chosen.examples.map(job => {
            const li = document.createElement("li"), link = document.createElement("a"), p = document.createElement("p");
            link.href = "bytedance-jd/?id=" + encodeURIComponent(job.id);
            link.textContent = job.title + (job.locations.length ? " · " + job.locations.join("、") : "");
            p.textContent = job.text + (job.text.length === 230 ? "…" : "");
            li.append(link, p);
            return li;
        }));
        el("more-jds").href = "bytedance-jd/?direction=" + encodeURIComponent(chosen.name);
        trend();
    }

    function heatmap() {
        const kind = el("matrix-scope").value;
        const roles = visible.filter(r => r.n >= 25).slice(0, 8);
        if (!roles.includes(chosen)) roles.push(chosen);
        const termSums = new Map();
        for (const role of roles) for (const [term, n] of role.topSkills[kind]) {
            termSums.set(term, (termSums.get(term) || 0) + n);
        }
        const terms = [...termSums].sort((a,b) => b[1] - a[1] || a[0].localeCompare(b[0],"zh")).slice(0, 9).map(x => x[0]);
        const cells = roles.map(role => {
            const values = new Map(role.topSkills[kind]);
            // Outside the precomputed top list, coverage is not available to this visualization.
            return terms.map(term => values.get(term) ?? (values.size < 30 ? 0 : null));
        });
        option("matrix", {
            grid: {left: 140, right: 22, top: 24, bottom: 112},
            tooltip: {confine: true, formatter: p => {
                const [x, y, value, n] = p.value, role = roles[y];
                return `${escape(role.name)} · ${escape(terms[x])}<br>${n} / ${role.n} 条 · ${value.toFixed(1)}%`;
            }},
            xAxis: {type: "category", data: terms, axisLabel: {rotate: 32, interval: 0, color: muted}},
            yAxis: {type: "category", data: roles.map(r => r.name), axisLabel: {width: 128, overflow: "truncate", color: muted}},
            visualMap: {dimension: 2, min: 0, max: 100, calculable: false, orient: "horizontal", left: "center", bottom: 7,
                text: ["100%", "0%"], inRange: {color: ["#f2f7f6","#abd8ce","#008675"]}},
            series: [{type: "heatmap", data: cells.flatMap((row, y) => row.flatMap((n, x) =>
                n === null ? [] : [[x, y, percent(n, roles[y].n), n]])),
                label: {show: true, formatter: p => `${p.value[2].toFixed(0)}%`, color: ink, fontSize: 10}}],
        });
        const table = document.createElement("table");
        const heading = table.createTHead().insertRow();
        for (const value of ["方向（样本）", ...terms]) {
            const cell = document.createElement("th");
            cell.scope = "col"; cell.textContent = value; heading.append(cell);
        }
        const body = table.createTBody();
        roles.forEach((row, y) => {
            const tr = body.insertRow();
            tr.insertCell().textContent = `${row.name}（${row.n}）`;
            cells[y].forEach(n => { tr.insertCell().textContent = n === null ? "低于展示范围" : `${n} 条 · ${pct(n,row.n)}`; });
        });
        el("matrix-table").replaceChildren(table);
    }

    function selectRole(row) {
        chosen = row;
        roleDetail();
        scatter();
        heatmap();
    }

    function updateScope() {
        const filtered = el("scope").value === "client";
        visible = filtered ? data.directions.filter(r => data.tracks.includes(r.name)) : data.directions;
        if (!visible.includes(chosen)) chosen = visible[0];
        el("role-select").replaceChildren(...visible.map(r => new Option(`${r.name}（${r.n}）`, r.name)));
        fillRank("volume-rank", visible.slice(0, 10));
        const hard = visible.filter(r => r.n >= data.boundary.count && r.score >= data.boundary.score);
        fillRank("hard-rank", hard.sort((a,b) => b.score - a.score || b.n - a.n).slice(0, 10));
        if (!hard.length) el("hard-rank").replaceChildren(document.createTextNode("当前范围内没有达到两条参考线的方向。"));
        selectRole(chosen);
    }

    fetch("bytedance-analysis.json").then(response => {
        if (!response.ok) throw new Error("分析数据暂时无法读取");
        return response.json();
    }).then(payload => {
        data = payload;
        if (!window.echarts) throw new Error("图表库暂时无法加载。完整 JD 索引仍可使用。");
        for (const id of ["scatter", "trend", "skills", "signals", "matrix"]) charts[id] = echarts.init(el(id));
        directions = new Map(data.directions.map(r => [r.name, r]));
        [...new Set(data.directions.map(r => r.category))].forEach((name, i) => colors.set(name, palette[i % palette.length]));
        const largest = data.directions[0];
        const highest = data.directions.filter(r => r.n >= data.boundary.count && r.score >= data.boundary.score)
            .sort((a,b) => b.score - a.score || b.n - a.n)[0];
        chosen = highest || largest;
        el("insights").replaceChildren(
            stat(`${largest.name} · ${number.format(largest.n)} 条`, "岗位量最大的方向"),
            stat(highest ? `${highest.name} · ${highest.score.toFixed(1)} 分` : "高量高门槛方向",
                highest ? `同时超过两条参考线，覆盖 ${number.format(highest.n)} 条 JD` : "详见岗位量与门槛信号矩阵"),
            stat(`${number.format(data.totals.reduce((sum,n) => sum + n,0))} 条`, "快照中发布日期落在最近四周的 JD"),
        );
        for (const [name, weight, text] of data.metrics) {
            const item = document.createElement("li");
            item.textContent = `${name}（${weight} 分） · ${text}`;
            el("method").append(item);
        }
        charts.scatter.on("click", event => {
            const role = directions.get(event.name);
            if (role) { selectRole(role); el("role-detail").scrollIntoView({block: "start", behavior: "smooth"}); }
        });
        el("scope").addEventListener("change", updateScope);
        el("role-select").addEventListener("change", e => selectRole(directions.get(e.target.value)));
        el("trend-scope").addEventListener("change", trend);
        el("skill-scope").addEventListener("change", roleDetail);
        el("matrix-scope").addEventListener("change", heatmap);
        const observer = new ResizeObserver(() => Object.values(charts).forEach(chart => chart.resize()));
        Object.keys(charts).forEach(id => observer.observe(el(id)));
        updateScope();
        el("analysis-status").hidden = true;
    }).catch(e => {
        el("analysis-status").textContent = e.message;
        el("analysis-status").classList.add("error");
    });
})();
