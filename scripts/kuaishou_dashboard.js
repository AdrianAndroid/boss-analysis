(() => {
  const ink = '#172224';
  const muted = '#4e6062';
  const line = '#e4ede8';
  const accent = '#157360';
  const formatCount = new Intl.NumberFormat('zh-CN').format;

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
    const label = { show: true, position: 'right', color: ink, fontSize: 11 };
    const style = { borderRadius: [0, 4, 4, 0] };
    const series = paired ? data.series.map((name, index) => ({
      name,
      type: 'bar',
      barMaxWidth: 9,
      itemStyle: { ...style, color: data.colors[index] },
      label: { ...label, formatter: ({ data }) => data.text },
      data: data.rows.map(([, counts]) => {
        const count = counts[index];
        const value = rate(count, data.bases[index]);
        return { value, text: formatCount(count) + ' · ' + percent(value) };
      })
    })) : [{
      name: 'JD 数',
      type: 'bar',
      barMaxWidth: 13,
      showBackground: true,
      backgroundStyle: { color: '#edf4f0', borderRadius: 4 },
      itemStyle: { ...style, color: accent },
      label: { ...label, formatter: ({ data }) => data.text },
      data: data.rows.map(([, count]) => ({
        value: count,
        text: formatCount(count) + ' · ' + percent(rate(count, data.total))
      }))
    }];

    const max = Math.max(1, ...series.flatMap(({ data }) => data.map(point => point.value)));
    return {
      height: labels.length * (paired ? 36 : 31) + 14,
      option: {
        grid: { top: 6, bottom: 6, left: labelWidth + 5, right: 76 },
        xAxis: { type: 'value', show: false, max },
        yAxis: {
          ...categoryAxis(labels, { width: labelWidth - 7, overflow: 'break', lineHeight: 12 }),
          inverse: true
        },
        series
      }
    };
  }

  function columns(data, width) {
    const sums = data.rows.map(([, counts]) => counts.reduce((a, b) => a + b, 0));
    const chart = {
      height: 176,
      option: {
        grid: { top: 20, bottom: 30, left: 26, right: 5 },
        xAxis: categoryAxis(data.rows.map(([label]) => label.replace('—', '\n')), {
          fontSize: width < 360 ? 10 : 11,
          lineHeight: 12
        }),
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
    chart.option.series.push({
      type: 'line',
      data: sums,
      symbolSize: 1,
      lineStyle: { opacity: 0 },
      itemStyle: { color: 'transparent' },
      label: { show: true, position: 'top', color: ink, fontWeight: 600, fontSize: 11, distance: 3 }
    });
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
          text: formatCount(count) + '\n' + percent(value),
          itemStyle: { color: 'rgba(39,155,118,' + opacity + ')' }
        };
      }));
      groups.push({
        height: data.rows.length * 34 + 44,
        option: {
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
            itemStyle: { borderColor: '#fff', borderWidth: 2, borderRadius: 4 },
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
          kind === 'columns' ? columns(data, width) : horizontal(data, width, kind === 'paired')
        ];
        for (const { height, option } of layouts) {
          const panel = document.createElement('div');
          host.append(panel);
          panel.style.height = height + 'px';
          const chart = echarts.init(panel, null, { renderer: 'svg', width, height });
          charts.push(chart);
          chart.setOption({
            animation: false,
            textStyle: { fontFamily: 'system-ui, PingFang SC, Microsoft YaHei, sans-serif' },
            ...option
          });
        }
        visual.classList.add('chart-ready');
      } catch (error) {
        charts.forEach(chart => chart.dispose());
        charts = [];
        host.replaceChildren();
        visual.classList.remove('chart-ready');
        console.error('快手招聘图表加载失败', error);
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
