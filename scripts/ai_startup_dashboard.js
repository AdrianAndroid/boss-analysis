(() => {
  const cssVar = (name, fallback) => (getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback);
  const ink = cssVar('--chart-ink', '#1f2430');
  const inkSoft = cssVar('--chart-ink-soft', '#41485a');
  const muted = cssVar('--chart-muted', '#6b7280');
  const line = cssVar('--chart-line', '#e8ebf2');
  const accent = cssVar('--chart-accent', '#5b5bd6');
  const accentStrong = cssVar('--chart-accent-strong', '#4444c7');
  const accentLight = cssVar('--chart-accent-light', '#9a9af2');
  const accentSoft = cssVar('--chart-accent-soft', '#eef0ff');
  const accentRgb = cssVar('--chart-accent-rgb', '91,91,214');
  const formatCount = new Intl.NumberFormat('zh-CN').format;
  const tooltipBase = {
    backgroundColor: 'rgba(17, 19, 28, .94)',
    borderWidth: 0,
    padding: [8, 11],
    textStyle: { color: '#f7f8ff', fontSize: 12, lineHeight: 18 },
    extraCssText: 'border-radius:9px;box-shadow:0 10px 26px -14px rgba(0,0,0,.55);'
  };

  function rate(count, base) {
    return base ? 100 * count / base : 0;
  }

  function percent(value) {
    return value.toFixed(1) + '%';
  }

  function categoryAxis(data, axisLabel) {
    return {
      type: 'category', data,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { interval: 0, color: muted, fontSize: 11, ...axisLabel }
    };
  }

  function horizontal(data, width, paired) {
    const labels = data.rows.map(([label]) => label);
    const labelWidth = Math.min(paired ? 94 : 146, Math.round(width * (paired ? 0.26 : 0.34)));
    const label = { show: true, position: 'right', color: inkSoft, fontSize: paired ? 10.5 : 11 };
    const style = { borderRadius: [0, 5, 5, 0] };
    const series = paired ? data.series.map((name, index) => ({
      name,
      type: 'bar',
      barMaxWidth: 8,
      itemStyle: { ...style, color: data.colors[index] },
      label: { ...label, formatter: ({ data }) => data.text },
      data: data.rows.map(([, counts]) => {
        const count = counts[index];
        const value = rate(count, data.bases[index]);
        return {
          value,
          text: formatCount(count),
          count,
          pct: percent(value)
        };
      })
    })) : [{
      name: 'JD 数',
      type: 'bar',
      barMaxWidth: 14,
      showBackground: true,
      backgroundStyle: { color: accentSoft, borderRadius: 5 },
      itemStyle: {
        ...style,
        color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
          { offset: 0, color: accentStrong },
          { offset: 1, color: accentLight }
        ])
      },
      label: { ...label, formatter: ({ data }) => data.text },
      data: data.rows.map(([, count]) => ({
        value: count,
        text: formatCount(count) + ' · ' + percent(rate(count, data.total)),
        count,
        pct: percent(rate(count, data.total))
      }))
    }];

    const max = Math.max(1, ...series.flatMap(({ data }) => data.map(point => point.value)));
    return {
      height: labels.length * (paired ? 46 : 31) + (paired ? 18 : 14),
      option: {
        tooltip: {
          ...tooltipBase,
          trigger: 'item',
          formatter: ({ name, seriesName, data }) => {
            const value = paired ? `${formatCount(data.count)} 条 · ${data.pct}` : `${data.text}`;
            const title = seriesName && seriesName !== 'JD 数' ? `${name} · ${seriesName}` : name;
            return `<b>${title}</b><br/>${paired ? '命中' : 'JD 数'}：${value}`;
          }
        },
        grid: { top: 6, bottom: 6, left: labelWidth + 5, right: paired ? 88 : 76 },
        xAxis: { type: 'value', show: false, max },
        yAxis: {
          ...categoryAxis(labels, { width: labelWidth - 7, overflow: 'break', lineHeight: 12 }),
          inverse: true
        },
        series
      }
    };
  }

  function pie(data, width) {
    const total = data.rows.reduce((s, [, n]) => s + n, 0);
    const palette = [accent, accentLight, accentStrong, '#38bdf8', '#34d399', '#fbbf24', '#f87171', '#a78bfa', '#f472b6', '#2dd4bf'];
    const items = data.rows.map(([label, count], i) => ({
      name: label,
      value: count,
      itemStyle: { color: palette[i % palette.length] },
      label: { show: count / total > 0.03, formatter: `${label}\n${formatCount(count)} · ${(100*count/total).toFixed(1)}%`, color: ink, fontSize: 11, lineHeight: 14 },
      labelLine: { show: count / total > 0.03, length: 12, length2: 8 },
    }));
    return {
      height: Math.max(280, Math.min(420, data.rows.length * 28 + 80)),
      option: {
        tooltip: {
          ...tooltipBase,
          trigger: 'item',
          formatter: ({ name, value, percent }) => `<b>${name}</b><br/>${formatCount(value)} 条 · ${percent}%`,
        },
        series: [{
          type: 'pie',
          radius: ['38%', '68%'],
          center: ['42%', '50%'],
          avoidLabelOverlap: true,
          itemStyle: { borderColor: '#fff', borderWidth: 2, borderRadius: 4 },
          label: { show: true, color: ink, fontSize: 11 },
          labelLine: { length: 14, length2: 10 },
          data: items,
        }],
        legend: {
          orient: 'vertical',
          right: 8,
          top: 'center',
          textStyle: { color: inkSoft, fontSize: 11 },
          itemWidth: 14,
          itemHeight: 14,
          itemGap: 6,
          formatter: (name) => {
            const item = items.find(i => i.name === name);
            return item ? `${name}  ${formatCount(item.value)}` : name;
          },
        },
      },
    };
  }

  function columns(data, width) {
    const sums = data.rows.map(([, counts]) => counts.reduce((a, b) => a + b, 0));
    const chart = {
      height: 212,
      option: {
        tooltip: {
          ...tooltipBase,
          trigger: 'axis',
          axisPointer: { type: 'shadow', shadowStyle: { color: `rgba(${accentRgb}, .08)` } },
          formatter: params => {
            const index = params[0].dataIndex;
            const [label] = data.rows[index];
            const values = data.rows[index][1];
            const total = values.reduce((a, b) => a + b, 0);
            const rows = data.series.map((name, i) => {
              const dot = `<span style="display:inline-block;width:8px;height:8px;border-radius:2px;margin-right:6px;background:${data.colors[i]}"></span>`;
              return `<div>${dot}${name}：${formatCount(values[i])}</div>`;
            }).join('');
            return `<b>${label}</b>${rows}<div style="margin-top:4px;padding-top:4px;border-top:1px solid rgba(255,255,255,.18)">合计：${formatCount(total)} 条</div>`;
          }
        },
        grid: { top: 20, bottom: 56, left: 26, right: 5 },
        xAxis: {
          type: 'category',
          data: data.rows.map(([label]) => label.replace('—', '\n')),
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: {
            interval: 0,
            color: muted,
            fontSize: width < 360 ? 10 : 11,
            lineHeight: 12,
            formatter: (value, index) => value + '\n{total|共 ' + sums[index] + ' 条}',
            rich: {
              total: { color: inkSoft, fontSize: 10, fontWeight: 600, lineHeight: 14 }
            }
          }
        },
        yAxis: {
          type: 'value',
          minInterval: 1,
          splitNumber: 3,
          axisLabel: { color: muted, fontSize: 10 },
          splitLine: { lineStyle: { color: line } }
        },
        series: data.series.map((name, index) => ({
          name,
          type: 'bar',
          stack: 'jd',
          barMaxWidth: 52,
          itemStyle: { color: data.colors[index] },
          data: data.rows.map(([, counts]) => counts[index])
        }))
      }
    };
    return chart;
  }

  function heatmaps(data, width) {
    const labelWidth = Math.min(146, Math.round(width * 0.31));
    const maxColumns = Math.max(1, Math.floor((width - labelWidth - 8) / 49));
    const groups = [];
    for (let start = 0; start < data.headings.length; start += maxColumns) {
      const headings = data.headings.slice(start, start + maxColumns);
      const cellWidth = (width - labelWidth - 8) / headings.length;
      const points = data.rows.flatMap(([, values], row) => headings.map((_, column) => {
        const index = start + column;
        const count = values[index];
        const value = rate(count, data.bases[index]);
        const opacity = count ? 0.09 + Math.min(0.44, value * 0.0075) : 0;
        return {
          value: [column, row, value],
          count,
          pct: percent(value),
          label: { color: count ? ink : '#b6bccb' },
          text: formatCount(count) + '\n' + percent(value),
          itemStyle: { color: `rgba(${accentRgb},` + opacity + ')' }
        };
      }));
      groups.push({
        height: data.rows.length * 34 + 44,
        option: {
          tooltip: {
            ...tooltipBase,
            trigger: 'item',
            formatter: ({ data: point }) => {
              const row = data.rows[point.value[1]][0];
              const heading = data.headings[point.value[0]];
              return `<b>${row}</b><br/>${heading}：${formatCount(point.count)} 条 · ${point.pct}`;
            }
          },
          grid: { top: 39, bottom: 5, left: labelWidth, right: 5 },
          xAxis: {
            ...categoryAxis(headings, { width: cellWidth - 3, overflow: 'break', lineHeight: 12 }),
            position: 'top'
          },
          yAxis: {
            ...categoryAxis(data.rows.map(([name]) => name), {
              width: labelWidth - 8, overflow: 'break', lineHeight: 12
            }),
            inverse: true
          },
          series: [{
            type: 'heatmap',
            data: points,
            itemStyle: { borderColor: '#fff', borderWidth: 2, borderRadius: 5 },
            label: { show: true, color: ink, fontSize: 11, lineHeight: 13, formatter: ({ data }) => data.text }
          }]
        }
      });
    }
    return groups;
  }

  function update(visual) {
    const host = visual.querySelector('.chart-host');
    const data = JSON.parse(visual.querySelector('script').textContent);
    let lastWidth;
    let charts = [];

    const draw = () => {
      const width = Math.floor(visual.getBoundingClientRect().width);
      if (!width || width === lastWidth) return;
      lastWidth = width;
      charts.forEach(chart => chart.dispose());
      charts = [];
      host.replaceChildren();
      try {
        const kind = visual.dataset.chart;
        const layouts = kind === 'heatmap' ? heatmaps(data, width) : [
          kind === 'columns' ? columns(data, width) :
          kind === 'pie' ? pie(data, width) :
          horizontal(data, width, kind === 'paired')
        ];
        for (const { height, option } of layouts) {
          const panel = document.createElement('div');
          host.append(panel);
          panel.style.height = height + 'px';
          const chart = echarts.init(panel, null, { renderer: 'svg', width, height });
          charts.push(chart);
          chart.setOption({
            animation: true,
            animationDuration: 520,
            animationEasing: 'cubicOut',
            textStyle: { fontFamily: 'Inter, system-ui, PingFang SC, Microsoft YaHei, sans-serif' },
            ...option
          });
        }
        visual.classList.add('chart-ready');
      } catch (error) {
        charts.forEach(chart => chart.dispose());
        charts = [];
        host.replaceChildren();
        visual.classList.remove('chart-ready');
        console.error('招聘图表加载失败', error);
      }
    };
    draw();
    new ResizeObserver(draw).observe(visual);
  }

  window.addEventListener('DOMContentLoaded', () => {
    if (!window.echarts) return;
    document.querySelectorAll('.chart-visual').forEach(update);
  });
})();
