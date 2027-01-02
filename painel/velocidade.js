/* historico dos testes de velocidade. Download, upload e ping de cada link (um teste por hora) em linhas ao longo do tempo ou pela mediana de cada hora do dia,
   com uma tabela de contratado, mediana, minimo e maximo. O historico vem de /api/velocidade/historico: 7 dias na abertura, 24 h e 30 dias so quando o periodo
   e escolhido (o de 30 dias pesa uns 370 KB). Na TV o card nao aparece e nada e buscado. Sem a biblioteca de graficos a tabela continua mostrando os numeros. */
(function () {
  "use strict";
  const V = window.NOC, C = V.C, esc = V.esc, fmt = V.fmt;

  const put = (id, html) => { const el = document.getElementById(id); if (el) V.put(el, html); };
  const text = (id, value) => { const el = document.getElementById(id); if (el && el.textContent !== value) el.textContent = value; };
  const MIN = 60 * 1000;
  const FRESH_MS = 10 * MIN, RETRY_MS = MIN;
  /* o ultimo teste de todos os links mais velho que isto (3 testes seguidos sem chegar) vira aviso no cabecalho */
  const STALE_S = 3.5 * 3600;
  const METRICS = [["download", "Download"], ["upload", "Upload"], ["ping", "Ping"]];
  const VIEWS = [["time", "Ao longo do tempo"], ["hour", "Por hora do dia"]];
  const RANGES = [[24, "24 h"], [168, "7 dias"], [720, "30 dias"]];
  const RANGE_TEXT = { 24: "24 horas", 168: "7 dias", 720: "30 dias" };
  const HOURS = Array.from({ length: 24 }, (x, h) => String(h));
  const plural = (n, one, many) => n + " " + (n === 1 ? one : many);

  /* ---------------------------------------------------------------- busca e cache (por periodo) */
  V.speedCache = {};
  V.loadSpeedHistory = async function (hours) {
    const cached = V.speedCache[hours];
    if (cached && cached.pending) return cached.pending;
    if (cached && cached.at && Date.now() - cached.at < FRESH_MS) return cached.data;
    const pending = V.getJSON("/api/velocidade/historico?horas=" + hours, 60000).then(data => {
      V.speedCache[hours] = { data, at: Date.now() };
      return data;
    }).catch(error => {
      V.speedCache[hours] = { data: cached ? cached.data : null, at: cached ? cached.at : 0, error: error && error.name === "TimeoutError" ? "tempo esgotado" : String(error && error.message || error), failedAt: Date.now() };
      throw error;
    });
    V.speedCache[hours] = { data: cached ? cached.data : null, at: cached ? cached.at : 0, pending };
    pending.then(() => {}, () => {});
    return pending;
  };

  /** Periodo que vale agora (24 h, 7 dias ou 30 dias; a visao por hora do dia nao usa 24 h). */
  const hoursNow = () => C.speedRange(V.ui.speedRange, V.ui.speedView);

  /** Busca o periodo escolhido quando falta, esta velho (10 min) ou falhou ha mais de 1 min. Na TV nao busca. */
  V.ensureSpeed = function (retry) {
    if (V.ui.tv) return;
    const hours = hoursNow(), c = V.speedCache[hours];
    if (c && c.pending) return;
    if (c && c.at && Date.now() - c.at < FRESH_MS) return;
    if (c && c.error && !retry && Date.now() - (c.failedAt || 0) < RETRY_MS) return;
    V.loadSpeedHistory(hours).then(() => V.schedule(), () => V.schedule());
  };

  /** O que o card tem para mostrar do periodo: os dados (se ja chegaram), se esta buscando e o erro da ultima tentativa. */
  V.speedHistory = function (hours) {
    const c = V.speedCache[hours];
    if (c && c.data) return { data: c.data, at: c.at, loading: Boolean(c.pending), error: c.error || "" };
    return { data: null, at: 0, loading: !c || Boolean(c.pending), error: c && c.error || "" };
  };

  /** Parte da assinatura do desenho: muda quando chegam dados novos, troca a escolha ou o estado da busca. */
  V.speedState = function () {
    const ui = V.ui, hours = hoursNow(), info = V.speedHistory(hours);
    return [hours, ui.speedMetric, ui.speedView, info.at, info.data ? 1 : 0, info.loading ? 1 : 0, info.error].join("|");
  };

  /** Se o card quebrar, o resto do painel continua. */
  const guard = fn => function () {
    try { return fn.apply(this, arguments); } catch (error) {
      console.error(error);
      const tag = document.getElementById("speedState");
      if (tag) { tag.textContent = "Erro ao desenhar"; tag.className = "state-tag bad"; }
    }
  };

  /* ---------------------------------------------------------------- modelo (uma conta por mudanca de dados, escolha ou contrato) */
  const contractsOf = d => {
    const out = {};
    ((d && d.linkList) || []).forEach(l => { if (l && l.id && l.contract && typeof l.contract === "object") out[l.id] = l.contract; });
    return out;
  };
  const contractKey = contracts => Object.keys(contracts).sort().map(id => [id, contracts[id].download_mbps, contracts[id].upload_mbps, contracts[id].ignore_bandwidth_score].join(":")).join(",");
  let memo = { data: null, metric: "", contracts: "", model: null };
  function modelFor(data, metric, d) {
    const contracts = contractsOf(d), key = contractKey(contracts);
    if (memo.data === data && memo.metric === metric && memo.contracts === key) return memo.model;
    memo = { data, metric, contracts: key, model: C.speedModel(data, { metric, contracts }) };
    return memo.model;
  }

  /* ---------------------------------------------------------------- textos */
  const valueText = (m, v) => (v === null || v === undefined ? "—" : m.unit === "ms" ? fmt(v, v < 10 ? 1 : 0, " ms") : fmt(v, v < 100 ? 1 : 0, " Mbps"));
  const when = sec => (sec ? V.chartKit.hourMin(sec * 1000) : "—");

  function tagFor(info, m) {
    if (!info.data) return info.error ? ["Histórico indisponível", "state-tag warn"] : ["Consultando", "state-tag"];
    if (!m || !m.count) return ["Sem testes", "state-tag warn"];
    const age = V.serverNow() - m.lastAt;
    return age > STALE_S ? ["Último teste há " + C.formatDuration(age), "state-tag warn"] : [plural(m.count, "teste", "testes") + " · último há " + C.formatDuration(age), "state-tag"];
  }

  function noteFor(m, info, hours, view) {
    if (!info.data) return info.error ? "Não consegui carregar o histórico de velocidade (" + info.error + "). Nova tentativa em instantes." : "";
    if (!m || !m.count) return "";
    const cada = (V.CFG.velocidade || {}).cada_min;
    const parts = [view === "hour"
      ? "Cada ponto é a mediana dos testes daquela hora do dia nos últimos " + RANGE_TEXT[hours] + ", para ver em que horas o link rende menos. Um dia só não basta para uma mediana, por isso esta visão começa em 7 dias."
      : "Cada ponto é um teste de velocidade" + (cada ? ", um a cada " + (cada % 60 ? cada + " min" : cada === 60 ? "hora" : cada / 60 + " horas") + (V.UM ? "" : " em cada link") : "") + ". Onde faltaram mais de três testes seguidos a linha quebra, em vez de ligar dois pontos distantes.",
    "A tabela resume o período inteiro. A mediana pesa menos um teste isolado ruim do que a média."];
    if (m.links.some(l => l.contract && !l.judged)) parts.push("Sem a porcentagem do contratado: link com avaliar_velocidade: false no noc.yaml, ou teste feito contra um servidor a mais de 40 ms, que mede a distância e não o link.");
    if (info.error) parts.unshift("Não consegui atualizar agora (" + info.error + "); vale o que chegou antes.");
    else if (info.loading) parts.unshift("Atualizando…");
    return parts.join(" ");
  }

  /* ---------------------------------------------------------------- tabela */
  function tableFor(m) {
    const speed = m.metric !== "ping", cols = speed ? 8 : 6;
    const head = ["Link"].concat(speed ? ["Contratado", "Mediana", "% do contratado"] : ["Mediana"], ["Mínimo", "Máximo", "Último teste", "Testes"]);
    const rows = m.links.map(l => {
      const name = '<td><div class="speed-link"><i style="--c:' + V.opColor(l.id) + '"></i><strong>' + esc(V.opLabel(l.id, l.label)) + "</strong></div></td>";
      if (!l.count) return "<tr>" + name + '<td class="sp-none" colspan="' + (cols - 1) + '">Sem testes neste período</td></tr>';
      const cells = [];
      if (speed) cells.push(l.contract ? fmt(l.contract, 0, " Mbps") + (!l.judged ? "<small>não avaliado</small>" : "") : '<span class="sp-none">sem contrato</span>');
      cells.push("<b>" + valueText(m, l.median) + "</b>");
      if (speed) cells.push(l.pctOfContract === null ? "—" : fmt(l.pctOfContract, 0, "%"));
      cells.push(valueText(m, l.min), valueText(m, l.max), valueText(m, l.last) + "<small>" + esc(when(l.lastAt)) + "</small>", fmt(l.count, 0));
      return "<tr>" + name + cells.map(c => '<td class="num">' + c + "</td>").join("") + "</tr>";
    }).join("");
    return '<table class="speed-table"><thead><tr>' + head.map(h => "<th>" + h + "</th>").join("") + "</tr></thead><tbody>" + rows + "</tbody></table>";
  }

  /* ---------------------------------------------------------------- cabecalho do card */
  V.renderSpeed = guard(function (d) {
    const ui = V.ui;
    if (ui.tv) return;
    const hours = hoursNow(), view = ui.speedView === "hour" ? "hour" : "time", info = V.speedHistory(hours);
    const m = V.lastSpeed = info.data ? modelFor(info.data, ui.speedMetric, d) : null;
    const [label, cls] = tagFor(info, m), tag = document.getElementById("speedState");
    if (tag) { tag.textContent = label; tag.className = cls; }
    put("speedMetric", METRICS.map(([k, t]) => '<button type="button" data-act="speed-metric" data-metric="' + k + '" aria-pressed="' + (m ? m.metric === k : ui.speedMetric === k) + '">' + t + "</button>").join(""));
    put("speedView", VIEWS.map(([k, t]) => '<button type="button" data-act="speed-view" data-by="' + k + '" aria-pressed="' + (view === k) + '">' + t + "</button>").join(""));
    put("speedRange", RANGES.map(([h, t]) => {
      const off = view === "hour" && h < 168;
      return '<button type="button" data-act="speed-range" data-h="' + h + '" aria-pressed="' + (hours === h) + '"' + (off ? ' disabled title="A visão por hora do dia precisa de pelo menos 7 dias de testes"' : "") + ">" + t + "</button>";
    }).join(""));
    put("speedTable", m && m.count ? tableFor(m) : "");
    text("speedNote", noteFor(m, info, hours, view));
  });

  /* ---------------------------------------------------------------- grafico */
  let legendSel;
  const tipRow = (marker, name, value) => marker + " " + esc(name) + ": " + value;

  V.drawSpeed = guard(function () {
    const kit = V.chartKit, ui = V.ui, m = V.lastSpeed;
    if (ui.tv || !document.getElementById("speedChart")) return;
    const hours = hoursNow(), info = V.speedHistory(hours), hourView = ui.speedView === "hour";
    const chart = kit.ensure("speedChart");
    if (!chart) { kit.setEmpty("speedEmpty", "Biblioteca de gráficos indisponível. Os números estão na tabela abaixo."); return; }
    if (!m || !m.count) {
      chart.clear();
      const metric = (METRICS.find(x => x[0] === ui.speedMetric) || METRICS[0])[1].toLowerCase();
      kit.setEmpty("speedEmpty", info.data ? "Nenhum teste de " + metric + " neste período." : info.error ? "Histórico de velocidade indisponível agora (" + info.error + "). Isto não significa que a velocidade esteja boa ou ruim." : "Carregando o histórico…");
      return;
    }
    kit.setEmpty("speedEmpty", "");
    const p = kit.palette(), unit = m.unit, names = m.links.map(l => V.opLabel(l.id, l.label));
    const line = (l, i) => Object.assign({}, kit.lineLook(V.opColor(l.id), m.links.length), { emphasis: { focus: "series" }, name: names[i], type: "line", connectNulls: false });
    const series = m.links.map((l, i) => Object.assign(line(l, i), hourView
      ? { symbol: "circle", symbolSize: 6, data: l.byHour.map(x => x.median) }
      : { showSymbol: l.count <= 80, symbol: "circle", symbolSize: 5, data: l.line }));
    const axisText = { color: p.text, fontSize: 11 };
    chart.setOption({
      backgroundColor: "transparent", animation: false,
      legend: { show: !V.UM, top: 0, left: 0, width: "80%", type: "scroll", selected: legendSel, textStyle: { color: p.text, fontSize: 12 } },
      tooltip: Object.assign(kit.tooltipBase(), { trigger: "axis", confine: true, extraCssText: "border-radius:10px;max-width:min(22rem,92vw);white-space:normal", formatter: params => {
        const list = (params || []).filter(i => i && m.links[i.seriesIndex]);
        if (!list.length) return "";
        if (hourView) {
          return "<b>" + esc(list[0].axisValue) + " h</b> <small>(hora local)</small><br>" + list.map(i => {
            const cell = m.links[i.seriesIndex].byHour[i.dataIndex];
            return tipRow(i.marker, i.seriesName, cell && cell.median !== null ? "<b>" + valueText(m, cell.median) + "</b> <small>(" + plural(cell.count, "teste", "testes") + ")</small>" : "sem teste");
          }).join("<br>");
        }
        /* o eixo de tempo so traz a serie cujo ponto esta mais perto do cursor, e cada link testa em um minuto diferente: o teste de cada link vem do modelo */
        const sec = V.num(list[0].axisValue, null);
        if (sec === null) return "";
        return "<b>" + esc(kit.hourMin(sec)) + "</b><br>" + m.links.map((l, i) => {
          if (legendSel && legendSel[names[i]] === false) return "";
          const n = C.speedNearest(l, sec / 1000), dot = '<span style="display:inline-block;margin-right:4px;border-radius:10px;width:10px;height:10px;background-color:' + V.opColor(l.id) + '"></span>';
          if (!n || n.gap) return tipRow(dot, names[i], "sem teste");
          /* o teste mais perto pode ser de alguns minutos ou de uma hora atras: diz de quando e quando passa de 30 min */
          return tipRow(dot, names[i], "<b>" + valueText(m, n.value) + "</b>" + (n.distance > 30 * 60 ? " <small>(teste de " + esc(kit.hourMin(n.at * 1000)) + ")</small>" : ""));
        }).filter(Boolean).join("<br>");
      } }),
      grid: { top: 38, left: 8, right: 14, bottom: 28, containLabel: true },
      xAxis: hourView
        ? { type: "category", boundaryGap: false, data: HOURS, axisLabel: Object.assign({ hideOverlap: true, formatter: v => v + " h" }, axisText), axisLine: { lineStyle: { color: p.border } }, splitLine: { show: false } }
        : { type: "time", boundaryGap: false, axisLabel: Object.assign({ hideOverlap: true }, axisText), axisLine: { lineStyle: { color: p.border } }, splitLine: { show: false } },
      yAxis: { type: "value", min: 0, position: "right", name: unit, nameTextStyle: { color: p.text }, axisLabel: axisText, splitLine: { lineStyle: { color: p.border, opacity: 0.5 } } },
      series
    }, true);
    chart.off("legendselectchanged");
    chart.on("legendselectchanged", e => { legendSel = e.selected; });
  });
})();
