/* desenho das secoes (strings HTML). Eventos ficam em app.js por delegacao (data-act). */
(function () {
  "use strict";
  const V = window.NOC, C = V.C, esc = V.esc, fmt = V.fmt;

  /* Atribuir innerHTML so troca o DOM quando o HTML mudou e devolve o foco ao mesmo controle: a tela atualiza a cada 30 s
     sem fechar um <select> aberto nem tirar o teclado de cima da linha em que o operador esta. */
  const signatures = new WeakMap();
  const focusKey = n => n.tagName + "|" + ["act", "kind", "id", "key", "name", "sev", "by", "h", "metric", "tab", "group", "host", "go", "i"].map(k => n.dataset[k] || "").join("|");
  V.put = function (el, html) {
    if (signatures.get(el) === html) return false;
    const active = document.activeElement, key = active && el !== active && el.contains(active) ? focusKey(active) : null;
    el.innerHTML = html;
    signatures.set(el, html);
    if (key) {
      const next = [...el.querySelectorAll("[data-act]")].find(n => focusKey(n) === key);
      if (next) next.focus({ preventScroll: true });
    }
    return true;
  };
  const $ = id => new Proxy(document.getElementById(id), {
    set(target, prop, value) { if (prop === "innerHTML") V.put(target, value); else target[prop] = value; return true; },
    get(target, prop) { const v = target[prop]; return typeof v === "function" ? v.bind(target) : v; }
  });
  V.filters = () => (V.ui.tv ? C.DEFAULT_FILTERS : V.ui.filters);

  const sevPill = level => { const s = C.severityInfo(level); return '<span class="sev" style="--c:' + s.color + '">' + esc(s.label) + "</span>"; };
  const dot = color => '<i class="dot" style="--c:' + color + '"></i>';
  const actAttrs = (kind, id) => ' data-act="drawer" data-kind="' + esc(kind) + '" data-id="' + esc(id) + '" tabindex="0" role="button"';
  V.sevPill = sevPill;

  function groupLabel(group, d) {
    const link = d.groupMap[group];
    return link ? V.opLabel(link.id, link.label) : group;
  }
  V.groupLabel = groupLabel;

  /* ---------------------------------------------------------------- topo e filtros */
  /** 07:06, ou 25/12 22:10 quando a leitura nao e de hoje. */
  function horaDaLeitura(at) {
    const partes = { timeZone: V.FUSO, day: "2-digit", month: "2-digit" }, hora = { timeZone: V.FUSO, hour: "2-digit", minute: "2-digit" };
    const dia = new Date(at).toLocaleDateString("pt-BR", partes);
    return (dia === new Date().toLocaleDateString("pt-BR", partes) ? "" : dia + " ") + new Date(at).toLocaleTimeString("pt-BR", hora);
  }

  /** Pagina recem-aberta: nem alertas nem links responderam (nem falharam). Ainda nao ha o que afirmar sobre a rede. */
  const esperando = d => !d.known.overview && !d.known.links && !V.store.overview.error && !V.store.links.error;

  V.renderTop = function (d) {
    const h = d.healthSummary;
    $("configAviso").hidden = !d.checks.some(c => c.id === "config");
    const pill = $("healthPill");
    pill.dataset.level = h.level;
    pill.querySelector("span").textContent = h.total ? "Sistema " + (h.total - h.warn - h.error - h.unknown) + "/" + h.total : "Sistema";
    pill.title = h.total ? h.warn + " aviso(s), " + h.error + " falha(s), " + h.unknown + " sem confirmação" : "Sem dados do monitoramento";
    const live = $("livePill");
    const stale = d.stale.length;
    const antiga = V.leituraGuardada ? V.leituraGuardada() : null, espera = esperando(d);
    document.body.classList.toggle("leitura-guardada", Boolean(antiga && antiga.apagar));
    live.dataset.level = antiga || espera ? "stale" : V.paused ? "paused" : stale ? "stale" : "live";
    const next = Math.max(0, Math.round((Math.min(...Object.values(V.store).map(s => s.next).filter(Boolean)) - Date.now()) / 1000));
    $("liveText").textContent = antiga ? "Leitura de " + horaDaLeitura(antiga.at) : espera ? "Conectando" : V.paused ? "Pausado" : stale ? "Parcial" : "Ao vivo";
    $("liveCount").textContent = antiga || espera ? "" : V.paused ? "▶" : (Number.isFinite(next) ? next + " s" : "");
    live.title = antiga ? "Mostrando a última leitura guardada neste navegador enquanto a atual não chega" : stale ? "Fontes com atraso ou erro: " + d.stale.join(", ") : "Atualização automática";
    const total = d.model.problems.length;
    document.title = (total ? "(" + total + ") " : "") + (V.CFG.nome || "NOC");
  };

  V.renderFilters = function (d) {
    const f = V.filters(), base = C.filterProblems(d.model.problems, Object.assign({}, f, { sev: [] }));
    const counts = C.severityCounts(base);
    const chips = [5, 4, 3, 2, 1].map(level => {
      const s = C.severityInfo(level), on = f.sev.includes(level);
      return '<button type="button" class="chip" style="--c:' + s.color + '" data-act="sev" data-sev="' + level + '" aria-pressed="' + on + '">' + esc(s.label) + " <b>" + (counts[level] || 0) + "</b></button>";
    }).join("");
    const groups = {};
    d.model.problems.forEach(p => p.groups.forEach(g => { groups[g] = (groups[g] || 0) + 1; }));
    const groupOptions = Object.entries(groups).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1))
      .map(([g, n]) => '<option value="' + esc(g) + '"' + (f.group === g ? " selected" : "") + ">" + esc(groupLabel(g, d)) + " (" + n + ")</option>").join("");
    const proxies = {};
    d.model.problems.forEach(p => p.proxyIds.forEach(id => { proxies[id] = (proxies[id] || 0) + 1; }));
    const proxyOptions = Object.entries(proxies).map(([id, n]) => {
      const proxy = d.model.proxies.find(x => x.id === id);
      return '<option value="' + esc(id) + '"' + (f.proxy === id ? " selected" : "") + ">" + esc(proxy ? proxy.name : id === "0" ? "Direto do servidor" : "Ponto de coleta " + id) + " (" + n + ")</option>";
    }).join("");
    const filtered = C.filterProblems(d.model.problems, f);
    const n = C.activeFilterCount(f);
    $("filterbar").innerHTML =
      '<div class="chips" role="group" aria-label="Severidade">' + chips + "</div>" +
      '<label class="check"><input type="checkbox" data-act="unack"' + (f.unack ? " checked" : "") + "> Sem ciente</label>" +
      '<label class="check"><input type="checkbox" data-act="hide-suppressed"' + (f.hideSuppressed ? " checked" : "") + "> Ocultar suprimidos</label>" +
      '<select data-act="group" aria-label="Grupo do equipamento"><option value="">Todos os grupos</option>' + groupOptions + "</select>" +
      (proxyOptions ? '<select data-act="proxy" aria-label="Ponto de coleta"><option value="">Todos os pontos de coleta</option>' + proxyOptions + "</select>" : "") +
      '<select data-act="maint" aria-label="Manutenção"><option value="">Manutenção: todos</option><option value="only"' + (f.maint === "only" ? " selected" : "") + '>Só em manutenção</option><option value="hide"' + (f.maint === "hide" ? " selected" : "") + ">Ocultar manutenção</option></select>" +
      '<span class="result-count" id="resultCount">' + filtered.length + " de " + d.model.problems.length + " alertas</span>" +
      (n ? '<button type="button" class="chip clear" data-act="clear">Limpar filtros (' + n + ")</button>" : "");
    $("filterbar").hidden = !V.listOpen();
  };

  /* ---------------------------------------------------------------- resumo */
  const plural = (n, one, many) => n + " " + (n === 1 ? one : many);

  /** Ponto de atencao do ping: o problema que mais pesa entre os que duram 10 min ou mais, com a comparacao entre os links. Sem leitura do ping, diz isso e nao "tudo normal". */
  function attentionBlock(d) {
    const head = '<small class="attn-head">PONTO DE ATENÇÃO NO PING</small>';
    if (!V.store.icmp.data) return '<div class="attn none">' + head + "<p>Sem dados do ping agora.</p></div>";
    const points = C.attentionPoints(d.icmp);
    if (!points.length) return '<div class="attn none">' + head + "<p>Nenhum problema de ping durando 10 min ou mais.</p></div>";
    const p = points[0], t = C.attentionText(p, V.opLabel);
    const open = p.kind === "link" ? ' data-act="drawer" data-kind="link" data-id="' + esc(p.linkId) + '"' : ' data-act="drawer" data-kind="icmp" data-id="' + esc(p.id) + '"';
    const more = points.length > 1 ? '<button type="button" class="attn-more" data-act="go" data-go="icmp">' + (points.length === 2 ? "mais 1 ponto" : "mais " + (points.length - 1) + " pontos") + " na seção Ping</button>" : "";
    return '<div class="attn ' + (p.state === "down" ? "bad" : "warn") + '">' + head + '<button type="button" class="attn-main"' + open + ' title="Abrir o detalhe">' +
      "<strong>" + esc(t.title) + "</strong><span>" + esc(t.detail) + "</span></button>" + more + "</div>";
  }
  V.attentionBlock = attentionBlock;

  V.renderHero = function (d) {
    const m = d.model, s = m.summary;
    const hostsDown = V.num(s.hosts_unavailable, 0);
    const espera = esperando(d);
    const st = espera ? { level: "", title: "Carregando…", reasons: [] } : C.overallState({ counts: d.counts, links: d.linkSummary, proxies: d.proxySummary, health: d.healthSummary, hostsUnavailable: hostsDown, stale: d.stale.join(", ") });
    V.state = st;
    const totalProblems = m.problems.length;
    const high = (d.counts[4] || 0) + (d.counts[5] || 0);
    const unack = m.problems.filter(p => !p.acknowledged).length;
    const withProblems = d.hostsWithProblems.filter(h => h.id !== "-").length;
    const totalHosts = V.num(s.hosts, m.hosts.length);
    const inMaint = m.hosts.filter(h => h.maintenance).length;
    const bar = [5, 4, 3, 2, 1, 0].filter(l => d.counts[l]).map(l =>
      '<button type="button" class="sg" style="--c:' + C.severityInfo(l).color + ";flex:" + d.counts[l] + '" data-act="sev" data-sev="' + l + '" title="' + esc(C.severityInfo(l).label) + ": " + d.counts[l] + '" aria-label="' + esc(C.severityInfo(l).label) + ": " + d.counts[l] + '"></button>').join("");
    const avail = d.linkList.map(l => ({ l, a: C.availability(V.store.scoreboard.data, l.id, 30) })).filter(x => x.a);
    const avg = avail.length ? avail.reduce((t, x) => t + x.a.percent, 0) / avail.length : null;
    const worst = avail.length ? avail.reduce((w, x) => (x.a.percent < w.a.percent ? x : w)) : null;
    const hc = d.healthSummary;
    const dash = (known, text) => (known ? text : "—");
    const tone = (known, level) => (known ? ' data-tone="' + level + '"' : "");
    const lead = espera ? ["Buscando a leitura atual."] : C.plainSummary({ known: d.known, links: d.linkSummary, hostsTotal: totalHosts, hostsUnavailable: hostsDown, counts: d.counts });
    const reasons = st.reasons.map((r, i) => '<button type="button" class="reason ' + r.tone + '" data-act="reason" data-i="' + i + '">' + esc(r.text) + "</button>").join("");
    const attn = attentionBlock(d);
    $("hero").innerHTML =
      '<div class="hero-status ' + st.level + '"><span class="orb" aria-hidden="true"></span><div><small>COMO ESTÁ AGORA</small><h1>' + esc(st.title) + "</h1>" +
      '<p class="lead">' + lead.map(esc).join(" ") + "</p>" +
      '<p class="reasons">' + (reasons || (espera ? "" : "Nenhum ponto de atenção no momento.")) + "</p>" + attn + "</div></div>" +
      '<div class="kpis">' +
      '<article class="kpi"' + tone(d.known.overview, high ? "bad" : totalProblems ? "warn" : "ok") + '><small>Alertas ativos</small><button type="button" class="kpi-main" data-act="clear" title="Ver todos">' + dash(d.known.overview, totalProblems) + "</button>" +
      "<span>" + (d.known.overview ? plural(high, "importante", "importantes") + " · " + unack + " sem ciente" : "sem dados do Zabbix") + '</span><div class="segbar" role="group" aria-label="Alertas por gravidade">' + (bar || '<i class="empty"></i>') + "</div></article>" +
      '<article class="kpi"' + tone(d.known.overview, hostsDown ? "bad" : "ok") + '><small>Hosts</small><button type="button" class="kpi-main" data-act="go" data-go="infra">' + dash(d.known.overview, fmt(totalHosts, 0)) + "</button>" +
      "<span>" + (d.known.overview ? hostsDown + " fora do ar · " + withProblems + " com alerta · " + inMaint + " em manutenção" : "sem dados do Zabbix") + "</span></article>" +
      '<article class="kpi"' + tone(d.known.links, d.linkSummary.offline ? "bad" : d.linkSummary.degraded ? "warn" : "ok") + '><small>Links de internet</small><button type="button" class="kpi-main" data-act="go" data-go="wan">' + dash(d.known.links, d.linkSummary.online + "/" + d.linkSummary.total) + "</button>" +
      "<span>" + (d.known.links ? d.linkSummary.degraded + " abaixo do normal · " + d.linkSummary.offline + " fora do ar" : "sem dados dos links") + '</span><div class="dots">' +
      d.linkList.map(l => '<i class="lk ' + (l.status && l.status.online ? "" : "off") + '" style="--c:' + V.opColor(l.id) + '" title="' + esc(l.label) + '"></i>').join("") + "</div></article>" +
      '<article class="kpi"' + tone(d.known.overview, d.proxySummary.offline ? "bad" : "ok") + '><small>Pontos de coleta</small><button type="button" class="kpi-main" data-act="go" data-go="infra">' + dash(d.known.overview, d.proxySummary.online + "/" + d.proxySummary.total) + "</button>" +
      "<span>" + (!d.known.overview ? "sem dados do Zabbix" : d.proxySummary.oldestAge === null ? "sem contato registrado" : "contato mais antigo há " + C.formatDuration(d.proxySummary.oldestAge)) + "</span></article>" +
      '<article class="kpi"' + tone(hc.total, hc.level === "error" ? "bad" : hc.level === "ok" ? "ok" : "warn") + '><small>Saúde do monitor</small><button type="button" class="kpi-main ' + hc.level + '" data-act="drawer" data-kind="health" data-id="geral">' + (hc.total ? (hc.total - hc.warn - hc.error - hc.unknown) + "/" + hc.total : "—") + "</button>" +
      "<span>" + (hc.total ? plural(hc.warn, "aviso", "avisos") + " · " + plural(hc.error, "falha", "falhas") : "sem dados da coleta") + "</span></article>" +
      '<article class="kpi"><small>Disponibilidade em 30 dias</small><button type="button" class="kpi-main" data-act="go" data-go="wan">' + (avg === null ? "—" : V.pct(avg, 2)) + "</button>" +
      "<span>" + (worst ? (V.UM ? "do link " + esc(V.opLabel(worst.l.id, worst.l.label)) : "a mais baixa: " + esc(V.opLabel(worst.l.id, worst.l.label)) + " " + V.pct(worst.a.percent, 2)) : "placar indisponível") + "</span></article>" +
      "</div>";
  };

  V.renderTimelineHead = function () {
    const hours = V.ui.tlHours;
    $("tlRange").innerHTML = [[6, "6 h"], [24, "24 h"], [168, "7 dias"]].map(([h, t]) => '<button type="button" data-act="tl-range" data-h="' + h + '" aria-pressed="' + (hours === h) + '">' + t + "</button>").join("");
  };

  /* ---------------------------------------------------------------- alertas resolvidos nas ultimas 24 h (abaixo da linha do tempo) */
  const RESOLVED_SHOW = 8;
  V.renderResolved = function (d) {
    const box = $("resolvedBox");
    if (!box) return;
    const r = d.model.resolved, now = V.serverNow();
    const head = (count) => '<div class="rs-head"><small>RESOLVIDOS NAS ÚLTIMAS ' + esc(String(r.hours || 24)) + " H</small>" + (count ? "<b>" + esc(count) + "</b>" : "") + "</div>";
    let body;
    if (!d.known.overview) body = '<p class="empty">Sem dados do Zabbix agora.</p>';
    else if (!r.known) body = '<p class="empty">A API ainda não manda os alertas resolvidos.</p>';
    else if (!r.available) body = '<p class="empty">Não consegui buscar os alertas resolvidos no Zabbix agora.</p>';
    else {
      const rows = r.items.slice(0, RESOLVED_SHOW).map(p => {
        const sev = C.severityInfo(p.severity), host = p.hostIds.find(id => d.model.hosts.some(h => h.id === id));
        const open = host ? ' data-act="drawer" data-kind="host" data-id="' + esc(host) + '" title="Abrir o equipamento"' : ' disabled title="Equipamento fora da lista atual"';
        return '<li><button type="button" class="rs-row" style="--c:' + sev.color + '"' + open + '><i class="rs-dot" aria-hidden="true"></i>' +
          '<span class="rs-name"><strong>' + esc(C.plainName(p.name).text) + "</strong><small>" + esc(p.hostLabel) + "</small></span>" +
          '<span class="rs-when"><b>durou ' + esc(C.formatDuration(p.duration)) + "</b><small>resolvido " + esc(C.plainAge(now - p.resolvedAt)) + "</small></span></button></li>";
      }).join("");
      const notes = [];
      if (r.items.length > RESOLVED_SHOW) notes.push("Mostrando os " + RESOLVED_SHOW + " mais recentes de " + r.items.length + " que duraram 5 min ou mais.");
      if (r.short) notes.push(r.short === 1 ? "1 alerta durou menos de 5 min e ficou fora da lista." : r.short + " alertas duraram menos de 5 min e ficaram fora da lista.");
      if (r.total > r.items.length + r.short) notes.push("A lista traz só os 100 fechados mais recentes de " + r.total + ".");
      if (r.truncated) notes.push("A busca chegou ao limite de 2000 alertas: pode faltar algum.");
      if (r.stale) notes.push("O Zabbix não respondeu agora; vale a lista de antes.");
      body = (rows ? '<ul class="rs-list">' + rows + "</ul>" : '<p class="empty">' + (r.total ? "Nenhum alerta que durou 5 min ou mais fechou nesse período." : "Nenhum alerta fechou nesse período.") + "</p>") +
        (notes.length ? '<p class="note">' + esc(notes.join(" ")) + "</p>" : "");
    }
    const html = head(d.known.overview && r.known && r.available ? String(r.total) : "") + body;
    if (box.innerHTML !== html) box.innerHTML = html;
  };

  /* ---------------------------------------------------------------- painel rapido (borda direita da tela larga; em tela estreita e na TV os mesmos blocos ficam na pagina) */
  const PANEL = {
    estado: ["Como está o NOC", "A situação agora, o que pede atenção e os alertas por assunto."],
    placar: ["Placar dos links", "Quem está melhor hoje e no mês."],
    eventos: ["O que aconteceu", "Alertas, quedas de link e manutenções ao longo do tempo."]
  };
  V.PANEL_TABS = Object.keys(PANEL).filter(k => !(V.UM && k === "placar"));

  function renderScoreboard() {
    const board = V.store.scoreboard.data, month = Boolean(V.ui.scoreMonth), src = board && (month ? board.month : board.today);
    $("scoreRange").innerHTML = [[false, "Hoje"], [true, "Mês"]].map(([m, t]) => '<button type="button" data-act="score-range" data-by="' + (m ? "month" : "today") + '" aria-pressed="' + (month === m) + '">' + t + "</button>").join("");
    const rows = src && Array.isArray(src.standings) ? src.standings.filter(r => r && r.link_id).sort((a, b) => V.num(a.position, 99) - V.num(b.position, 99)) : [];
    $("scoreList").innerHTML = rows.length ? rows.map(r => {
      const main = month ? V.fmt(r.points, 0) + " pts · " + V.fmt(r.wins, 0) + " vitórias" : "índice " + V.fmt(r.index, 2) + " · " + V.fmt(r.points, 0) + " pts";
      return '<button type="button" class="score-row" style="--accent:' + V.opColor(r.link_id) + '" data-act="drawer" data-kind="link" data-id="' + esc(r.link_id) + '" title="Abrir os detalhes do link">' +
        '<b class="pos">' + esc(V.fmt(r.position, 0)) + "</b>" + V.logoChip(r.link_id) + '<span class="sc-name"><strong>' + esc(V.opLabel(r.link_id, r.label)) + "</strong><small>" + esc(main) + "</small></span>" +
        '<span class="sc-av"><b>' + V.pct(r.availability, 2) + "</b><small>disponível</small></span></button>";
    }).join("") : '<p class="empty">' + (board ? "Sem placar para este período." : "Sem dados do placar (carregando ou API indisponível).") + "</p>";
    const f = board && board.formula, w = f && f.daily_index, pts = f && f.daily_points;
    const date = src && !month && src.date ? String(src.date).split("-").reverse().join("/") : "";
    const when = !src ? "" : month ? "Mês " + String(src.month || "").split("-").reverse().join("/") + (src.provisional ? " (provisório)" : "") + (src.days_counted ? ", " + src.days_counted + " dias contados" : "") + ". "
      : "Dia " + date + (src.provisional ? " (provisório: o dia ainda não terminou)" : "") + ". ";
    const rule = w && pts ? "O índice do dia é " + w.average_online_score_weight + "% da nota média com o link no ar e " + w.availability_weight + "% da disponibilidade. Pontos por dia: " + [pts.first, pts.second, pts.third, pts.fourth].join(", ") + "." : "";
    $("scoreNote").textContent = when + rule;
  }

  /** Titulo, abas, selos e placar do painel rapido. Sem `d`, so troca a aba (usa o ultimo estado calculado). */
  V.renderPanel = function (d) {
    const tab = V.PANEL_TABS.includes(V.ui.panelTab) ? V.ui.panelTab : "estado";
    $("qpTitle").textContent = PANEL[tab][0];
    $("qpSub").textContent = PANEL[tab][1];
    document.querySelectorAll('#quick [data-act="panel-tab"]').forEach(b => b.setAttribute(b.getAttribute("role") === "tab" ? "aria-selected" : "aria-pressed", String(b.dataset.tab === tab)));
    document.querySelectorAll("#quick .qp-pane").forEach(p => { p.hidden = p.dataset.pane !== tab; });
    const model = d || V.last;
    if (model) {
      const total = model.model.problems.length, state = model.counts[5] || model.counts[4] ? "bad" : total ? "warn" : "ok";
      document.querySelectorAll('#quick [data-badge="estado"]').forEach(b => { b.textContent = model.known.overview ? String(total) : "—"; b.className = "qp-badge " + (model.known.overview ? state : "warn"); });
    }
    if (d) renderScoreboard();
  };

  /* ---------------------------------------------------------------- links WAN */
  function strip(days, linkLabel) {
    return '<div class="strip" role="img" aria-label="Disponibilidade diária de ' + esc(linkLabel) + ' nos últimos ' + days.length + ' dias">' + days.map(c =>
      '<i class="cell lvl-' + C.availabilityLevel(c.availability) + '" title="' + esc(c.date.split("-").reverse().join("/")) + ": " + (c.availability === null ? "sem dados" : V.pct(c.availability, 2)) + (c.provisional ? " (dia em andamento)" : "") + '"></i>').join("") + "</div>";
  }

  /* Link com avaliar_velocidade: false nunca ganha cor de bom ou ruim: a barra compara com o contratado dele ou, sem contrato, com o maior contrato da rede.
     O title e o aria-label dizem isso. */
  function speedBar(label, value, contract, reference, judge) {
    const v = V.num(value), c = V.num(contract), b = C.speedBar(value, contract, reference, judge);
    const dica = b.mode === "reference" ? "Sem velocidade contratada neste link. A barra compara com o maior contrato da rede (" + fmt(reference, 0) + " Mbps) e não avalia a qualidade."
      : b.mode === "limit" ? "Contratado: " + fmt(c, 0) + " Mbps. Neste link o painel mostra o número e não avalia a qualidade." : "";
    return '<div class="sp"' + (dica ? ' title="' + esc(dica) + '"' : "") + "><span>" + label + '</span><div class="bar lvl-' + b.level + '"' + (dica ? ' role="img" aria-label="' + esc(dica) + '"' : "") + '><i style="width:' + (b.pct === null ? 0 : b.pct.toFixed(0)) + '%"></i></div><b>' + (v === null ? "—" : fmt(v, 0)) + "<small>" + (c ? " / " + fmt(c, 0) : "") + " Mbps</small></b></div>";
  }

  V.renderWan = function (d) {
    const speed = V.store.speed.data, board = V.store.scoreboard.data, hist = V.store.history.data;
    const by = (src, key) => { const o = {}; ((src && src[key]) || []).forEach(x => { o[x.id] = x; }); return o; };
    const sp = by(speed, "links"), hs = by(hist, "links");
    const regua = C.speedReference(d.linkList);
    $("wanState").textContent = d.linkSummary.total ? d.linkSummary.online + "/" + d.linkSummary.total + " no ar" : d.known.links || V.store.links.error ? "Sem dados" : "Consultando";
    $("wanState").className = "state-tag " + (!d.linkSummary.total ? "" : d.linkSummary.offline ? "bad" : d.linkSummary.degraded ? "warn" : "ok");
    if (!d.linkList.length) {
      $("wanCards").innerHTML = '<p class="empty">' + (d.known.links ? "Nenhum link retornado pela API." : V.store.links.error ? "Sem leitura dos links agora. Isto não significa que estejam fora do ar." : "Carregando os links…") + "</p>";
      return;
    }
    $("wanCards").innerHTML = d.linkList.map(l => {
      const online = l.status && l.status.online === true, semLeitura = !l.status || l.status.online === null || l.status.online === undefined, h = l.health || {};
      const s = sp[l.id] || {};
      const a7 = C.availability(board, l.id, 7), a30 = C.availability(board, l.id, 30);
      const reasons = Array.isArray(h.reasons) ? h.reasons : [];
      const series = hs[l.id] ? hs[l.id].rtt : [];
      const path = C.sparkPath(series, 140, 34, { gapSeconds: 1800, smooth: true }), area = path ? C.sparkArea(series, 140, 34, { gapSeconds: 1800, smooth: true }) : "";
      const icmp = Object.entries(d.groupMap).filter(([, link]) => link.id === l.id).map(([grp]) => ({ grp, n: d.model.problems.filter(p => p.groups.includes(grp)).length }));
      const contract = l.contract || {}, judge = contract.ignore_bandwidth_score !== true;
      return '<article class="wan-card ' + (online || semLeitura ? "" : "off") + '" style="--accent:' + V.opColor(l.id) + '"' + actAttrs("link", l.id) + ' aria-label="Abrir detalhes de ' + esc(l.label) + '">' +
        '<header><div class="wan-name">' + (V.logoChip(l.id) || dot(V.opColor(l.id))) + "<strong>" + esc(l.label) + "</strong></div>" +
        '<span class="wan-flags">' + '<span class="badge ' + (online ? "ok" : semLeitura ? "" : "bad") + '">' + (online ? "No ar" : semLeitura ? "Sem leitura" : "Fora do ar") + "</span></span></header>" +
        '<div class="wan-score"><div class="ring lvl-' + esc(h.level || "none") + '" style="--p:' + V.num(h.score, 0) + '"><b>' + (h.score === undefined || h.score === null ? "—" : h.score) + '</b></div><div><strong class="health-' + esc(h.level || "none") + '">' + esc(h.label || "Sem avaliação") + "</strong><p>" +
        esc(reasons[0] || "—") + (reasons.length > 1 ? ' <em>+' + (reasons.length - 1) + "</em>" : "") + "</p></div></div>" +
        '<div class="wan-rtt"><div class="pair"><span>Resposta</span><b>' + fmt(l.rtt, 1, " ms") + '</b></div><div class="pair"><span>Perda</span><b>' + fmt(l.loss, 1, " %") + "</b></div>" +
        (path ? '<svg class="spark" viewBox="0 0 140 34" preserveAspectRatio="none" role="img" aria-label="Tempo de resposta nas últimas 24 horas">' + (area ? '<path class="area" d="' + area + '"/>' : "") + '<path d="' + path + '"/></svg>' : '<span class="spark-none">sem histórico ainda</span>') + "</div>" +
        '<div class="wan-speed">' + speedBar("↓", s.download_mbps, contract.download_mbps, regua.download, judge) + speedBar("↑", s.upload_mbps, contract.upload_mbps, regua.upload, judge) + "</div>" +
        '<div class="wan-avail"><div><span>7 dias</span><b class="lvl-' + C.availabilityLevel(a7 && a7.percent) + '">' + (a7 ? V.pct(a7.percent) : "—") + '</b></div><div><span>30 dias</span><b class="lvl-' + C.availabilityLevel(a30 && a30.percent) + '">' + (a30 ? V.pct(a30.percent) : "—") + "</b></div>" + strip(C.dailyStrip(board, l.id, 30), l.label) + "</div>" +
        (icmp.some(x => x.n) ? "<footer>" + icmp.filter(x => x.n).map(x => '<button type="button" class="chip mini" data-act="set-group" data-group="' + esc(x.grp) + '">' + plural(x.n, "alerta", "alertas") + " neste link</button>").join("") + "</footer>" : "") +
        "</article>";
    }).join("");
  };

  V.renderChartHead = function () {
    $("wanMetric").innerHTML = [["rtt", "Resposta"], ["loss", "Perda"]].map(([k, t]) => '<button type="button" data-act="metric" data-metric="' + k + '" aria-pressed="' + (V.ui.metric === k) + '">' + t + "</button>").join("");
    $("wanRange").innerHTML = [[1, "1 h"], [6, "6 h"], [24, "24 h"], [168, "7 dias"]].map(([h, t]) => '<button type="button" data-act="range" data-h="' + h + '" aria-pressed="' + (V.ui.range === h) + '">' + t + "</button>").join("");
  };

  /* ---------------------------------------------------------------- alertas */
  function ageCell(p) { return '<time data-since="' + p.clock + '">' + (p.clock ? C.formatDuration(Math.max(0, V.serverNow() - p.clock)) : "—") + "</time>"; }
  V.ageText = ageCell;
  V.plain = name => C.plainName(name);

  function incidentRow(p, d) {
    const isNew = V.newIds && V.newIds.has(p.id);
    const plain = C.plainName(p.name);
    return '<tr class="inc sev-row" style="--c:' + C.severityInfo(p.severity).color + '"' + actAttrs("incident", p.id) + ">" +
      "<td>" + sevPill(p.severity) + (isNew ? ' <em class="new">NOVO</em>' : "") + '</td><td class="inc-name"><strong title="' + esc(plain.technical) + '">' + esc(plain.text) + "</strong>" + (p.opdata ? "<small>" + esc(p.opdata) + "</small>" : "") + "</td>" +
      '<td class="inc-host">' + esc(p.hostLabel) + '</td><td class="inc-groups">' + p.groups.slice(0, 2).map(g => '<span class="tag">' + (d.groupMap[g] ? dot(V.opColor(d.groupMap[g].id)) : "") + esc(groupLabel(g, d)) + "</span>").join("") + "</td>" +
      '<td class="num">' + esc(V.time(p.clock, true)) + '</td><td class="num">' + ageCell(p) + "</td>" +
      '<td class="inc-state">' + (p.acknowledged ? '<span class="tag ok" title="Alguém já deu ciente">✓ ciente</span>' : "") + (p.suppressed ? '<span class="tag muted">suprimido</span>' : "") + (p.inMaintenance ? '<span class="tag warn">manutenção</span>' : "") + "</td></tr>";
  }

  /* Um cartao por assunto (mesmo nome de alerta), do mais grave para o menos. Clicar filtra a lista pelo assunto. */
  function subjectCards(d, f) {
    if (!d.known.overview) return '<p class="empty">Sem dados do Zabbix agora (carregando ou API indisponível). Isto não significa que não haja alertas.</p>';
    if (!d.model.problems.length) return '<p class="empty good">Nenhum alerta ativo no Zabbix. Tudo tranquilo por aqui.</p>';
    const now = V.serverNow(), limit = V.ui.tv ? 6 : V.ui.subjects;
    const ordered = d.clusters.slice().sort((a, b) => b.maxSeverity - a.maxSeverity || b.count - a.count || (a.name < b.name ? -1 : 1));
    const cards = ordered.slice(0, limit).map(c => {
      const info = C.severityInfo(c.maxSeverity), plain = C.plainName(c.name);
      const names = [...new Set(d.model.problems.filter(p => p.name === c.name).map(p => p.hostLabel))];
      const shown = names.slice(0, 3).join(", ") + (names.length > 3 ? " e mais " + (names.length - 3) : "");
      const age = c.oldest ? (c.count > 1 ? "o mais antigo começou " : "começou ") + C.plainAge(now - c.oldest) : "";
      return '<button type="button" class="subject' + (f.name === c.name ? " on" : "") + '" style="--c:' + info.color + '" data-act="set-name" data-name="' + esc(c.name) + '" title="' + esc(plain.technical) + '">' +
        '<span class="sj-top"><b class="sj-count">' + c.count + "</b>" + sevPill(c.maxSeverity) + "</span><strong>" + esc(plain.text) + "</strong>" +
        "<small>" + plural(c.hostCount, "equipamento", "equipamentos") + (age ? " · " + esc(age) : "") + "</small>" + (shown ? '<span class="sj-hosts">' + esc(shown) + "</span>" : "") + "</button>";
    }).join("");
    const rest = ordered.length - limit;
    return cards + (rest > 0 ? '<button type="button" class="chip more-subjects" data-act="more-subjects">Mostrar mais assuntos (' + rest + ")</button>" : "");
  }

  V.renderIncidents = function (d) {
    const f = V.filters(), ui = V.ui;
    const list = C.sortProblems(C.filterProblems(d.model.problems, f), ui.sort.key, ui.sort.dir);
    const state = d.counts[5] ? "bad" : (d.counts[4] ? "bad" : (d.model.problems.length ? "warn" : "ok"));
    $("incState").textContent = d.known.overview ? plural(d.model.problems.length, "ativo", "ativos") : "Sem dados";
    $("incState").className = "state-tag " + (d.known.overview ? state : "warn");
    $("incCards").innerHTML = subjectCards(d, f);
    const open = V.listOpen(), filtered = C.activeFilterCount(f) > 0;
    $("incListWrap").hidden = !open;
    $("listToggle").textContent = open ? (filtered ? "Esconder e limpar filtros" : "Esconder lista") : "Ver lista completa (" + d.model.problems.length + ")";
    $("listToggle").setAttribute("aria-expanded", String(open));
    const head = ["severity:Gravidade", "name:Alerta", "host:Equipamento", ":Grupo", "age:Início", ":Há", ":Situação"].map(c => {
      const [key, label] = c.split(":");
      if (!key) return "<th>" + label + "</th>";
      const on = ui.sort.key === key;
      return '<th aria-sort="' + (on ? (ui.sort.dir === "asc" ? "ascending" : "descending") : "none") + '"><button type="button" data-act="sort" data-key="' + key + '">' + label + (on ? (ui.sort.dir === "asc" ? " ▲" : " ▼") : "") + "</button></th>";
    }).join("");
    let body = "";
    if (!list.length) {
      body = '<tr><td colspan="7" class="empty">' + (!d.known.overview ? "Sem dados do Zabbix agora (carregando ou API indisponível). Isto não significa que não haja alertas." : d.model.problems.length ? "Nenhum alerta com estes filtros." : "Nenhum alerta ativo no Zabbix.") + "</td></tr>";
    } else if (ui.groupBy) {
      for (const g of C.groupBy(list, ui.groupBy)) {
        const key = ui.groupBy === "name" ? g.label : g.key;
        body += '<tr class="grp"><td colspan="7"><button type="button" data-act="' + (ui.groupBy === "name" ? "set-name" : "drawer") + '" data-name="' + esc(g.label) + '" data-kind="host" data-id="' + esc(key) + '">' +
          sevPill(g.maxSeverity) + " <strong>" + esc(ui.groupBy === "name" ? C.plainName(g.label).text : g.label) + "</strong> <span>" + g.count + (g.count === 1 ? " alerta" : " alertas") + "</span></button></td></tr>";
        body += g.items.slice(0, 6).map(p => incidentRow(p, d)).join("");
        if (g.items.length > 6) body += '<tr class="more"><td colspan="7">+ ' + (g.items.length - 6) + " neste grupo</td></tr>";
      }
    } else {
      body = list.slice(0, ui.limit).map(p => incidentRow(p, d)).join("");
      if (list.length > ui.limit) body += '<tr class="more"><td colspan="7"><button type="button" data-act="more">Mostrar mais ' + Math.min(50, list.length - ui.limit) + " (restam " + (list.length - ui.limit) + ")</button></td></tr>";
    }
    $("incTable").innerHTML = "<table><thead><tr>" + head + "</tr></thead><tbody>" + body + "</tbody></table>";
    $("groupBy").innerHTML = [["", "Lista"], ["name", "Por assunto"], ["host", "Por equipamento"]].map(([k, t]) => '<button type="button" data-act="group-by" data-by="' + k + '" aria-pressed="' + (ui.groupBy === k) + '">' + t + "</button>").join("");

    $("topHosts").innerHTML = d.hostsWithProblems.filter(h => h.id !== "-").slice(0, 10).map(h =>
      '<button type="button" class="chip host-chip" style="--c:' + C.severityInfo(h.maxSeverity).color + '" data-act="drawer" data-kind="host" data-id="' + esc(h.id) + '" title="' + esc(C.severityInfo(h.maxSeverity).label + " · começou " + C.plainAge(V.serverNow() - h.oldest)) + '"><b>' + h.count + "</b> " + esc(h.name) + "</button>").join("") || '<p class="empty">' + (d.known.overview ? "Nenhum equipamento com alerta." : "Sem dados do Zabbix.") + "</p>";
  };

  /* ---------------------------------------------------------------- infraestrutura */
  V.renderInfra = function (d) {
    const m = d.model, now = V.serverNow();
    $("proxyCount").textContent = d.proxySummary.online + "/" + d.proxySummary.total;
    $("proxyCount").className = "state-tag " + (d.proxySummary.offline ? "bad" : "ok");
    $("proxies").innerHTML = m.proxies.map(p => {
      const hosts = m.hosts.filter(h => h.proxyId === p.id).length;
      const issues = m.problems.filter(x => x.proxyIds.includes(p.id)).length;
      const pctAge = p.age === null ? 100 : Math.min(100, p.age / 180 * 100);
      return '<article class="proxy ' + (p.online ? "" : "off") + '"' + actAttrs("proxy", p.id) + ">" + "<header><strong>" + esc(p.name) + '</strong><span class="badge ' + (p.online ? "ok" : "bad") + '">' + (p.online ? "No ar" : "Sem contato") + "</span></header>" +
        "<p>Último contato " + (p.age === null ? "sem registro" : "há " + C.formatDuration(p.age)) + '</p><div class="bar ' + (p.online ? "lvl-great" : "lvl-bad") + '" title="Limite de 3 min sem contato"><i style="width:' + pctAge.toFixed(0) + '%"></i></div>' +
        (hosts || issues ? "<small>" + hosts + " equipamento(s) · " + issues + " alerta(s)</small>" : "") + "</article>";
    }).join("") || '<p class="empty">Nenhum ponto de coleta retornado.</p>';

    $("maintCount").textContent = String(m.maintenances.length);
    $("maint").innerHTML = m.maintenances.map(x => {
      const total = Math.max(1, x.till - x.since), done = Math.min(100, Math.max(0, (now - x.since) / total * 100));
      return '<article class="maint"><header><strong>' + esc(x.name) + '</strong><span class="badge warn">Em andamento</span></header><p>' + esc(V.time(x.since, true)) + " → " + esc(V.time(x.till, true)) + "</p>" +
        '<div class="bar lvl-warn"><i style="width:' + done.toFixed(0) + '%"></i></div><small>' + (x.hostNames.length ? esc(x.hostNames.slice(0, 4).join(", ")) + (x.hostNames.length > 4 ? " +" + (x.hostNames.length - 4) : "") : "Sem equipamentos listados") + " · termina em " + C.formatDuration(Math.max(0, x.till - now)) + "</small></article>";
    }).join("") || '<p class="empty">Nenhuma manutenção ativa.</p>';

    const hc = d.healthSummary;
    $("healthState").textContent = hc.total ? (hc.total - hc.warn - hc.error - hc.unknown) + "/" + hc.total + " ok" : "Sem dados";
    $("healthState").className = "state-tag " + (hc.level === "error" ? "bad" : hc.level === "ok" ? "ok" : hc.total ? "warn" : "");
    $("healthGrid").innerHTML = d.checks.map(c => '<button type="button" class="hc ' + esc(c.state) + '" data-act="drawer" data-kind="health" data-id="' + esc(c.id) + '" title="' + esc(c.detail || "") + '"><i></i><span>' + esc(c.label) + "</span></button>").join("") || '<p class="empty">Aguardando a primeira coleta operacional.</p>';

  };
})();
