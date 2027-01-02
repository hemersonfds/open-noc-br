/* graficos (ECharts). Linha do tempo, comparativo WAN e graficos da gaveta. */
(function () {
  "use strict";
  const V = window.NOC, C = V.C, esc = V.esc;
  V.charts = {};
  const observers = {};

  function palette() {
    const s = getComputedStyle(document.documentElement), get = (name, fallback) => s.getPropertyValue(name).trim() || fallback;
    return { text: get("--muted", "#8c96a8"), border: get("--border", "#202531"), fg: get("--text", "#f4f7fb"), panel: get("--panel", "#090b10") };
  }

  function ensure(id) {
    const el = document.getElementById(id);
    if (!el || !window.echarts) return null;
    let chart = V.charts[id];
    if (chart && (chart.isDisposed() || chart.getDom() !== el)) { V.disposeChart(id); chart = null; }
    if (!chart) {
      chart = echarts.init(el, null, { renderer: "canvas" });
      V.charts[id] = chart;
      if (window.ResizeObserver) { observers[id] = new ResizeObserver(() => { if (!chart.isDisposed()) chart.resize(); }); observers[id].observe(el); }
    }
    return chart;
  }

  V.disposeChart = function (id) {
    if (observers[id]) { observers[id].disconnect(); delete observers[id]; }
    if (V.charts[id]) { if (!V.charts[id].isDisposed()) V.charts[id].dispose(); delete V.charts[id]; }
  };

  const tooltipBase = p => ({ trigger: "item", confine: true, backgroundColor: "rgba(3,4,6,.96)", borderColor: "rgba(168,85,247,.45)", textStyle: { color: "#f4f7fb", fontSize: 12 }, extraCssText: "border-radius:10px" });
  const hourMin = t => new Date(t).toLocaleString("pt-BR", { timeZone: V.FUSO, day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

  function setEmpty(wrapId, text) {
    const wrap = document.getElementById(wrapId);
    if (wrap) { wrap.textContent = text || ""; wrap.hidden = !text; }
  }

  /* Aparencia comum de toda linha do painel: curva suave e fundo quase transparente na cor da propria linha
     (mais leve quando ha varias linhas no mesmo grafico, para os fundos nao se embaralharem). Contagem de destinos
     (so ha valor inteiro) usa degrau em vez de curva, porque uma curva mostraria "meio destino". */
  const AREA_OPACITY = { one: .1, many: .06 };
  function lineLook(color, count, opts) {
    const look = { lineStyle: { width: 2, color }, itemStyle: { color }, areaStyle: { color, opacity: count > 1 ? AREA_OPACITY.many : AREA_OPACITY.one } };
    return opts && opts.step ? Object.assign(look, { step: "end" }) : Object.assign(look, { smooth: true });
  }

  /* ---------------------------------------------------------------- linha do tempo */
  let timelineToken = 0;
  V.drawTimeline = async function (d) {
    const token = ++timelineToken, hours = V.ui.tlHours;
    let history = null;
    try { history = hours === 24 && V.store.history.data ? V.store.history.data : await V.loadHistory(hours); } catch (error) { history = null; }
    if (token !== timelineToken) return;
    const ev = C.timelineEvents({ now: V.serverNow(), hours, problems: d.model.problems, history: (history && history.links) || [], maintenances: d.model.maintenances });
    V.lastTimeline = ev;
    const links = d.linkList.length ? d.linkList.map(l => ({ id: l.id, label: V.opLabel(l.id, l.label) })) : Object.keys(V.OPS).map(id => ({ id, label: V.opLabel(id) }));
    const laneIncidents = 0, laneLink = i => 2 + i, laneMaint = 2 + links.length + 0.5;
    const lanes = { [laneIncidents]: "Incidentes" };
    links.forEach((l, i) => { lanes[laneLink(i)] = l.label; });
    lanes[laneMaint] = "Manutenção";
    const nOut = Object.values(ev.outages).reduce((s, list) => s + list.length, 0);
    const note = ev.incidents.length + " incidente(s) iniciado(s) na janela" + (ev.before ? " e " + ev.before + " iniciado(s) antes dela" : "") + " · " + nOut + " queda(s) de link no histórico" +
      (history ? "" : " (histórico indisponível)") + " · " + ev.maintenances.length + " manutenção(ões)";
    const noteEl = document.getElementById("tlNote");
    if (noteEl) noteEl.textContent = note;
    document.querySelectorAll('#quick [data-badge="eventos"]').forEach(badge => { badge.textContent = ev.incidents.length + nOut ? String(ev.incidents.length + nOut) : ""; });
    const chart = ensure("timelineChart");
    if (!chart) { setEmpty("timelineEmpty", "Biblioteca de gráficos indisponível."); return; }
    setEmpty("timelineEmpty", "");
    const p = palette();
    const incidentData = ev.incidents.map(i => ({ value: [i.t, laneIncidents + (i.severity - 2.5) * 0.3], id: i.id, sev: i.severity, name: i.name, host: i.host,
      itemStyle: { color: C.severityInfo(i.severity).color, borderColor: "rgba(0,0,0,.55)", borderWidth: 1 }, symbolSize: 7 + i.severity * 1.8 }));
    const outageData = [];
    links.forEach((l, i) => (ev.outages[l.id] || []).forEach(o => outageData.push({ value: [o.from, Math.max(o.to, o.from + 60000), laneLink(i), o.peakLoss], id: l.id, label: l.label, itemStyle: { color: V.opColor(l.id) } })));
    const maintData = ev.maintenances.map(m => ({ value: [m.from, m.to, laneMaint, m.hosts], name: m.name, itemStyle: { color: "#f5a524" } }));
    const rect = (height) => (params, api) => {
      const a = api.coord([api.value(0), api.value(2)]), b = api.coord([api.value(1), api.value(2)]);
      return { type: "rect", shape: { x: a[0], y: a[1] - height / 2, width: Math.max(4, b[0] - a[0]), height }, style: api.style(), emphasis: { style: { opacity: 1 } } };
    };
    chart.setOption({
      backgroundColor: "transparent", animation: false,
      grid: { top: 14, left: 8, right: 18, bottom: 34, containLabel: true },
      tooltip: Object.assign(tooltipBase(), { formatter: params => {
        const d0 = params.data;
        if (params.seriesName === "Incidentes") return "<b>" + esc(d0.name) + "</b><br>" + esc(d0.host) + "<br>" + esc(C.severityInfo(d0.sev).label) + " · início " + esc(hourMin(d0.value[0])) + "<br><i>clique para abrir</i>";
        if (params.seriesName === "Quedas") return "<b>" + esc(d0.label) + "</b><br>" + esc(hourMin(d0.value[0])) + " → " + esc(hourMin(d0.value[1])) + "<br>perda máxima " + V.fmt(d0.value[3], 0, "%") + "<br><i>clique para abrir o link</i>";
        if (params.seriesName === "Manutenção") return "<b>" + esc(d0.name) + "</b><br>" + esc(hourMin(d0.value[0])) + " → " + esc(hourMin(d0.value[1])) + "<br>" + d0.value[3] + " host(s)";
        return "";
      } }),
      xAxis: { type: "time", min: ev.from, max: ev.to, axisLabel: { color: p.text, fontSize: 11, hideOverlap: true }, axisLine: { lineStyle: { color: p.border } }, splitLine: { show: true, lineStyle: { color: p.border, opacity: .35 } } },
      yAxis: { type: "value", inverse: true, min: -1.5, max: laneMaint + 0.8, interval: 0.5, splitLine: { show: false }, axisLine: { show: false }, axisTick: { show: false },
        axisLabel: { color: p.text, fontSize: 11, width: 110, overflow: "truncate", formatter: v => lanes[v] || "" } },
      dataZoom: [{ type: "inside", xAxisIndex: 0, filterMode: "none", zoomOnMouseWheel: true, moveOnMouseMove: true }],
      series: [
        { name: "Faixas", type: "scatter", data: [], silent: true, markLine: { silent: true, symbol: "none", label: { show: false }, lineStyle: { color: p.border, type: "dashed", opacity: .8 },
          data: Object.keys(lanes).map(y => ({ yAxis: Number(y) })).concat([{ xAxis: ev.to, lineStyle: { color: "#a855f7", type: "solid", opacity: .9 }, label: { show: true, formatter: "agora", color: "#a855f7", position: "insideEndTop" } }]) } },
        { name: "Quedas", type: "custom", renderItem: rect(12), encode: { x: [0, 1], y: 2 }, data: outageData, z: 3 },
        { name: "Manutenção", type: "custom", renderItem: rect(16), encode: { x: [0, 1], y: 2 }, data: maintData, z: 2, itemStyle: { opacity: .55 } },
        { name: "Incidentes", type: "scatter", data: incidentData, z: 5, emphasis: { scale: 1.5 } }
      ]
    }, true);
    chart.off("click");
    chart.on("click", params => {
      if (params.seriesName === "Incidentes") V.openDrawer("incident", params.data.id);
      else if (params.seriesName === "Quedas") V.openDrawer("link", params.data.id);
    });
    const empty = !ev.incidents.length && !nOut && !ev.maintenances.length;
    const windowText = hours === 168 ? "7 dias" : hours + " h";
    setEmpty("timelineEmpty", !empty ? "" : (V.store.overview.data ? "Nenhum evento na janela de " + windowText + "." : "Sem dados do Zabbix para a janela de " + windowText + ". Isto não significa que não haja eventos."));
  };

  V.resetTimelineZoom = () => { const chart = V.charts.timelineChart; if (chart) chart.dispatchAction({ type: "dataZoom", start: 0, end: 100 }); };

  /* ---------------------------------------------------------------- comparativo WAN */
  function latencyCap(links) {
    const values = [];
    links.forEach(l => (l.rtt || []).forEach(p => { const v = V.num(p.value); if (v !== null && v >= 0) values.push(v); }));
    if (values.length < 20) return null;
    values.sort((a, b) => a - b);
    const max = values[values.length - 1], p99 = values[Math.min(values.length - 1, Math.floor((values.length - 1) * 0.99))];
    if (max > 500 && p99 > 0 && max >= p99 * 3) {
      const padded = p99 * 1.25, step = padded > 500 ? 100 : padded > 250 ? 50 : padded > 100 ? 25 : 10;
      return Math.max(step, Math.ceil(padded / step) * step);
    }
    return null;
  }
  V.latencyCap = latencyCap;

  /* Um link so: a tela inteira e dele, entao a resposta vira a linha do valor tipico dentro da faixa do quanto variou, e as quedas
     aparecem em vermelho. Ponto a ponto, um dia inteiro na largura de um celular vira um borrao. */
  const PASSO = { 6: 180, 24: 600, 168: 3600 };
  function seriesDeUm(link, hours, metric) {
    const cor = V.opColor(link.id), nome = V.opLabel(link.id, link.label), passo = metric === "rtt" ? PASSO[hours] : 0;
    const quedas = { silent: true, itemStyle: { color: "rgba(243,72,91,.18)" }, data: C.findOutages(link).map(o => [{ xAxis: o.from }, { xAxis: Math.max(o.to, o.from + 60000) }]) };
    if (!passo) return null;
    /* ping que nao voltou chega como 0: nao e resposta rapida, e falta de resposta */
    const f = C.resumirSerie((link.rtt || []).map(x => (V.num(x.value, 0) > 0 ? x : { clock: x.clock, value: null })), passo), t = x => x.clock * 1000;
    const base = { type: "line", showSymbol: false, connectNulls: false, smooth: true };
    return { passo, faixas: f, series: [
      Object.assign({}, base, { name: nome, data: f.map(x => [t(x), x.mediana]), lineStyle: { width: 2, color: cor }, itemStyle: { color: cor }, z: 3, markArea: quedas }),
      Object.assign({}, base, { name: "menor", stack: "faixa", stackStrategy: "all", silent: true, data: f.map(x => [t(x), x.menor]), lineStyle: { width: 0, color: cor }, itemStyle: { color: cor } }),
      Object.assign({}, base, { name: "faixa", stack: "faixa", stackStrategy: "all", silent: true, data: f.map(x => [t(x), x.menor === null ? null : x.maior - x.menor]), lineStyle: { width: 0, color: cor }, itemStyle: { color: cor }, areaStyle: { color: cor, opacity: .28 } })
    ] };
  }
  const cada = s => (s < 3600 ? s / 60 + " min" : s === 3600 ? "hora" : s / 3600 + " h");

  let wanToken = 0;
  V.drawWan = async function () {
    const token = ++wanToken, hours = V.ui.range, metric = V.ui.metric;
    let data = null;
    try { data = hours === 24 && V.store.history.data ? V.store.history.data : await V.loadHistory(hours); } catch (error) { data = null; }
    if (token !== wanToken) return;
    const chart = ensure("wanChart");
    if (!chart) { setEmpty("wanEmpty", "Biblioteca de gráficos indisponível."); return; }
    const links = (data && data.links) || [];
    const hasData = links.some(l => (l[metric] || []).length);
    setEmpty("wanEmpty", hasData ? "" : (data ? "Nenhum histórico disponível neste período." : "Histórico indisponível nesta consulta. Nova tentativa em instantes."));
    const p = palette(), unit = metric === "loss" ? "%" : "ms";
    const um = V.UM && links.length === 1 ? seriesDeUm(links[0], hours, metric) : null, nota = document.getElementById("wanNote");
    nota.hidden = !um || !hasData;
    if (um) nota.textContent = "A linha é a resposta típica de cada " + cada(um.passo) + "; a faixa mostra o quanto ela variou. Em vermelho, quando o link caiu ou perdeu metade dos pacotes.";
    const series = um ? um.series : links.map(l => Object.assign({
      name: V.opLabel(l.id, l.label), type: "line", showSymbol: false, connectNulls: false, sampling: "lttb",
      data: (l[metric] || []).map(pt => [V.num(pt.clock, 0) * 1000, pt.value === null || pt.value === undefined ? null : V.num(pt.value)]),
      emphasis: { focus: "series" }
    }, lineLook(V.opColor(l.id), links.length)));
    chart.setOption({
      backgroundColor: "transparent", animation: false, color: series.map(s => s.lineStyle.color),
      legend: { show: !V.UM, top: 0, left: 0, type: "scroll", selected: V.ui.legend, textStyle: { color: p.text, fontSize: 12 } },
      tooltip: { trigger: "axis", confine: true, backgroundColor: "rgba(3,4,6,.96)", borderColor: "rgba(168,85,247,.45)", textStyle: { color: "#f4f7fb", fontSize: 12 },
        formatter: um ? params => {
          const x = um.faixas[params[0].dataIndex];
          return "<b>" + esc(hourMin(params[0].axisValue)) + "</b><br>" + (!x || x.mediana === null ? "sem leitura" : "<b>" + V.fmt(x.mediana, 1, " ms") + "</b><br><small>de " + V.fmt(x.menor, 1) + " a " + V.fmt(x.maior, 1, " ms") + "</small>");
        } : params => "<b>" + esc(hourMin(params[0].axisValue)) + "</b><br>" + params.filter(i => Array.isArray(i.value)).sort((a, b) => (V.num(b.value[1], -1)) - (V.num(a.value[1], -1)))
          .map(i => i.marker + " " + esc(i.seriesName) + ": <b>" + V.fmt(i.value[1], 2, " " + unit) + "</b>").join("<br>") },
      grid: { top: 38, left: 8, right: 14, bottom: 28, containLabel: true },
      xAxis: { type: "time", boundaryGap: false, axisLabel: { color: p.text, fontSize: 11, hideOverlap: true }, axisLine: { lineStyle: { color: p.border } }, splitLine: { show: false } },
      yAxis: { type: "value", min: 0, max: metric === "loss" ? 100 : (latencyCap(links) || undefined), position: "right", name: unit, nameTextStyle: { color: p.text }, axisLabel: { color: p.text, fontSize: 11, formatter: v => v + " " + unit }, splitLine: { lineStyle: { color: p.border, opacity: .5 } } },
      dataZoom: [{ type: "inside", filterMode: "none" }],
      series
    }, true);
    chart.off("legendselectchanged");
    chart.on("legendselectchanged", e => { V.ui.legend = e.selected; });
    chart.off("click");
    chart.on("click", params => { const link = links.find(l => V.opLabel(l.id, l.label) === params.seriesName); if (link) V.openDrawer("link", link.id); });
  };

  /* ---------------------------------------------------------------- gaveta: historico de um link */
  V.drawLinkChart = async function (domId, linkId, hours, metric, noteId) {
    let data;
    try { data = await V.loadHistory(hours); } catch (error) { setEmpty(domId + "Empty", "Histórico indisponível nesta consulta."); return; }
    const chart = ensure(domId);
    if (!chart) return;
    const link = ((data && data.links) || []).find(l => l.id === linkId) || {};
    const points = link[metric] || [], p = palette(), unit = metric === "loss" ? "%" : "ms";
    const outages = C.findOutages(link), stats = C.seriesStats(points);
    setEmpty(domId + "Empty", points.length ? "" : "Sem amostras nesta janela.");
    const note = document.getElementById(noteId);
    if (note) note.textContent = stats ? "Média " + V.fmt(stats.avg, 2) + " · p95 " + V.fmt(stats.p95, 2) + " · máx " + V.fmt(stats.max, 2) + " " + unit + " · " + outages.length + " queda(s) detectada(s) · " + stats.count + " amostras" : "";
    chart.setOption({
      backgroundColor: "transparent", animation: false,
      grid: { top: 18, left: 8, right: 14, bottom: 28, containLabel: true },
      tooltip: { trigger: "axis", confine: true, backgroundColor: "rgba(3,4,6,.96)", borderColor: "rgba(168,85,247,.45)", textStyle: { color: "#f4f7fb", fontSize: 12 },
        formatter: params => params[0] && Array.isArray(params[0].value) ? esc(hourMin(params[0].value[0])) + "<br><b>" + V.fmt(params[0].value[1], 2, " " + unit) + "</b>" : "" },
      xAxis: { type: "time", boundaryGap: false, axisLabel: { color: p.text, fontSize: 11, hideOverlap: true }, axisLine: { lineStyle: { color: p.border } }, splitLine: { show: false } },
      yAxis: { type: "value", min: 0, max: metric === "loss" ? 100 : (latencyCap([link]) || undefined), position: "right", axisLabel: { color: p.text, fontSize: 11, formatter: v => v + " " + unit }, splitLine: { lineStyle: { color: p.border, opacity: .5 } } },
      dataZoom: [{ type: "inside", filterMode: "none" }],
      series: [Object.assign({ type: "line", showSymbol: false, connectNulls: false, sampling: "lttb",
        data: points.map(pt => [V.num(pt.clock, 0) * 1000, pt.value === null || pt.value === undefined ? null : V.num(pt.value)]),
        markArea: { silent: true, itemStyle: { color: "rgba(243,72,91,.18)" }, data: outages.map(o => [{ xAxis: o.from }, { xAxis: Math.max(o.to, o.from + 60000) }]) },
        markLine: stats ? { silent: true, symbol: "none", label: { color: p.text, formatter: "média" }, lineStyle: { color: p.text, type: "dashed", opacity: .6 }, data: [{ yAxis: stats.avg }] } : undefined }, lineLook(V.opColor(linkId), 1))]
    }, true);
  };

  V.chartKit = { ensure, palette, tooltipBase, hourMin, setEmpty, lineLook };

  V.redrawCharts = function (d) {
    if (d) { V.drawTimeline(d); V.drawWan(); if (V.drawIcmpCharts) V.drawIcmpCharts(); }
    if (V.drawerRedraw) V.drawerRedraw();
  };
})();
