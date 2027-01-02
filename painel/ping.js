/* ping dos hosts (ICMP). Mapa por link, hosts anormais com a hora em que voltaram ao normal, comparativos e gaveta de um destino. */
(function () {
  "use strict";
  const V = window.NOC, C = V.C, esc = V.esc, fmt = V.fmt;

  const put = (id, html) => V.put(document.getElementById(id), html);
  const text = (id, value) => { const el = document.getElementById(id); if (el && el.textContent !== value) el.textContent = value; };
  const STATE = { down: "Sem ping", slow: "Ping alto", loss: "Perda de pacotes", ok: "Normal", unknown: "Sem leitura", discarded: "Descartado" };
  const COLOR = { down: "#f3485b", slow: "#f5a524", loss: "#ff8a3d", ok: "#10d99a", unknown: "#8c96a8", discarded: "#8c96a8" };
  const SOURCE = { zabbix: "Alerta ativo no Zabbix", historico: "Confirmado pelo histórico (ping dos últimos 5 min contra o ping normal do destino)", leitura: "Leitura mais recente do teste" };
  const ms = v => (v === null || v === undefined ? "—" : fmt(v, v < 10 ? 1 : 0, " ms"));
  const plural = (n, one, many) => n + " " + (n === 1 ? one : many);
  /** Estado mostrado de uma leitura: destino descartado (sem ping em nenhum link ha mais de C.ICMP_DISCARD_DAYS dias) aparece como "discarded", nao como sem ping, e sai da grade; a lista fica numa nota abaixo dela. */
  const view = e => (e.discarded ? "discarded" : e.state);
  const sevPill = state => '<span class="sev" style="--c:' + COLOR[state] + '">' + esc(STATE[state]) + "</span>";

  /** Data e hora de um instante; ano so quando e antigo (alertas do Zabbix abertos ha muito tempo). */
  function when(sec) {
    if (!sec) return "—";
    const old = V.serverNow() - sec > 150 * 86400;
    return new Date(sec * 1000).toLocaleString("pt-BR", Object.assign({ timeZone: V.FUSO, day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }, old ? { year: "numeric" } : { second: "2-digit" }));
  }

  /* ---------------------------------------------------------------- situacao do periodo */
  function periodInfo() {
    const ui = V.ui, info = V.icmpHistory(ui.icmpRange);
    return { hours: ui.icmpRange, loading: info.loading || (ui.icmpRange === 6 && !info.data && !info.error), error: info.error, data: info.data, fallback: ui.icmpRange === 6 && !info.data };
  }

  /** As 6 h so sao buscadas quando o periodo e escolhido ; renova a cada 10 min e tenta de novo 1 min depois de uma falha. */
  V.ensureIcmpRange = function (retry) {
    if (V.ui.icmpRange !== 6) return;
    const c = V.icmpCache[6];
    if (c && c.pending) return;
    if (c && c.at && Date.now() - c.at < 10 * 60 * 1000) return;
    if (c && c.error && !retry && Date.now() - (c.failedAt || 0) < 60 * 1000) return;
    V.loadIcmpHistory(6).then(() => V.schedule(), () => V.schedule());
  };

  /* ---------------------------------------------------------------- mapa por link */
  function linkTile(l, selected) {
    const c = l.counts, bad = c.down + c.slow + c.loss, on = selected === l.id;
    const cells = l.entries.filter(e => !e.discarded).map(e => '<button type="button" class="hm-cell st-' + view(e) + '" data-act="drawer" data-kind="icmp" data-id="' + esc(e.id) + '" aria-label="' + esc(e.name + ": " + STATE[view(e)]) + '" title="' +
      esc(e.name + " · " + STATE[view(e)] + (e.discarded ? " · sem ping há mais de " + C.ICMP_DISCARD_DAYS + " dias, fora da contagem" : (e.ms !== null ? " · " + ms(e.ms) : "") + (e.base !== null ? " · normal " + ms(e.base) : " · sem referência do ping normal"))) + '"></button>').join("");
    const parts = [c.down ? '<b class="n-down">' + c.down + "</b> sem ping" : "", c.slow ? '<b class="n-slow">' + c.slow + "</b> ping alto" : "", c.loss ? '<b class="n-loss">' + c.loss + "</b> com perda" : "",
      c.unknown ? "<span>" + c.unknown + " sem leitura</span>" : ""].filter(Boolean);
    const off = c.discarded ? "<span>" + plural(c.discarded, "descartado", "descartados") + "</span>" : "";
    return '<article class="icmp-link' + (bad ? (c.down ? " bad" : " warn") : "") + (on ? " on" : "") + '" style="--accent:' + V.opColor(l.id) + '">' +
      '<button type="button" class="icmp-pick" data-act="icmp-link" data-id="' + esc(l.id) + '" aria-pressed="' + on + '" title="Mostrar só os hosts deste link na tabela">' + V.logoChip(l.id) +
      "<strong>" + esc(V.opLabel(l.id, l.label)) + '</strong><span class="badge ' + (c.total ? (bad ? (c.down ? "bad" : "warn") : c.unknown ? "" : "ok") : "") + '">' + (!c.total ? "Sem dados" : !bad && c.unknown ? (c.unknown === c.total ? "Sem leitura" : "Leitura incompleta") : bad ? plural(bad, "com problema", "com problema") : "Tudo normal") + "</span></button>" +
      '<p class="icmp-counts">' + (parts.length ? parts.concat(off ? [off] : []).join(" · ") : (c.total ? (c.discarded ? (c.total > c.discarded ? "Demais destinos normais · " : "") + off : "Todos os " + c.total + " destinos normais") : "Sem destinos")) + "</p>" +
      '<div class="hm" role="group" aria-label="Destinos de ' + esc(V.opLabel(l.id, l.label)) + '">' + cells + "</div></article>";
  }

  const legend = ov => '<p class="legend-line icmp-legend" aria-hidden="true">' + ["ok", "slow", "loss", "down", "unknown"].map(s => '<span><span class="hm-key st-' + s + '"></span>' + esc(STATE[s]) + "</span>").join("") +
    "<small>" + (V.UM ? "Cada quadrado é um destino." : "Cada quadrado é um destino, na mesma ordem em todos os links.") + " Toque para ver o detalhe.</small></p>";

  /** Nota abaixo da grade: quem foi ocultado e por que. Idade "mais de N dias" quando o Zabbix nao guarda o comeco (tendencias de 30 dias). */
  const hiddenNote = ov => !ov.discarded.length ? "" : '<p class="note icmp-hidden">Ocultos da grade: ' + ov.discarded.map(x => esc(x.name) + " (sem ping há " + (x.atLeast ? "mais de " : "") +
    plural(Math.floor(x.seconds / 86400), "dia", "dias") + ")").join(", ") + ". Sem ping em nenhum link há mais de " + C.ICMP_DISCARD_DAYS +
    " dias (pelo histórico do Zabbix): saem da grade, da contagem e da tabela e voltam assim que responderem em qualquer link.</p>";

  function stateTag(ov, known) {
    const c = ov.counts, bad = c.down + c.slow + c.loss;
    const el = document.getElementById("icmpState"), falta = !bad && c.unknown > 0;
    el.textContent = !known ? "Sem dados" : (bad ? bad + " com problema" : falta ? c.unknown + " sem leitura" : "Tudo normal") + (ov.discarded.length ? " · " + plural(ov.discarded.length, "descartado", "descartados") : "");
    el.className = "state-tag " + (!known ? "warn" : c.down ? "bad" : bad || falta ? "warn" : "ok");
  }

  /* ---------------------------------------------------------------- tabela de hosts anormais */
  function rowsFor(ov) {
    const ui = V.ui;
    let rows = ov.rows;
    if (ui.icmpLink) rows = rows.filter(r => r.linkId === ui.icmpLink);
    if (ui.icmpShow === "now") rows = rows.filter(r => r.now);
    else if (ui.icmpShow === "back") rows = rows.filter(r => !r.now);
    return rows;
  }

  function problemRow(r) {
    const now = V.serverNow();
    const begin = r.from === null ? '<span class="muted" title="O histórico deste período não mostra o início">—</span>' :
      esc(when(r.from)) + (r.source === "zabbix" && r.now ? "<small>alerta do Zabbix</small>" : r.startedBefore ? "<small>já estava assim ao abrir a janela</small>" : "");
    const back = r.now ? '<span class="tag bad">ainda anormal</span>' : r.recovered ? '<span class="tag ok">voltou há pouco</span>' :
      esc(when(r.to)) + "<small>" + esc(C.plainAge(now - r.to)) + "</small>";
    const duration = r.duration === null ? "—" : (r.now && r.startedBefore && r.source !== "zabbix" ? "mais de " : "") + C.formatDuration(r.duration) + (r.now ? " e contando" : "");
    const reading = r.state === "down" ? "sem resposta" : ms(r.now ? r.ms : r.peakMs) + (r.now ? "" : "<small>pico</small>");
    return '<tr class="icmp-row" style="--c:' + COLOR[r.state] + '" data-act="drawer" data-kind="icmp" data-id="' + esc(r.id) + '" tabindex="0" role="button">' +
      '<td class="icmp-dest" data-l="Destino"><strong>' + esc(r.name) + "</strong><small>" + (r.base !== null ? "normal " + ms(r.base) : "sem referência do normal") + "</small></td>" +
      '<td class="icmp-linkcell" data-l="Link"><span class="lk-chip"><i style="--c:' + V.opColor(r.linkId) + '"></i> ' + esc(V.opLabel(r.linkId, r.linkLabel)) + "</span></td>" +
      '<td data-l="Situação">' + sevPill(r.state) + '</td><td class="num ping' + (r.state === "down" ? " none" : "") + '" data-l="Ping">' + reading + '</td><td class="num" data-l="Começou">' + begin +
      '</td><td class="num" data-l="Voltou ao normal">' + back + '</td><td class="num" data-l="Duração">' + esc(duration) + "</td></tr>";
  }

  function renderProblems(ov, known, period) {
    const ui = V.ui;
    put("icmpShow", [["all", "Todos"], ["now", "Anormais agora"], ["back", "Já voltaram ao normal"]].map(([k, t]) => '<button type="button" data-act="icmp-show" data-by="' + k + '" aria-pressed="' + (ui.icmpShow === k) + '">' + t + "</button>").join(""));
    put("icmpRange", [[1, "1 h"], [6, "6 h"]].map(([h, t]) => '<button type="button" data-act="icmp-range" data-h="' + h + '" aria-pressed="' + (ui.icmpRange === h) + '">' + t + "</button>").join(""));
    const rows = rowsFor(ov), limit = V.ui.tv ? 8 : ui.icmpLimit;
    let html;
    if (!known) html = '<p class="empty">Sem dados do ping agora (carregando ou API indisponível). Isto não significa que os destinos estejam bem.</p>';
    else if (!rows.length) {
      const scope = ui.icmpLink ? " neste link" : "";
      html = '<p class="empty ' + (ui.icmpShow === "back" || !period.data ? "" : "good") + '">' + (ui.icmpShow === "back"
        ? (period.data ? "Nenhum host voltou ao normal" + scope + " dentro da janela de " + period.hours + " h." : "Histórico indisponível: não há como saber quando os hosts voltaram ao normal.")
        : ov.counts.down + ov.counts.slow + ov.counts.loss ? "Nenhum host nesta seleção." : "Nenhum host anormal agora" + scope + ".") + "</p>";
    } else {
      const head = ["Destino", "Link", "Situação", "Ping", "Começou", "Voltou ao normal", "Duração"].map(h => "<th>" + h + "</th>").join("");
      html = '<table class="icmp-table"><thead><tr>' + head + "</tr></thead><tbody>" + rows.slice(0, limit).map(problemRow).join("") +
        (rows.length > limit ? '<tr class="more"><td colspan="7"><button type="button" data-act="icmp-more">Mostrar mais ' + Math.min(20, rows.length - limit) + " (restam " + (rows.length - limit) + ")</button></td></tr>" : "") + "</tbody></table>";
    }
    put("icmpTable", html);
    const goneEl = document.getElementById("icmpDiscarded");  /* a nota dos descartados agora fica abaixo da grade (hiddenNote) */
    if (goneEl) { goneEl.hidden = true; goneEl.textContent = ""; }
    let note;
    if (!known) note = "";
    else if (period.fallback) note = period.loading ? "Carregando as 6 horas (o Zabbix leva alguns segundos); enquanto isso vale a última hora." : "Não consegui carregar as 6 horas agora (" + (period.error || "sem resposta") + "); mostrando a última hora.";
    else if (!period.data) note = "O histórico do ping não respondeu" + (period.error ? " (" + period.error + ")" : "") + ": só aparecem os hosts anormais agora, sem a hora em que voltaram ao normal.";
    else note = "Janela de " + (period.hours === 1 ? "1 hora" : period.hours + " horas") + " (" + (ov.from ? V.time(ov.from) + " a " + V.time(ov.to) : "sem amostras") + "). O Zabbix só informa alertas ativos: a hora em que um host voltou ao normal é calculada pelo histórico do ping, com as mesmas janelas dos gatilhos (3 testes sem resposta, perda acima de 20% em 5 min), e pode chegar alguns minutos depois da volta real. Ping alto não usa número fixo: é o ping dos últimos 5 min (mediana, que um pico isolado não move) acima de 1,5 vez o ping normal do próprio destino (a mediana da janela) e pelo menos 20 ms acima dele. Se um destino ficou lento por mais da metade da janela, o normal dele sobe junto; a janela de 6 h ajuda.";
    if (known && period.data && ov.zabbixSlowOk) note += ov.zabbixSlowOk === 1
      ? " 1 destino tem alerta de ping alto no Zabbix (limite fixo), mas está dentro do normal dele e não aparece como anormal."
      : " " + ov.zabbixSlowOk + " destinos têm alerta de ping alto no Zabbix (limite fixo), mas estão dentro do normal deles e não aparecem como anormais.";
    text("icmpNote", note);
  }

  /* ---------------------------------------------------------------- comparativos: opcoes */
  function destinations(ov) {
    const map = new Map();
    for (const l of ov.links) for (const e of l.entries) {
      const slot = map.get(e.name) || { name: e.name, bad: 0 };
      if (!e.discarded && (e.state === "down" || e.state === "slow" || e.state === "loss")) slot.bad++;
      map.set(e.name, slot);
    }
    return [...map.values()].sort((a, b) => (C.fold(a.name) < C.fold(b.name) ? -1 : 1));
  }
  V.icmpDestination = function (ov) {
    const list = destinations(ov);
    if (V.ui.icmpDest && list.some(x => x.name === V.ui.icmpDest)) return V.ui.icmpDest;
    const worst = list.filter(x => x.bad).sort((a, b) => b.bad - a.bad)[0];
    return worst ? worst.name : (list[0] ? list[0].name : "");
  };

  function renderCompareHead(ov) {
    const ui = V.ui;
    put("icmpMetric", [["median", "Ping típico"], ["loss", "Perda média"], ["bad", "Destinos com problema"]].map(([k, t]) => '<button type="button" data-act="icmp-metric" data-metric="' + k + '" aria-pressed="' + (ui.icmpMetric === k) + '">' + t + "</button>").join(""));
    put("icmpScope", [["all", "Todos"], ["national", "Nacionais"], ["international", "Internacionais"]].map(([k, t]) => '<button type="button" data-act="icmp-scope" data-by="' + k + '" aria-pressed="' + (ui.icmpScope === k) + '">' + t + "</button>").join(""));
    const sel = V.icmpDestination(ov);
    put("icmpDest", destinations(ov).map(x => '<option value="' + esc(x.name) + '"' + (x.name === sel ? " selected" : "") + ">" + (x.bad ? "● " : "") + esc(x.name) + "</option>").join(""));
  }

  /* ---------------------------------------------------------------- secao */
  V.renderIcmp = function (d) {
    const ov = d.icmp, data = V.store.icmp.data, known = Boolean(data && Array.isArray(data.links) && data.links.length);
    stateTag(ov, known);
    const period = periodInfo();
    put("icmpLinks", known ? legend(ov) + '<div class="icmp-grid">' + ov.links.map(l => linkTile(l, V.ui.icmpLink)).join("") + "</div>" + hiddenNote(ov) :
      '<p class="empty">Sem dados do ping agora (carregando ou API indisponível). Isto não significa que os destinos estejam bem.</p>');
    renderProblems(ov, known, period);
    renderCompareHead(ov);
  };

  /* ---------------------------------------------------------------- graficos */
  function emptyText(period) {
    if (period.data) return "";
    if (period.error && !period.loading) return "Histórico do ping indisponível nesta consulta. Nova tentativa em instantes.";
    return "Carregando o histórico do ping…";
  }

  const axisTip = (unit, digits) => params => "<b>" + esc(V.chartKit.hourMin(params[0].axisValue)) + "</b><br>" + params.filter(i => Array.isArray(i.value) && i.value[1] !== null && i.value[1] !== undefined)
    .sort((a, b) => V.num(b.value[1], -1) - V.num(a.value[1], -1)).map(i => i.marker + " " + esc(i.seriesName) + ": <b>" + fmt(i.value[1], digits, unit ? " " + unit : "") + "</b>").join("<br>");

  function lineOptions(series, unit, digits, p, extra) {
    return Object.assign({
      backgroundColor: "transparent", animation: false, color: series.map(s => s.lineStyle.color),
      legend: { show: !V.UM, top: 0, left: 0, type: "scroll", textStyle: { color: p.text, fontSize: 12 } },
      tooltip: { trigger: "axis", confine: true, backgroundColor: "rgba(3,4,6,.96)", borderColor: "rgba(168,85,247,.45)", textStyle: { color: "#f4f7fb", fontSize: 12 }, formatter: axisTip(unit, digits) },
      grid: { top: 38, left: 8, right: 14, bottom: 28, containLabel: true },
      xAxis: { type: "time", boundaryGap: false, axisLabel: { color: p.text, fontSize: 11, hideOverlap: true }, axisLine: { lineStyle: { color: p.border } }, splitLine: { show: false } },
      yAxis: { type: "value", min: 0, minInterval: unit === "destinos" ? 1 : undefined, position: "right", name: unit, nameTextStyle: { color: p.text }, axisLabel: { color: p.text, fontSize: 11 }, splitLine: { lineStyle: { color: p.border, opacity: .5 } } },
      dataZoom: [{ type: "inside", filterMode: "none" }], series
    }, extra);
  }

  let compareToken = 0;
  function drawCompare() {
    const kit = V.chartKit, ui = V.ui, token = ++compareToken;
    const chart = kit.ensure("icmpCompareChart");
    const period = periodInfo();
    if (!chart) { kit.setEmpty("icmpCompareEmpty", "Biblioteca de gráficos indisponível."); return; }
    const analysis = V.icmpAnalysis();
    if (!analysis || token !== compareToken) { chart.clear(); kit.setEmpty("icmpCompareEmpty", emptyText(period) || "Sem amostras neste período."); return; }
    const metric = ui.icmpMetric, key = metric === "bad" ? "bad" : metric === "loss" ? "loss" : "median";
    const unit = metric === "bad" ? "destinos" : metric === "loss" ? "%" : "ms", digits = metric === "bad" ? 0 : 1;
    const agg = C.icmpAggregate(analysis, { bucketS: ui.icmpRange === 6 ? 120 : 60, scope: ui.icmpScope });
    const hasData = agg.some(l => l.points.some(pt => pt[key] !== null && pt[key] !== undefined));
    kit.setEmpty("icmpCompareEmpty", hasData ? "" : "Sem amostras neste período.");
    const p = kit.palette();
    const series = agg.map(l => Object.assign({ name: V.opLabel(l.id, l.label), type: "line", showSymbol: false, connectNulls: false,
      data: l.points.map(pt => [pt.t * 1000, pt[key] === undefined ? null : pt[key]]), emphasis: { focus: "series" } }, kit.lineLook(V.opColor(l.id), agg.length, { step: metric === "bad" })));
    chart.setOption(lineOptions(series, unit, digits, p, { yAxis: { type: "value", min: 0, minInterval: metric === "bad" ? 1 : undefined, position: "right", name: unit, nameTextStyle: { color: p.text }, axisLabel: { color: p.text, fontSize: 11 }, splitLine: { lineStyle: { color: p.border, opacity: .5 } } } }), true);
    chart.off("click");
    chart.on("click", params => { const link = agg.find(l => V.opLabel(l.id, l.label) === params.seriesName); if (link) { V.ui.icmpLink = V.ui.icmpLink === link.id ? "" : link.id; V.schedule(); } });
  }

  function drawDest() {
    const kit = V.chartKit, ui = V.ui;
    const chart = kit.ensure("icmpDestChart");
    const period = periodInfo();
    if (!chart) { kit.setEmpty("icmpDestEmpty", "Biblioteca de gráficos indisponível."); return; }
    const analysis = V.icmpAnalysis(), d = V.last;
    if (!analysis || !d) { chart.clear(); kit.setEmpty("icmpDestEmpty", emptyText(period) || "Sem amostras neste período."); return; }
    const dest = V.icmpDestination(d.icmp);
    const found = analysis.links.map(l => ({ l, r: l.routes.find(x => x.name === dest) })).filter(x => x.r && x.r.cls.t.length);
    kit.setEmpty("icmpDestEmpty", found.length ? "" : (dest ? "Este destino não tem amostras no período (o teste não devolveu leituras)." : "Sem destinos."));
    const p = kit.palette();
    /* sem linha de limite: o normal e proprio de cada link e aparece na gaveta de cada rota */
    const series = found.map(({ l, r }) => Object.assign({ name: V.opLabel(l.id, l.label), type: "line", showSymbol: false, connectNulls: false, sampling: "lttb",
      data: r.cls.t.map((t, k) => [t * 1000, r.cls.ms[k]]), emphasis: { focus: "series" } }, kit.lineLook(V.opColor(l.id), found.length)));
    chart.setOption(lineOptions(series, "ms", 1, p), true);
    chart.off("click");
    chart.on("click", params => { const hit = found.find(x => V.opLabel(x.l.id, x.l.label) === params.seriesName); if (hit) V.openDrawer("icmp", hit.l.id + "|" + hit.r.raw); });
  }

  V.drawIcmpCharts = function () { drawCompare(); drawDest(); };

  /* ---------------------------------------------------------------- gaveta de um destino */
  const kit = () => V.drawerKit;

  function icmpView(d, id) {
    const k = kit(), cut = id.indexOf("|"), linkId = id.slice(0, cut), raw = id.slice(cut + 1);
    const link = d.icmp.links.find(l => l.id === linkId), entry = link && link.entries.find(e => e.raw === raw);
    if (!entry) return k.missing("Este destino não está na lista do ping agora (a API ainda não respondeu ou o destino saiu da lista).");
    const analysis = V.icmpAnalysis(), a = analysis && analysis.links.find(l => l.id === linkId), route = a && a.routes.find(r => r.raw === raw);
    const eps = route ? route.episodes : [];
    const now = V.serverNow();
    const same = d.icmp.links.map(l => l.entries.find(e => e.name === entry.name && e.id !== entry.id)).filter(Boolean);
    const open = d.icmp.rows.find(r => r.id === entry.id && r.now);
    const high = entry.base !== null ? Math.max(entry.base * 1.5, entry.base + 20) : null;
    const off = entry.discarded ? d.icmp.discarded.find(x => C.fold(x.name) === C.fold(entry.name)) : null;
    const html = '<div class="dr-head" style="--c:' + COLOR[view(entry)] + '">' + sevPill(view(entry)) + (off ? '<p class="muted tech">Descartado: sem ping em nenhum link há ' + (off.atLeast ? "mais de " : "") + esc(plural(Math.floor(off.seconds / 86400), "dia", "dias")) + ' (' + (off.atLeast ? "o histórico do Zabbix guarda 30 dias" : "desde " + esc(when(off.since))) + '). Não entra na contagem de problemas e volta a contar assim que responder.</p>' : "") + (entry.source ? '<p class="muted tech">' + esc(SOURCE[entry.source]) + (open && open.from ? ", desde " + esc(when(open.from)) : "") + "</p>" : "") +
      (entry.state === "unknown" ? '<p class="muted tech">O Zabbix não tem leitura recente deste destino: o item de ping não está recebendo valores. Isso não é o mesmo que estar fora do ar.</p>' : "") + "</div>" +
      '<dl class="facts">' + k.fact("Link", esc(V.opLabel(entry.linkId, entry.linkLabel))) + k.fact("Destino", esc(entry.name) + (entry.scope ? " · " + (entry.scope === "national" ? "nacional" : "internacional") : "")) +
      k.fact("Ping agora", entry.state === "down" ? "sem resposta" : ms(entry.ms)) + k.fact("Perda agora", entry.loss === null ? "—" : fmt(entry.loss, 1, " %")) +
      k.fact("Ping normal deste destino", entry.base !== null ? ms(entry.base) + " (mediana da janela)" : "sem referência (poucas leituras)") + k.fact("Passa a ser alto acima de", high !== null ? ms(high) : "—") + k.fact("Nome técnico", "<code>" + esc(entry.raw) + "</code>") + "</dl>" +
      (entry.zabbixSlowOnly ? '<p class="muted tech">O Zabbix mantém um alerta de ping alto para este destino, mas ele usa um limite fixo. Frente ao ping normal deste destino, a resposta de agora está dentro do esperado.</p>' : "") +
      (entry.incidentId ? '<div class="list">' + k.rowButton("incident", entry.incidentId, "Ver o alerta no Zabbix", "Abre os detalhes do alerta ativo deste destino", k.cnt("•", COLOR[entry.state])) + "</div>" : "") +
      "<h4>Episódios na janela de " + V.ui.icmpRange + " h</h4>" +
      (eps.length ? '<div class="list">' + eps.slice().reverse().map(e => '<div class="row static"><b class="cnt" style="--c:' + COLOR[e.kind] + '">' + (e.kind === "down" ? "×" : e.kind === "slow" ? "↑" : "%") + "</b><span><strong>" + esc(when(e.from)) + " → " + (e.ongoing ? "ainda anormal" : esc(when(e.to))) +
        "</strong><small>" + esc(STATE[e.kind]) + " · " + (e.startedBefore ? "mais de " : "") + esc(C.formatDuration(e.duration)) + (e.peakMs !== null ? " · pico " + esc(ms(e.peakMs)) : "") + (e.peakLoss ? " · perda até " + esc(fmt(e.peakLoss, 0, " %")) : "") + "</small></span></div>").join("") + "</div>"
        : '<p class="muted">' + (route ? "Nenhum episódio anormal neste período." : "Sem histórico deste destino no período (o item não devolveu amostras).") + "</p>") +
      '<h4>Tempo de resposta</h4><div class="chart-box"><div id="drawerIcmpChart" class="chart"></div><p id="drawerIcmpChartEmpty" class="empty" hidden></p></div><p class="note">Linha tracejada: ping normal deste destino; pontilhada: a partir daqui é ping alto. Faixas coloridas: períodos anormais.</p>' +
      (same.length ? "<h4>Mesmo destino nos outros links</h4><div class=\"list\">" + same.map(e => k.rowButton("icmp", e.id, V.opLabel(e.linkId, e.linkLabel), STATE[view(e)] + (e.ms !== null ? " · " + ms(e.ms) : ""), k.cnt("•", COLOR[view(e)]))).join("") + "</div>" : "");
    return { title: entry.name + " · " + V.opLabel(entry.linkId, entry.linkLabel), html, always: true, after: () => drawRoute(linkId, raw) };
  }
  V.drawerViews.icmp = icmpView;

  function drawRoute(linkId, raw) {
    const kit0 = V.chartKit, chart = kit0.ensure("drawerIcmpChart");
    if (!chart) return;
    const analysis = V.icmpAnalysis(), a = analysis && analysis.links.find(l => l.id === linkId), route = a && a.routes.find(r => r.raw === raw);
    const empty = document.getElementById("drawerIcmpChartEmpty");
    if (!route || !route.cls.t.length) { chart.clear(); if (empty) { empty.textContent = "Sem amostras neste período."; empty.hidden = false; } return; }
    if (empty) empty.hidden = true;
    const p = kit0.palette(), color = V.opColor(linkId);
    chart.setOption({
      backgroundColor: "transparent", animation: false, grid: { top: 18, left: 8, right: 14, bottom: 28, containLabel: true },
      tooltip: { trigger: "axis", confine: true, backgroundColor: "rgba(3,4,6,.96)", textStyle: { color: "#f4f7fb", fontSize: 12 }, formatter: params => params[0] && Array.isArray(params[0].value) ? esc(kit0.hourMin(params[0].value[0])) + "<br><b>" + (params[0].value[1] === null ? "sem resposta" : fmt(params[0].value[1], 1, " ms")) + "</b>" : "" },
      xAxis: { type: "time", boundaryGap: false, axisLabel: { color: p.text, fontSize: 11, hideOverlap: true }, axisLine: { lineStyle: { color: p.border } }, splitLine: { show: false } },
      yAxis: { type: "value", min: 0, position: "right", axisLabel: { color: p.text, fontSize: 11, formatter: v => v + " ms" }, splitLine: { lineStyle: { color: p.border, opacity: .5 } } },
      dataZoom: [{ type: "inside", filterMode: "none" }],
      series: [Object.assign({ type: "line", showSymbol: false, connectNulls: false, sampling: "lttb",
        data: route.cls.t.map((t, i) => [t * 1000, route.cls.ms[i]]),
        markArea: { silent: true, itemStyle: { color: "rgba(243,72,91,.16)" }, data: route.episodes.map(e => [{ xAxis: e.from * 1000 }, { xAxis: (e.to || analysis.to) * 1000 }]) },
        markLine: route.base === null ? undefined : { silent: true, symbol: "none", label: { color: p.text, formatter: "{b}" }, lineStyle: { color: p.text, opacity: .7 },
          data: [{ name: "normal", yAxis: route.base, lineStyle: { type: "dashed" } }, { name: "alto", yAxis: Math.max(route.base * 1.5, route.base + 20), lineStyle: { type: "dotted" } }] } }, kit0.lineLook(color, 1))]
    }, true);
  }
})();
