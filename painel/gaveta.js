/* gaveta lateral de detalhes (alerta, equipamento, link, ponto de coleta, saude do NOC). */
(function () {
  "use strict";
  const V = window.NOC, C = V.C, esc = V.esc, fmt = V.fmt;
  const $ = id => document.getElementById(id);
  const STATUS = { fresh: "Atualizado", stale: "Dados antigos", missing: "Sem coleta", disabled: "Item desativado", unsupported: "Falha na coleta", invalid: "Valor inválido", clock_error: "Conferir relógio" };
  const IFACE_TYPE = { 1: "Agente", 2: "SNMP", 3: "IPMI", 4: "JMX" };
  const IFACE_AVAIL = { 0: "Desconhecida", 1: "Disponível", 2: "Indisponível" };
  const CHECK_STATE = { ok: "NORMAL", running: "EXECUTANDO", warn: "ATENÇÃO", error: "FALHA", unknown: "SEM CONFIRMAÇÃO" };
  const KIND_LABEL = { incident: "ALERTA", host: "EQUIPAMENTO", link: "LINK DE INTERNET", proxy: "PONTO DE COLETA", health: "SAÚDE DO NOC", icmp: "PING DE UM DESTINO" };

  const fact = (label, value) => "<div><dt>" + esc(label) + "</dt><dd>" + value + "</dd></div>";
  const tag = (text, cls) => '<span class="tag ' + (cls || "") + '">' + esc(text) + "</span>";
  const rowButton = (kind, id, title, sub, lead) => '<button type="button" class="row" data-act="drawer" data-kind="' + esc(kind) + '" data-id="' + esc(id) + '">' + (lead || "") + "<span><strong>" + esc(title) + "</strong>" + (sub ? "<small>" + esc(sub) + "</small>" : "") + "</span></button>";
  const cnt = (n, color) => '<b class="cnt" style="--c:' + color + '">' + n + "</b>";

  /* ---------------------------------------------------------------- pilha e abertura */
  V.openDrawer = function (kind, id, opts) {
    const ui = V.ui, current = ui.drawer;
    if (!(opts && opts.fromHash)) {
      if (!current) ui.returnFocus = document.activeElement;
      if (current && !(current.kind === kind && current.id === String(id))) ui.drawerStack.push(current);
    }
    ui.drawer = { kind, id: String(id) };
    if (kind === "link") ui.linkTab = (opts && opts.tab) || ui.linkTab || "resumo";
    $("drawer").hidden = false;
    $("drawerBackdrop").hidden = false;
    document.body.classList.add("drawer-open");
    V.renderDrawer(true);
    V.syncHash();
    if (!(opts && opts.fromHash)) $("drawer").focus({ preventScroll: true });
  };

  V.closeDrawer = function (silent) {
    const ui = V.ui;
    if (!ui.drawer) return;
    ["drawerLinkChart", "drawerIcmpChart"].forEach(V.disposeChart);
    ui.drawer = null; ui.drawerStack = [];
    $("drawer").hidden = true; $("drawerBackdrop").hidden = true;
    document.body.classList.remove("drawer-open");
    if (!silent) V.syncHash();
    if (ui.returnFocus && ui.returnFocus.isConnected) ui.returnFocus.focus({ preventScroll: true });
    ui.returnFocus = null;
  };

  V.drawerBack = function () {
    const previous = V.ui.drawerStack.pop();
    if (!previous) return V.closeDrawer();
    V.ui.drawer = previous;
    V.renderDrawer(true);
    V.syncHash();
  };

  V.drawerRedraw = function () { if (V.ui.drawer) V.renderDrawer(true); };

  /* ---------------------------------------------------------------- render */
  V.renderDrawer = function (force) {
    const ui = V.ui, cur = ui.drawer;
    if (!cur) return;
    const d = V.last;
    if (!d) return;
    const body = $("drawerBody"), scroll = body.scrollTop;
    const builders = Object.assign({ incident: incidentView, host: hostView, link: linkView, proxy: proxyView, health: healthView }, V.drawerViews);
    const view = (builders[cur.kind] || incidentView)(d, cur.id, force);
    $("drawerKicker").textContent = KIND_LABEL[cur.kind] || "";
    $("drawerTitle").textContent = view.title;
    $("drawerBack").hidden = !ui.drawerStack.length;
    if (view.html !== undefined && (force || view.html !== body.dataset.sig)) {
      body.innerHTML = view.html;
      body.dataset.sig = view.html;
      body.scrollTop = scroll;
    }
    if (view.after && (force || view.always)) view.after();
  };

  const missing = (text) => ({ title: "Não encontrado", html: '<p class="empty">' + esc(text) + "</p>" });
  V.drawerViews = {};
  V.drawerKit = { fact, tag, rowButton, cnt, missing };

  /* ---------------------------------------------------------------- incidente */
  function incidentView(d, id) {
    const p = d.model.problems.find(x => x.id === id);
    if (!p) return missing("Este alerta não está mais na lista de ativos: foi resolvido ou saiu do limite de 100 eventos consultados.");
    const now = V.serverNow();
    const hosts = p.hostIds.map((hid, i) => d.model.hosts.find(h => h.id === hid) || { id: hid, name: p.hostNames[i] || "Equipamento", state: "unknown", groups: [], error: "" });
    const same = d.model.problems.filter(x => x.name === p.name && x.id !== p.id);
    const sameHost = d.model.problems.filter(x => x.id !== p.id && x.hostIds.some(h => p.hostIds.includes(h)));
    const links = [...new Set(p.groups.map(g => d.groupMap[g]).filter(Boolean).map(x => x.id))];
    const plain = C.plainName(p.name);
    const html = '<div class="dr-head" style="--c:' + C.severityInfo(p.severity).color + '">' + V.sevPill(p.severity) + (plain.known ? '<p class="muted tech">Nome técnico: <code>' + esc(plain.technical) + "</code></p>" : "") + "</div>" +
      "<dl class=\"facts\">" + fact("Início", esc(V.time(p.clock, true))) + fact("Aberto há", '<time data-since="' + p.clock + '">' + C.formatDuration(now - p.clock) + "</time>") +
      fact("Ciente", p.acknowledged ? tag("Já tem ciente", "ok") : tag("Sem ciente", "warn")) + fact("Supressão", p.suppressed ? tag("Suprimido", "muted") : "Não") +
      fact("Manutenção", p.inMaintenance ? tag("Host em manutenção", "warn") : "Não") + fact("Dados operacionais", p.opdata ? esc(p.opdata) : "—") +
      fact("Links relacionados", links.length ? links.map(l => tag(V.opLabel(l), "")).join(" ") : "—") + fact("ID do evento", esc(p.id)) + "</dl>" +
      "<h4>Equipamentos afetados</h4><div class=\"list\">" + (hosts.map(h => rowButton("host", h.id, h.name, (h.groups || []).slice(0, 3).map(g => V.groupLabel(g, d)).join(" · ") || "Sem grupo", dotState(h))).join("") || '<p class="empty">Sem host associado.</p>') + "</div>" +
      (same.length ? "<h4>Mesmo tipo em outros equipamentos</h4><p class=\"muted\">" + same.length + " outro(s) alerta(s) do tipo \"" + esc(plain.text) + '" ativo(s).</p><div class="actions"><button type="button" class="chip" data-act="set-name" data-name="' + esc(p.name) + '" data-close="1">Ver todos desse tipo</button></div>' : "") +
      (sameHost.length ? "<h4>Outros alertas no mesmo equipamento</h4><div class=\"list\">" + sameHost.slice(0, 6).map(x => rowButton("incident", x.id, C.plainName(x.name).text, C.severityInfo(x.severity).label + " · há " + C.formatDuration(now - x.clock), cnt("•", C.severityInfo(x.severity).color))).join("") + "</div>" : "") +
      '<div class="actions">' + (p.hostIds[0] ? '<button type="button" class="chip" data-act="set-host" data-host="' + esc(p.hostIds[0]) + '" data-close="1">Filtrar por este equipamento</button>' : "") + '<button type="button" class="chip" data-act="copy-link">Copiar link deste alerta</button></div>';
    return { title: plain.text, html };
  }

  function dotState(h) { return '<i class="dot st-' + esc(h.state) + '" title="' + esc(h.state) + '"></i>'; }

  /* ---------------------------------------------------------------- host */
  function hostView(d, id) {
    const h = d.model.hosts.find(x => x.id === id);
    const probs = d.model.problems.filter(p => p.hostIds.includes(id));
    if (!h && !probs.length) return missing("Equipamento não encontrado na lista atual.");
    const host = h || { id, name: probs[0].hostNames[probs[0].hostIds.indexOf(id)] || "Equipamento", technical: "", state: "unknown", maintenance: false, groups: [], error: "", interfaces: [], proxyId: "" };
    const proxy = host.proxyId ? d.model.proxies.find(x => x.id === host.proxyId) : null;
    const now = V.serverNow();
    const stateTag = { unavailable: tag("Fora do ar", "bad"), available: tag("No ar", "ok"), unknown: tag("Sem informação", "muted") }[host.state];
    const ifaces = host.interfaces.length ? '<table class="mini"><thead><tr><th>Tipo</th><th>Estado</th></tr></thead><tbody>' + host.interfaces.map(i =>
      "<tr><td>" + esc(IFACE_TYPE[i.type] || i.type || "—") + "</td><td>" + esc(IFACE_AVAIL[i.available] || i.available || "—") + (i.error ? "<small>" + esc(i.error) + "</small>" : "") + "</td></tr>").join("") + "</tbody></table>" +
      '<p class="muted">O endereço (IP ou nome) do equipamento não aparece neste painel.</p>' +
      (host.state === "unknown" ? '<p class="muted">"Sem informação" é normal em equipamentos monitorados só por ping: o Zabbix não marca a interface como no ar ou fora do ar. Use os alertas abaixo para saber se há problema.</p>' : "") : '<p class="empty">Sem interfaces informadas.</p>';
    const html = "<dl class=\"facts\">" + fact("Estado", stateTag) + fact("Manutenção", host.maintenance ? tag("Em manutenção", "warn") : "Não") + fact("Nome técnico", esc(host.technical || "—")) +
      fact("Grupos", host.groups.length ? host.groups.map(g => tag(V.groupLabel(g, d), "")).join(" ") : "—") + fact("Ponto de coleta", proxy ? esc(proxy.name) : host.proxyId ? "Ponto " + esc(host.proxyId) : "Não informado pela API") + fact("Erro de coleta", esc(host.error || "—")) + "</dl>" +
      "<h4>Alertas ativos (" + probs.length + ")</h4><div class=\"list\">" + (C.sortProblems(probs).map(p => rowButton("incident", p.id, C.plainName(p.name).text, C.severityInfo(p.severity).label + " · há " + C.formatDuration(now - p.clock), cnt("•", C.severityInfo(p.severity).color))).join("") || '<p class="empty">Nenhum alerta ativo neste equipamento.</p>') + "</div>" +
      "<h4>Interfaces</h4>" + ifaces + '<div class="actions"><button type="button" class="chip" data-act="set-host" data-host="' + esc(id) + '" data-close="1">Filtrar alertas por este equipamento</button></div>';
    return { title: host.name, html };
  }

  /* ---------------------------------------------------------------- proxy */
  function proxyView(d, id) {
    const p = d.model.proxies.find(x => x.id === id);
    if (!p) return missing("Ponto de coleta não encontrado.");
    const hosts = d.model.hosts.filter(h => h.proxyId === id), known = d.model.hosts.some(h => h.proxyId);
    const probs = d.model.problems.filter(x => x.proxyIds.includes(id));
    const html = "<dl class=\"facts\">" + fact("Estado", p.online ? tag("No ar", "ok") : tag("Sem contato", "bad")) + fact("Último contato", p.age === null ? "Sem registro" : esc(V.time(p.lastAccess, true)) + " (há " + C.formatDuration(p.age) + ")") +
      fact("Quando é dado como sem contato", "Depois de 3 min sem resposta") + fact("Equipamentos monitorados", known ? String(hosts.length) : "Não informado pela API") + fact("Alertas nesses equipamentos", known ? String(probs.length) : "—") + "</dl>" +
      (known ? "<h4>Alertas dos equipamentos deste ponto de coleta</h4><div class=\"list\">" + (probs.slice(0, 12).map(x => rowButton("incident", x.id, C.plainName(x.name).text, x.hostLabel, cnt("•", C.severityInfo(x.severity).color))).join("") || '<p class="empty">Nenhum alerta.</p>') + "</div>"
        : '<p class="note">A API ainda não informa qual ponto de coleta monitora cada equipamento (campo <code>proxyid</code>). Quando isso for publicado, esta gaveta mostra os equipamentos e os alertas de cada ponto, e o filtro por ponto de coleta aparece na barra.</p>');
    return { title: p.name, html };
  }

  /* ---------------------------------------------------------------- plataforma */
  function checkCard(c) {
    const state = c.state in CHECK_STATE ? c.state : "unknown";
    return '<article class="check ' + state + '" id="check-' + esc(c.id) + '"><header><h4>' + esc(c.label) + '</h4><span class="tag st-' + state + '">' + CHECK_STATE[state] + "</span></header><p>" + esc(c.detail || "") + "</p>" +
      (c.last_success_at ? "<small>Última conclusão: " + esc(V.time(c.last_success_at, true)) + "</small>" : "") + (c.published_at ? "<small>Publicação: " + esc(V.time(c.published_at, true)) + "</small>" : "") +
      (c.response_ms !== undefined ? "<small>Resposta: " + fmt(c.response_ms, 0) + " ms</small>" : "") + (c.http_status ? "<small>HTTP " + esc(c.http_status) + "</small>" : "") +
      (c.free_percent !== undefined ? "<small>Livre: " + fmt(c.free_percent, 1) + "%</small>" : "") +
      (Array.isArray(c.proxies) ? '<div class="sub">' + c.proxies.map(p => '<div><span>' + esc(p.label) + '</span><span class="tag st-' + esc(p.state) + '">' + esc(CHECK_STATE[p.state] || p.state) + "</span></div>").join("") + "</div>" : "") +
      (c.checked_at ? "<time>Verificação: " + esc(V.time(c.checked_at)) + "</time>" : "") + "</article>";
  }

  function healthView(d, id) {
    const h = V.store.health.data, checks = d.checks;
    const sum = d.healthSummary;
    const html = '<p class="note">Serviços, medições e acesso público são verificados separadamente: um processo ativo não garante funcionamento de ponta a ponta. ' +
      (h && h.snapshot_state ? "Coleta " + (h.snapshot_state === "fresh" ? "atualizada" : "SEM ATUALIZAÇÃO") + " em " + esc(V.time(h.generated_at, true)) + "." : "") + "</p>" +
      '<div class="summary-line">' + sum.ok + " normais · " + sum.warn + " aviso(s) · " + sum.error + " falha(s) · " + sum.unknown + " sem confirmação</div>" +
      '<div class="checks">' + (checks.map(checkCard).join("") || '<p class="empty">Aguardando a primeira coleta operacional.</p>') + "</div>";
    return { title: "Saúde do NOC", html, after: () => { if (id !== "geral") { const el = $("check-" + id); if (el) { el.classList.add("focus"); el.scrollIntoView({ block: "center" }); } } } };
  }

  /* ---------------------------------------------------------------- link */
  function metricCard(item) {
    if (!item) return "";
    const valid = item.state === "fresh";
    let value = valid ? item.value : null;
    if (typeof value === "boolean") value = value ? "OK" : "NÃO OK";
    const shown = value === null ? "—" : typeof value === "number" ? fmt(value, 2) : esc(value);
    return '<div class="metric"><span>' + esc(item.label) + "</span><b>" + shown + (value !== null && item.unit ? " <small>" + esc(item.unit) + "</small>" : "") + '</b><small class="' + (valid ? "" : "warn-text") + '">' + esc(STATUS[item.state] || "Sem confirmação") + (item.collected_at ? " · " + esc(V.time(item.collected_at)) : "") + "</small></div>";
  }
  const group = (title, source, metrics, note) => '<section class="dgroup"><header><h4>' + esc(title) + "</h4><span>" + esc(source) + '</span></header><div class="metrics">' + Object.entries(metrics || {}).filter(([key, m]) => m && key !== "result_url" && m.label !== "Link do resultado").map(([, m]) => metricCard(m)).join("") + "</div>" + (note ? '<p class="note">' + esc(note) + "</p>" : "") + "</section>";

  function linkSummaryHtml(d, link) {
    const board = V.store.scoreboard.data;
    const sp = ((V.store.speed.data && V.store.speed.data.links) || []).find(x => x.id === link.id) || {};
    const tt = ((V.store.web.data && V.store.web.data.links) || []).find(x => x.id === link.id) || {};
    const h = link.health || {}, c = link.contract || {};
    const a7 = C.availability(board, link.id, 7), a30 = C.availability(board, link.id, 30), a90 = C.availability(board, link.id, 90);
    const today = board && board.today && (board.today.standings || []).find(s => s.link_id === link.id);
    const month = board && board.month && (board.month.standings || []).find(s => s.link_id === link.id);
    const bd = tt.breakdown || {};
    const totalMs = V.num(bd.total_ms) || V.num(tt.ttfb_ms) || 0;
    const parts = [["dns_ms", "DNS"], ["tcp_ms", "TCP"], ["tls_ms", "TLS"], ["server_wait_ms", "Servidor"]].map(([k, l]) => ({ l, v: V.num(bd[k]) })).filter(x => x.v !== null && x.v > 0);
    const reasons = Array.isArray(h.reasons) ? h.reasons : [];
    return '<div class="dr-score"><div class="ring lvl-' + esc(h.level || "none") + '" style="--p:' + V.num(h.score, 0) + '"><b>' + (h.score === undefined || h.score === null ? "—" : h.score) + '</b></div><div><strong class="health-' + esc(h.level || "none") + '">' + esc(h.label || "Sem avaliação") + "</strong>" +
      '<ul class="reasons-list">' + (reasons.map(r => "<li>" + esc(r) + "</li>").join("") || "<li>—</li>") + "</ul></div></div>" +
      '<dl class="facts">' + fact("Estado", !link.status || link.status.online === null ? tag("Sem leitura", "") : link.status.online ? tag("No ar", "ok") : tag("Fora do ar", "bad")) + fact("Resposta agora", fmt(link.rtt, 2, " ms")) + fact("Perda agora", fmt(link.loss, 2, " %")) +
      fact("Contrato", c.download_mbps ? fmt(c.download_mbps, 0) + " ↓ / " + fmt(c.upload_mbps, 0) + " ↑ Mbps" : "—") + fact("Último teste", V.num(sp.download_mbps) !== null ? fmt(sp.download_mbps, 0) + " ↓ / " + fmt(sp.upload_mbps, 0) + " ↑ Mbps · ping " + fmt(sp.ping_ms, 0) + " ms · jitter " + fmt(sp.jitter_ms, 1) + " ms" : "—") +
      fact("Primeiro byte", V.num(tt.ttfb_ms) !== null ? fmt(tt.ttfb_ms, 0, " ms") + " · " + esc(tt.quality || "") : "—") + "</dl>" +
      (parts.length ? '<h4>De que é feito o primeiro byte</h4><div class="stack" role="img" aria-label="De que é feito o primeiro byte">' + parts.map((x, i) => '<i style="flex:' + x.v + ";--c:" + ["#22d3ee", "#a855f7", "#f5a524", "#10d99a"][i % 4] + '" title="' + esc(x.l) + ": " + fmt(x.v, 1) + ' ms"></i>').join("") + '</div><div class="legend-line">' +
        parts.map((x, i) => '<span><i style="--c:' + ["#22d3ee", "#a855f7", "#f5a524", "#10d99a"][i % 4] + '"></i>' + esc(x.l) + " " + fmt(x.v, 1) + " ms</span>").join("") + "</div>" : "") +
      "<h4>Disponibilidade</h4><div class=\"avails\">" + [[7, a7], [30, a30], [90, a90]].map(([n, a]) => '<div><span>' + n + ' dias</span><b class="lvl-' + C.availabilityLevel(a && a.percent) + '">' + (a ? V.pct(a.percent) : "—") + "</b><small>" + (a ? a.days + " dia(s) com dados" : "sem dados") + "</small></div>").join("") + "</div>" +
      '<div class="strip big" role="img" aria-label="Disponibilidade dos últimos 60 dias">' + C.dailyStrip(board, link.id, 60).map(x => '<i class="cell lvl-' + C.availabilityLevel(x.availability) + '" title="' + esc(x.date.split("-").reverse().join("/")) + ": " + (x.availability === null ? "sem dados" : V.pct(x.availability, 2)) + '"></i>').join("") + "</div>" +
      (today || month ? "<h4>Placar</h4><dl class=\"facts\">" + (today ? fact("Hoje (provisório)", "#" + today.position + " · índice " + fmt(today.index, 2) + " · " + today.points + " pts") : "") + (month ? fact("Mês", "#" + month.position + " · " + month.points + " pts · " + month.wins + " vitórias") : "") + "</dl>" : "");
  }

  function linkIncidentsHtml(d, link) {
    const groups = Object.entries(d.groupMap).filter(([, l]) => l.id === link.id).map(([g]) => g);
    const probs = C.sortProblems(d.model.problems.filter(p => p.groups.some(g => groups.includes(g))));
    return (groups.length ? '<p class="muted">Alertas do link e dos destinos testados por ele.</p>' : '<p class="note">Ainda não chegou a lista de destinos deste link.</p>') +
      '<div class="list">' + (probs.map(p => rowButton("incident", p.id, C.plainName(p.name).text, p.hostLabel + " · há " + C.formatDuration(V.serverNow() - p.clock), cnt("•", C.severityInfo(p.severity).color))).join("") || '<p class="empty">Nenhum alerta ativo neste link.</p>') + "</div>" +
      (groups.length ? '<div class="actions"><button type="button" class="chip" data-act="set-group" data-group="' + esc(groups[0]) + '" data-close="1">Filtrar a lista principal por este link</button></div>' : "");
  }

  function linkView(d, id, force) {
    const link = d.linkList.find(l => l.id === id);
    if (!link) return missing("Link não encontrado.");
    const tab = V.ui.linkTab || "resumo";
    const tabs = [["resumo", "Resumo"], ["diagnostico", "Diagnóstico"], ["historico", "Histórico"], ["incidentes", "Alertas"]];
    const nav = '<nav class="tabs" role="tablist">' + tabs.map(([k, t]) => '<button type="button" role="tab" aria-selected="' + (tab === k) + '" data-act="link-tab" data-tab="' + k + '">' + t + "</button>").join("") + "</nav>";
    let panel = "", after = null;
    if (tab === "resumo") panel = linkSummaryHtml(d, link);
    else if (tab === "incidentes") panel = linkIncidentsHtml(d, link);
    else if (tab === "diagnostico") {
      panel = '<div id="diagSlot"><p class="empty">Consultando medições existentes…</p></div><div class="actions"><button type="button" class="chip" data-act="diag-reload">Atualizar diagnóstico</button></div>';
      after = () => loadDiagnostic(id);
    } else {
      const ui = V.ui;
      panel = '<div class="chart-tools"><div class="seg">' + [["rtt", "Resposta"], ["loss", "Perda"]].map(([k, t]) => '<button type="button" data-act="link-metric" data-metric="' + k + '" aria-pressed="' + (ui.linkMetric === k) + '">' + t + "</button>").join("") + '</div><div class="seg">' +
        [[1, "1 h"], [6, "6 h"], [24, "24 h"], [168, "7 dias"]].map(([h, t]) => '<button type="button" data-act="link-range" data-h="' + h + '" aria-pressed="' + (ui.linkRange === h) + '">' + t + "</button>").join("") + '</div></div>' +
        '<div class="chart-box"><div id="drawerLinkChart" class="chart"></div><p id="drawerLinkChartEmpty" class="empty" hidden></p></div><p id="drawerLinkNote" class="note"></p><div id="outageList"></div>';
      after = () => { V.drawLinkChart("drawerLinkChart", id, ui.linkRange, ui.linkMetric, "drawerLinkNote"); fillOutages(id, ui.linkRange); };
    }
    // O corpo so e refeito quando muda a aba/link/dados; graficos e consultas rodam em 'after'
    const html = nav + '<section class="tabpanel" id="tabpanel-' + tab + '">' + panel + "</section>";
    return { title: V.opLabel(link.id, link.label), html, after, always: tab === "diagnostico" };
  }

  async function fillOutages(id, hours) {
    try {
      const data = await V.loadHistory(hours);
      const link = ((data && data.links) || []).find(l => l.id === id) || {};
      const list = C.findOutages(link).slice(-8).reverse();
      const slot = $("outageList");
      if (slot) slot.innerHTML = list.length ? "<h4>Quedas detectadas</h4><div class=\"list\">" + list.map(o => '<div class="row static"><b class="cnt" style="--c:#f3485b">' + V.fmt(o.peakLoss, 0) + "%</b><span><strong>" + esc(V.time(o.from / 1000, true)) + " → " + esc(V.time(o.to / 1000, true)) +
        "</strong><small>duração mínima " + C.formatDuration(Math.max(60, (o.to - o.from) / 1000)) + "</small></span></div>").join("") + "</div>" : '<p class="muted">Nenhuma queda detectada nesta janela (perda ≥ 50% ou RTT sem leitura).</p>';
    } catch (error) { /* o grafico ja mostra a indisponibilidade */ }
  }

  let diagToken = 0;
  async function loadDiagnostic(id) {
    const token = ++diagToken;
    const slot = $("diagSlot");
    if (!slot) return;
    try {
      const data = await V.getJSON("/api/link/" + encodeURIComponent(id), 15000);
      if (token !== diagToken || !$("diagSlot") || V.ui.drawer.id !== id) return;
      const link = data.link || {};
      const gateway = (link.gateway && link.gateway.metrics) || {};
      const stale = data.snapshot_state !== "fresh";
      $("diagSlot").innerHTML = (stale ? '<p class="note warn-text">Coleta operacional sem atualização: os valores atuais podem não refletir o estado real.</p>' : '<p class="muted">Atualizado em ' + esc(V.time(data.generated_at, true)) + ".</p>") +
        group("Conexão", "Ping", (link.gateway || {}).metrics) + group("Último teste de velocidade", V.CFG.velocidade ? V.CFG.velocidade.programa : "", (link.speedtest || {}).metrics, "Resultado pontual; não representa a disponibilidade contínua.") +
        group("Navegação", (link.http || {}).target || "Página de teste", (link.http || {}).metrics, "O primeiro byte já inclui DNS, conexão, criptografia e a espera do servidor.");
    } catch (error) {
      if (token === diagToken && $("diagSlot")) $("diagSlot").innerHTML = '<p class="empty">Medições indisponíveis nesta consulta (' + esc(error && error.message || error) + "). Tente atualizar.</p>";
    }
  }
  V.reloadDiagnostic = () => { if (V.ui.drawer && V.ui.drawer.kind === "link") loadDiagnostic(V.ui.drawer.id); };
})();
