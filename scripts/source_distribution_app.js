/* 各来源岗位分布饼图看板：维度切换 + 总览饼图 + 12 个来源小饼图 + 月份趋势。
 * 数据由 build_source_distribution_pies.py 注入 <script id="distribution-data">。
 * 配色遵循 dataviz 规范的 8 色分类板（已通过 validate_palette.js light 校验），
 * 维度内全局 TOP7 实体固定取色，长尾统一中性灰，保证同一类别跨饼图同色。
 */
(function () {
  "use strict";

  const DATA = JSON.parse(document.getElementById("distribution-data").textContent);
  const PALETTE = DATA.palette;
  const NEUTRAL = "#9aa9a5";
  const OTHER = "#c6cfcb";

  const DIMS = [
    { key: "direction", label: "岗位方向（统一归类）" },
    { key: "category", label: "官网职位类别" },
    { key: "city", label: "工作城市" },
    { key: "month", label: "发布月份" },
    { key: "cohort", label: "来源内分组*" },
  ];

  // 默认用跨来源统一的岗位方向；各公司官网类别口径不一，在单来源视图下更准确。
  const state = { dim: "direction", source: "all" };
  const charts = new Map();

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const fmt = (n) => Number(n || 0).toLocaleString("zh-CN");

  // 每个维度的稳定实体→颜色表（种子为该维度全局 TOP7 名称）。
  const colorMaps = {};
  for (const dim of DIMS) {
    const map = new Map();
    (DATA.colorSeeds[dim.key] || []).forEach((name, i) => map.set(name, PALETTE[i]));
    map.set("其他", OTHER);
    colorMaps[dim.key] = map;
  }
  function colorFor(dim, name) {
    return colorMaps[dim].get(name) || NEUTRAL;
  }

  function pairsFor(sourceKey, dim) {
    if (sourceKey === "all") return (DATA.overall.dims[dim] || []).slice();
    const s = DATA.sources.find((x) => x.key === sourceKey);
    return s ? (s.dims[dim] || []).slice() : [];
  }
  function totalFor(sourceKey) {
    if (sourceKey === "all") return DATA.overall.count;
    const s = DATA.sources.find((x) => x.key === sourceKey);
    return s ? s.count : 0;
  }

  function pieOption(pairs, dim, mini) {
    const total = pairs.reduce((a, [, v]) => a + v, 0);
    return {
      color: PALETTE,
      tooltip: {
        trigger: "item",
        backgroundColor: "rgba(13,38,33,.94)",
        borderWidth: 0,
        padding: [8, 11],
        textStyle: { color: "#f2fbf7", fontSize: 12, lineHeight: 18 },
        extraCssText: "border-radius:9px;box-shadow:0 10px 26px -14px rgba(0,0,0,.55);",
        formatter: (p) => {
          const pct = total ? ((p.value / total) * 100).toFixed(1) : "0.0";
          return `${p.name}<br/><b>${fmt(p.value)}</b> 条 · ${pct}%`;
        },
      },
      legend: mini
        ? { type: "scroll", bottom: 0, icon: "circle", itemWidth: 8, itemHeight: 8,
            textStyle: { color: "#556662", fontSize: 10.5 }, pageIconSize: 10, pageTextStyle: { fontSize: 10 } }
        : { show: false },
      series: [
        {
          type: "pie",
          radius: mini ? ["40%", "64%"] : ["42%", "70%"],
          center: ["50%", mini ? "43%" : "47%"],
          avoidLabelOverlap: true,
          itemStyle: { borderColor: "#ffffff", borderWidth: 2, borderRadius: 5 },
          label: mini
            ? { show: false }
            : { show: true, color: "#3a4b47", fontSize: 11.5, lineHeight: 15,
                formatter: (p) => `${p.name}\n${p.percent.toFixed(1)}%` },
          labelLine: mini ? { show: false } : { length: 12, length2: 10, lineStyle: { color: "#9aa9a5" } },
          emphasis: { scale: true, scaleSize: 4, label: { fontWeight: 700 } },
          data: pairs.map(([name, value]) => ({
            name, value,
            itemStyle: { color: colorFor(state.dim, name) },
          })),
        },
      ],
    };
  }

  // ---------- 控制条 ----------
  function buildControls() {
    const tabs = $("#dim-tabs");
    tabs.innerHTML = "";
    for (const dim of DIMS) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "dim-tab" + (dim.key === state.dim ? " active" : "");
      btn.textContent = dim.label;
      btn.addEventListener("click", () => {
        state.dim = dim.key;
        $$(".dim-tab", tabs).forEach((b) => b.classList.toggle("active", b === btn));
        renderAll();
      });
      tabs.appendChild(btn);
    }
    const sel = $("#source-select");
    for (const s of DATA.sources) {
      const o = document.createElement("option");
      o.value = s.key;
      o.textContent = `${s.name}（${fmt(s.count)}）`;
      sel.appendChild(o);
    }
    sel.addEventListener("change", () => {
      state.source = sel.value;
      renderHero();
    });
  }

  // ---------- 主饼图 + 排行 + 数据表 ----------
  let heroChart;
  function renderHero() {
    const pairs = pairsFor(state.source, state.dim);
    const total = totalFor(state.source);
    if (!heroChart) heroChart = echarts.init($("#hero-pie"), null, { renderer: "svg" });
    heroChart.setOption(pieOption(pairs, state.dim, false), true);

    $("#hero-title").textContent =
      (state.source === "all" ? "全部来源" : DATA.sources.find((s) => s.key === state.source).name)
      + " · " + DIMS.find((d) => d.key === state.dim).label;
    $("#hero-sub").textContent = `共 ${fmt(total)} 条 JD；饼图按该维度的数量取前 7 项，其余并入「其他」。`;

    const max = pairs.reduce((a, [, v]) => Math.max(a, v), 0) || 1;
    $("#rank-list").innerHTML = pairs.map(([name, value]) => {
      const pct = total ? (value / total) * 100 : 0;
      const color = colorFor(state.dim, name);
      return `<li>
        <span class="rank-name"><i style="background:${color}"></i>${name}</span>
        <span class="rank-bar"><b style="width:${(value / max) * 100}%;background:${color}"></b></span>
        <span class="rank-val"><b>${fmt(value)}</b><small>${pct.toFixed(1)}%</small></span>
      </li>`;
    }).join("");

    $("#data-table").innerHTML =
      "<thead><tr><th>项</th><th>JD 数</th><th>占比</th></tr></thead><tbody>"
      + pairs.map(([name, value]) => {
        const pct = total ? ((value / total) * 100).toFixed(2) : "0.00";
        return `<tr><td>${name}</td><td>${fmt(value)}</td><td>${pct}%</td></tr>`;
      }).join("") + "</tbody>";
  }

  // ---------- 12 个来源小饼图 ----------
  function buildMinis() {
    const grid = $("#mini-grid");
    grid.innerHTML = "";
    for (const s of DATA.sources) {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "mini-card";
      card.dataset.key = s.key;
      card.innerHTML =
        `<span class="mini-head"><b>${s.name}</b><em>${fmt(s.count)} 条 · ${s.snapshot}</em></span>`
        + `<span class="mini-chart" id="mini-${s.key}"></span>`;
      card.addEventListener("click", () => {
        state.source = s.key;
        $("#source-select").value = s.key;
        renderHero();
        $("#detail").scrollIntoView({ behavior: "smooth", block: "start" });
      });
      grid.appendChild(card);
      const chart = echarts.init($(`#mini-${s.key}`, card), null, { renderer: "svg" });
      charts.set(s.key, chart);
    }
  }
  function renderMinis() {
    for (const s of DATA.sources) {
      const chart = charts.get(s.key);
      if (chart) chart.setOption(pieOption(s.dims[state.dim] || [], state.dim, true), true);
    }
  }

  // ---------- 月份趋势（正确的时间序列形式：单序列柱状） ----------
  let trendChart;
  function renderTrend() {
    const months = DATA.trend.months;
    trendChart = echarts.init($("#trend-chart"), null, { renderer: "svg" });
    trendChart.setOption({
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" },
        backgroundColor: "rgba(13,38,33,.94)", borderWidth: 0,
        textStyle: { color: "#f2fbf7", fontSize: 12 },
        formatter: (ps) => `${ps[0].name}<br/><b>${fmt(ps[0].value)}</b> 条在招 JD 标注该月` },
      grid: { left: 52, right: 18, top: 24, bottom: 56 },
      xAxis: { type: "category", data: months.map(([m]) => m),
        axisLine: { lineStyle: { color: "#c2c2c2" } }, axisTick: { show: false },
        axisLabel: { color: "#666666", fontSize: 10.5, rotate: 42 } },
      yAxis: { type: "value", splitLine: { lineStyle: { color: "#e7e7e7" } },
        axisLabel: { color: "#666666", fontSize: 11, formatter: (v) => (v >= 1000 ? (v / 1000) + "k" : v) } },
      series: [{
        type: "bar", data: months.map(([, v]) => v), barMaxWidth: 30,
        itemStyle: { color: "#257de0", borderRadius: [5, 5, 0, 0] },
        emphasis: { itemStyle: { color: "#1b64be" } },
      }],
    });
  }

  function renderAll() {
    renderHero();
    renderMinis();
  }

  window.addEventListener("DOMContentLoaded", () => {
    buildControls();
    buildMinis();
    renderTrend();
    renderAll();
    window.addEventListener("resize", () => {
      if (heroChart) heroChart.resize();
      if (trendChart) trendChart.resize();
      charts.forEach((c) => c.resize());
    });
  });
})();
