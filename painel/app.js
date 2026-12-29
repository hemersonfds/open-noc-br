/* aplicacao. Estado da interface, eventos (delegacao por data-act), rota por URL, busca, modo TV e laco de atualizacao. */
(function () {
  "use strict";
  const V = window.NOC, C = V.C, esc = V.esc;
  const $ = id => document.getElementById(id);
  const SCENES = [["resumo", "Visão geral"], ["wan", "Internet"], ["icmp", "Ping"], ...((window.NOC_CONFIG || {}).modulos || {}).rede ? [["rede", "Rede local"]] : [], ["incidentes", "Alertas"], ["infra", "Monitoramento"]];
  const THEMES = ["soft", "dark", "oled"];
  const THEME_LABEL = { soft: "Claro", dark: "Escuro", oled: "Noite" };
  const THEME_KEY = "noc-tema";

  const store = {
    get(key) { try { return localStorage.getItem(key); } catch (error) { return null; } },
    set(key, value) { try { localStorage.setItem(key, value); } catch (error) { /* modo privado */ }
    }
  };

  V.ui = {
    filters: Object.assign({}, C.DEFAULT_FILTERS), groupBy: "", sort: { key: "severity", dir: "desc" }, limit: 50, showList: false, subjects: 8,
    range: 24, tlHours: 24, metric: "rtt", legend: undefined,
    icmpRange: 1, icmpShow: "all", icmpLink: "", icmpMetric: "median", icmpScope: "all", icmpDest: "", icmpLimit: 20, panelTab: "estado", scoreMonth: false,
    speedMetric: "download", speedView: "time", speedRange: 168,
    drawer: null, drawerStack: [], returnFocus: null, linkTab: "resumo", linkMetric: "rtt", linkRange: 24,
    tv: null, tvPaused: false, tvElapsed: 0, scene: 0
  };

  /* A lista completa fica atras de um botao; abre sozinha quando ha filtro ou busca ativa. Na TV nunca abre. */
  V.listOpen = () => !V.ui.tv && (V.ui.showList || C.activeFilterCount(V.ui.filters) > 0);

  /* ---------------------------------------------------------------- URL */
  V.syncHash = function (push) {
    const ui = V.ui;
    const hash = C.buildHash({ filters: ui.filters, group_by: ui.groupBy, range: ui.range === 24 ? null : ui.range, drawer: ui.drawer, tv: ui.tv });
    if (hash === location.hash || (!hash && !location.hash)) return;
    const url = location.pathname + location.search + hash;
    if (push) history.pushState(null, "", url); else history.replaceState(null, "", url);
  };

  let firstLoad = true;
  function applyHash() {
    const ui = V.ui, parsed = C.parseHash(location.hash);
    ui.filters = parsed.filters; ui.groupBy = parsed.group_by;
    if (parsed.range) ui.range = parsed.range;
    $("search").value = ui.filters.q;
    /* /?mode=tv vale so na primeira leitura, para "Sair da TV" nao ser desfeito por um hashchange depois */
    const fromSearch = firstLoad && !parsed.tv ? C.tvFromSearch(location.search) : null;
    firstLoad = false;
    if (fromSearch) parsed.tv = fromSearch;
    if (parsed.tv && !ui.tv) { V.enterTv(parsed.tv, true); if (fromSearch) V.syncHash(); }
    else if (!parsed.tv && ui.tv) V.exitTv(true);
    if (parsed.drawer) { if (!ui.drawer || ui.drawer.kind !== parsed.drawer.kind || ui.drawer.id !== parsed.drawer.id) { ui.drawerStack = []; V.openDrawer(parsed.drawer.kind, parsed.drawer.id, { fromHash: true }); } }
    else if (ui.drawer) V.closeDrawer(true);
    render();
  }

  /* ---------------------------------------------------------------- render */
  let signatures = {}, scheduled = false;
  V.schedule = function () {
    if (scheduled) return;
    scheduled = true;
    requestAnimationFrame(() => { scheduled = false; render(); });
  };

  function render(forceCharts) {
    const ui = V.ui, d = V.last = V.derived();
    detectNew(d);
    V.renderTop(d); V.renderFilters(d); V.renderHero(d); V.renderPanel(d); V.renderTimelineHead(); V.renderResolved(d); V.renderChartHead();
    V.ensureIcmpRange(); V.ensureSpeed();
    V.renderWan(d); V.renderSpeed(d); V.renderWeb(d); V.renderRoutes(d); V.renderTraffic(d); V.renderLan(d); V.renderSignals(); V.renderIcmp(d); V.renderMundo(d); V.renderServices(d); V.renderIncidents(d); V.renderInfra(d); mirrorSide();
    $("incTitleCount").textContent = C.filterProblems(d.model.problems, V.filters()).length + " de " + d.model.problems.length;
    $("shortcutBar").hidden = !ui.tv;
    V.renderDrawer(false);
    const theme = document.documentElement.dataset.theme;
    const tl = [V.store.overview.at, V.store.history.at, ui.tlHours, theme, ui.tv ? ui.scene : ""].join("|");
    if (forceCharts || tl !== signatures.tl) { signatures.tl = tl; V.drawTimeline(d); }
    const wan = [ui.range === 24 ? V.store.history.at : Math.floor(Date.now() / 60000), ui.range, ui.metric, theme, ui.tv ? ui.scene : ""].join("|");
    if (forceCharts || wan !== signatures.wan) { signatures.wan = wan; V.drawWan(); }
    const hist = V.icmpHistory(ui.icmpRange);
    const icmp = [V.store.icmpHist.at, V.icmpCache[6] && V.icmpCache[6].at, hist.data ? 1 : 0, hist.loading ? 1 : 0, hist.error, ui.icmpRange, ui.icmpMetric, ui.icmpScope, V.icmpDestination(d.icmp), theme, ui.tv ? ui.scene : ""].join("|");
    if (forceCharts || icmp !== signatures.icmp) { signatures.icmp = icmp; V.drawIcmpCharts(); }
    const mundo = [V.store.icmp.at, V.store.icmpHist.at, V.icmpCache[6] && V.icmpCache[6].at, hist.data ? 1 : 0, hist.loading ? 1 : 0, V.store.routes.at, theme, ui.tv ? ui.scene : ""].join("|");
    if (forceCharts || mundo !== signatures.mundo) { signatures.mundo = mundo; V.drawWorld(); }
    const speed = [V.speedState(), theme, ui.tv ? ui.scene : ""].join("|");
    if (forceCharts || speed !== signatures.speed) { signatures.speed = speed; V.drawSpeed(); }
    $("main").setAttribute("aria-busy", "false");
  }
  V.render = render;

  /* ---------------------------------------------------------------- novos incidentes */
  let known = null;
  V.newIds = new Map();
  function detectNew(d) {
    if (!V.store.overview.at || V.store.overview.guardado) return;   /* a comparacao comeca na primeira leitura nova */
    const ids = new Set(d.model.problems.map(p => p.id));
    if (known) {
      const fresh = d.model.problems.filter(p => !known.has(p.id));
      fresh.forEach(p => V.newIds.set(p.id, Date.now()));
      const serious = fresh.filter(p => p.severity >= 4);
      if (serious.length) toast(serious.length === 1 ? "Novo alerta: " + C.plainName(serious[0].name).text : serious.length + " novos alertas importantes", serious[0].id);
    }
    for (const [id, at] of V.newIds) if (Date.now() - at > 90000 || !ids.has(id)) V.newIds.delete(id);
    known = ids;
  }

  function toast(text, incidentId) {
    const el = document.createElement("div");
    el.className = "toast";
    el.innerHTML = "<span>" + esc(text) + "</span>" + (incidentId ? '<button type="button" data-act="drawer" data-kind="incident" data-id="' + esc(incidentId) + '">Abrir</button>' : "");
    $("toasts").appendChild(el);
    setTimeout(() => el.remove(), 9000);
  }
  V.toast = toast;

  /* ---------------------------------------------------------------- navegacao entre secoes */
  function go(id) {
    const el = $(id);
    if (!el) return;
    if (V.ui.tv) { const i = SCENES.findIndex(s => s[0] === id); if (i >= 0) setScene(i); return; }
    if (el.hidden) { window.scrollTo({ top: 0, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); return; }
    el.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  }

  function showIncidents() { go(V.ui.tv ? "incidentes" : "incPanel"); }

  /* ---------------------------------------------------------------- modo TV */
  function setScene(i) {
    const ui = V.ui;
    ui.scene = (i + SCENES.length) % SCENES.length; ui.tvElapsed = 0;
    document.body.dataset.scene = SCENES[ui.scene][0];
    $("tvScene").textContent = SCENES[ui.scene][1];
    $("tvDots").innerHTML = SCENES.map((s, k) => '<button type="button" data-act="tv-go" data-i="' + k + '" aria-label="' + esc(s[1]) + '" aria-current="' + (k === ui.scene) + '"></button>').join("");
    window.scrollTo(0, 0);
    setTimeout(() => render(true), 30);
  }

  function tvScale() {
    document.documentElement.style.fontSize = !V.ui.tv ? "" : Math.max(16, Math.min(34, window.innerWidth / 1440 * 16)) + "px";
  }
  window.addEventListener("resize", () => { if (V.ui.tv) { tvScale(); render(true); } });

  V.enterTv = function (seconds, silent) {
    const ui = V.ui;
    ui.tv = seconds || 20; ui.tvPaused = false; ui.tvElapsed = 0;
    document.body.classList.add("tv");
    layoutSide();
    tvScale();
    V.closeDrawer(true);
    setScene(ui.scene || 0);
    if (!silent) { V.syncHash(); try { document.documentElement.requestFullscreen && document.documentElement.requestFullscreen().catch(() => {}); } catch (error) { /* ignorado */ } }
    $("tvButton").setAttribute("aria-pressed", "true");
  };

  V.exitTv = function (silent) {
    const ui = V.ui;
    ui.tv = null;
    tvScale();
    document.body.classList.remove("tv");
    layoutSide();
    delete document.body.dataset.scene;
    $("tvButton").setAttribute("aria-pressed", "false");
    try { if (document.fullscreenElement) document.exitFullscreen(); } catch (error) { /* ignorado */ }
    if (!silent) V.syncHash();
    setTimeout(() => render(true), 30);
  };

  function tvTick() {
    const ui = V.ui;
    if (!ui.tv) return;
    if (!ui.tvPaused) ui.tvElapsed++;
    $("tvProgress").style.width = Math.min(100, ui.tvElapsed / ui.tv * 100) + "%";
    $("tvPause").textContent = ui.tvPaused ? "▶" : "❚❚";
    if (!ui.tvPaused && ui.tvElapsed >= ui.tv) setScene(ui.scene + 1);
  }

  /* ---------------------------------------------------------------- tema */
  function themeText(theme) {
    $("themeLabel").textContent = THEME_LABEL[theme];
    $("sideThemeLabel").textContent = "Aparência: " + THEME_LABEL[theme];
  }
  function setTheme(theme) {
    document.documentElement.dataset.theme = theme;
    store.set(THEME_KEY, theme);
    themeText(theme);
    render(true);
  }

  /* ---------------------------------------------------------------- busca */
  let searchTimer = null;
  function onSearch() {
    const ui = V.ui, value = $("search").value;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      ui.filters = Object.assign({}, ui.filters, { q: value });
      ui.limit = 50;
      V.syncHash(); render();
      showSuggestions();
    }, 120);
  }

  function showSuggestions() {
    const box = $("suggest"), value = $("search").value.trim();
    const d = V.last;
    if (!value || !d) { box.hidden = true; box.innerHTML = ""; $("search").setAttribute("aria-expanded", "false"); return; }
    const found = C.suggest(value, { links: d.linkList, proxies: d.model.proxies, problems: d.model.problems, hosts: d.model.hosts }, 8);
    const total = C.filterProblems(d.model.problems, V.ui.filters).length;
    const kindLabel = { link: "Link", proxy: "Ponto de coleta", host: "Equipamento", incident: "Alerta" };
    box.innerHTML = found.map(s => '<button type="button" role="option" data-act="drawer" data-kind="' + s.kind + '" data-id="' + esc(s.id) + '" data-from-search="1"><b>' + kindLabel[s.kind] + "</b><span>" + esc(s.label) + "</span><small>" + esc(s.sub) + "</small></button>").join("") +
      '<button type="button" class="foot" data-act="go" data-go="incidentes" data-open-list="1" data-from-search="1">' + total + " alerta(s) · ver a lista</button>";
    box.hidden = false;
    $("search").setAttribute("aria-expanded", "true");
  }

  function hideSuggestions() { $("suggest").hidden = true; $("search").setAttribute("aria-expanded", "false"); }

  /* ---------------------------------------------------------------- exportar e copiar */
  function exportCsv() {
    const d = V.last;
    const list = C.sortProblems(C.filterProblems(d.model.problems, V.filters()), V.ui.sort.key, V.ui.sort.dir);
    const blob = new Blob(["﻿" + C.toCsv(list, V.serverNow())], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    const stamp = new Date().toISOString().slice(0, 16).replace(/[-:T]/g, "");
    a.href = URL.createObjectURL(blob); a.download = "noc-alertas-" + stamp + ".csv";
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    toast(list.length + " alerta(s) exportado(s)");
  }

  async function copyLink() {
    try { await navigator.clipboard.writeText(location.href); toast("Link copiado"); }
    catch (error) { toast("Não foi possível copiar; copie o endereço do navegador."); }
  }

  /* ---------------------------------------------------------------- acoes */
  function setFilter(patch, scroll) {
    const ui = V.ui;
    ui.filters = Object.assign({}, ui.filters, patch);
    ui.limit = 50;
    V.syncHash(); render();
    if (scroll) showIncidents();
  }

  /* ---------------------------------------------------------------- barras laterais */
  /* Na tela larga (fora da TV) o menu fica na borda esquerda e o painel rapido na direita; abrem ao passar o mouse, por clique ou pelo teclado.
     Os blocos do painel (estado, alertas por assunto, placar e linha do tempo) moram na pagina e so vao para o painel enquanto ele existe:
     em tela estreita e na TV voltam para o lugar de origem (um marcador de comentario guarda a posicao). */
  const wideQuery = window.matchMedia("(min-width: 1101px)");
  const MOVABLE = [["hero", "qpEstado"], ["subjectsWrap", "qpEstado"], ["scorePanel", "qpPlacar"], ["eventsPanel", "qpEventos"]];
  const homes = new Map();
  const MIRROR = ["subjectsWrap"], mirrors = new Map();
  let lastWide = null;
  function layoutSide() {
    const wide = wideQuery.matches && !V.ui.tv;
    for (const [id, pane] of MOVABLE) {
      const node = $(id);
      if (!node) continue;
      if (!homes.has(id)) { const mark = document.createComment("casa:" + id); node.before(mark); homes.set(id, mark); }
      if (wide) { if (node.parentNode !== $(pane)) $(pane).appendChild(node); }
      else if (node.previousSibling !== homes.get(id)) homes.get(id).after(node);
    }
    $("resumo").hidden = wide;
    if (wide !== lastWide) { lastWide = wide; closeDocks(); }
    mirrorSide();
  }

  /* Na tela larga os alertas por assunto moram no painel, mas a secao Alertas nao fica so com um aviso: o bloco deixa uma copia no seu lugar
     (sem ids, os mesmos botoes) e ela e refeita a cada atualizacao. Em tela estreita e na TV o proprio bloco volta para a pagina e nao ha copia. */
  function mirrorSide() {
    for (const id of MIRROR) {
      const node = $(id), mark = homes.get(id), old = mirrors.get(id);
      if (!node || !mark || !node.closest("#quick")) { if (old) { old.remove(); mirrors.delete(id); } continue; }
      const copy = node.cloneNode(true);
      copy.removeAttribute("id");
      copy.querySelectorAll("[id]").forEach(el => el.removeAttribute("id"));
      copy.dataset.espelho = id;
      if (old) old.replaceWith(copy); else mark.after(copy);
      mirrors.set(id, copy);
    }
  }
  if (wideQuery.addEventListener) wideQuery.addEventListener("change", layoutSide); else if (wideQuery.addListener) wideQuery.addListener(layoutSide);
  window.addEventListener("resize", layoutSide); /* reforco: nem todo navegador avisa a mudanca de largura pelo matchMedia na hora */

  /** So conta como barra lateral quando esta flutuando (tela larga, fora da TV); nas outras ela nem aparece. */
  const floating = dock => { const style = getComputedStyle(dock); return style.position === "fixed" && style.display !== "none"; };
  function closeDocks(except) {
    document.querySelectorAll(".sidebar").forEach(dock => {
      if (dock === except) return;
      dock.removeAttribute("data-open");
      if (dock.contains(document.activeElement)) document.activeElement.blur();
    });
  }
  /* depois de escolher algo na barra, ela se recolhe mesmo com o mouse em cima; volta quando o mouse passa pela alca de novo (icones do menu, icones do painel) */
  const DOCK_SHUT = new Set(["set-name", "set-host", "set-group", "sev", "drawer", "go", "reason", "tv"]);

  const actions = {
    drawer: t => { hideSuggestions(); V.openDrawer(t.dataset.kind, t.dataset.id, null); V.syncHash(true); },
    sev: t => { const n = Number(t.dataset.sev), cur = V.ui.filters.sev; setFilter({ sev: cur.includes(n) ? cur.filter(x => x !== n) : [...cur, n] }, !document.body.classList.contains("tv") && !t.closest("#filterbar")); },
    clear: () => { $("search").value = ""; V.ui.groupBy = ""; setFilter(Object.assign({}, C.DEFAULT_FILTERS)); },
    "set-group": t => { if (t.dataset.close) V.closeDrawer(); setFilter({ group: t.dataset.group }, true); },
    "set-name": t => { if (t.dataset.close) V.closeDrawer(); V.ui.groupBy = ""; setFilter({ name: V.ui.filters.name === t.dataset.name ? "" : t.dataset.name }, true); },
    "set-host": t => { if (t.dataset.close) V.closeDrawer(); setFilter({ host: t.dataset.host }, true); },
    reason: t => {
      const r = V.state && V.state.reasons[Number(t.dataset.i)];
      if (!r) return;
      if (r.filter) { V.ui.groupBy = ""; setFilter(Object.assign({}, C.DEFAULT_FILTERS, r.filter), true); }
      else if (r.go === "health") { V.openDrawer("health", "geral"); V.syncHash(true); }
      else if (r.go) go(r.go);
    },
    go: t => { hideSuggestions(); if (t.dataset.openList) { V.ui.showList = true; render(); } go(t.dataset.go); },
    sort: t => { const s = V.ui.sort, key = t.dataset.key; V.ui.sort = s.key === key ? { key, dir: s.dir === "desc" ? "asc" : "desc" } : { key, dir: key === "severity" || key === "age" ? "desc" : "asc" }; render(); },
    "group-by": t => { V.ui.groupBy = t.dataset.by; V.syncHash(); render(); },
    more: () => { V.ui.limit += 50; render(); },
    "more-subjects": () => { V.ui.subjects += 8; render(); },
    "toggle-list": () => {
      if (V.listOpen()) { V.ui.showList = false; $("search").value = ""; V.ui.groupBy = ""; setFilter(Object.assign({}, C.DEFAULT_FILTERS)); }
      else { V.ui.showList = true; render(); }
    },
    "tl-range": t => { V.ui.tlHours = Number(t.dataset.h); render(); },
    "tl-reset": () => V.resetTimelineZoom(),
    range: t => { V.ui.range = Number(t.dataset.h); V.syncHash(); render(); },
    metric: t => { V.ui.metric = t.dataset.metric; render(); },
    "link-tab": t => { V.ui.linkTab = t.dataset.tab; V.renderDrawer(true); },
    "link-metric": t => { V.ui.linkMetric = t.dataset.metric; V.renderDrawer(true); },
    "link-range": t => { V.ui.linkRange = Number(t.dataset.h); V.renderDrawer(true); },
    "icmp-link": t => { V.ui.icmpLink = V.ui.icmpLink === t.dataset.id ? "" : t.dataset.id; V.ui.icmpLimit = 20; render(); },
    "icmp-show": t => { V.ui.icmpShow = t.dataset.by; V.ui.icmpLimit = 20; render(); },
    "icmp-range": t => { V.ui.icmpRange = Number(t.dataset.h); V.ui.icmpLimit = 20; V.ensureIcmpRange(true); render(); },
    "idioma": () => window.NOC_IDIOMA.trocar(),
    "mundo-aba": t => V.setMundoAba(t.dataset.aba),
    "speed-metric": t => { V.ui.speedMetric = t.dataset.metric; render(); },
    "speed-range": t => { V.ui.speedRange = C.speedRange(Number(t.dataset.h), V.ui.speedView); V.ensureSpeed(true); render(); },
    "speed-view": t => { V.ui.speedView = t.dataset.by === "hour" ? "hour" : "time"; V.ui.speedRange = C.speedRange(V.ui.speedRange, V.ui.speedView); V.ensureSpeed(true); render(); },
    "icmp-metric": t => { V.ui.icmpMetric = t.dataset.metric; render(); },
    "icmp-scope": t => { V.ui.icmpScope = t.dataset.by; render(); },
    "icmp-more": () => { V.ui.icmpLimit += 20; render(); },
    "svc-pick": t => V.pickService(t.dataset.name),
    "route-link": t => { V.ui.routeLink = t.dataset.id; render(); },
    "panel-tab": t => {
      V.ui.panelTab = t.dataset.tab;
      V.renderPanel();
      const side = t.closest(".sidebar");
      if (t.closest(".qp-rail") && floating(side)) { closeDocks(side); side.removeAttribute("data-shut"); side.dataset.open = "true"; }
    },
    "side-close": t => { const side = t.closest(".sidebar"); closeDocks(); side.dataset.shut = "true"; },
    "score-range": t => { V.ui.scoreMonth = t.dataset.by === "month"; render(); },
    "diag-reload": () => V.reloadDiagnostic(),
    "close-drawer": () => V.closeDrawer(),
    "drawer-back": () => V.drawerBack(),
    theme: () => setTheme(THEMES[(THEMES.indexOf(document.documentElement.dataset.theme) + 1) % THEMES.length]),
    tv: () => (V.ui.tv ? V.exitTv() : V.enterTv(V.ui.tvSeconds || 20)),
    "tv-exit": () => V.exitTv(),
    "tv-go": t => setScene(Number(t.dataset.i)),
    "tv-prev": () => setScene(V.ui.scene - 1),
    "tv-next": () => setScene(V.ui.scene + 1),
    "tv-pause": () => { V.ui.tvPaused = !V.ui.tvPaused; tvTick(); },
    refresh: () => { V.refreshNow(); toast("Atualizando…"); },
    pause: () => { V.paused = !V.paused; render(); },
    help: () => { const dlg = $("help"); if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", ""); },
    "close-help": () => $("help").close(),
    "copy-link": () => copyLink(),
    "export-csv": () => exportCsv()
  };

  document.addEventListener("click", event => {
    const t = event.target.closest("[data-act]");
    if (!t || t.matches("select, input")) return;
    const link = event.target.closest("a[href]");
    if (link && link !== t && t.contains(link)) return; /* link de verdade dentro de um cartao clicavel: so navega */
    const fn = actions[t.dataset.act];
    if (!fn) return;
    if (t.tagName === "A") event.preventDefault();
    fn(t, event);
  });

  /* registrado depois das acoes: a gaveta guarda o foco de retorno antes de a barra se recolher */
  document.addEventListener("click", event => { event.dockHit = { dock: event.target.closest(".sidebar"), act: event.target.closest("[data-act]") }; }, true); /* antes de a acao redesenhar o alvo */
  document.addEventListener("click", event => {
    const { dock, act } = event.dockHit;
    if (!dock) { closeDocks(); return; }
    if (!floating(dock) || !act || event.detail === 0 || !DOCK_SHUT.has(act.dataset.act)) return;
    closeDocks();
    dock.dataset.shut = "true";
  });
  document.addEventListener("pointerover", event => {
    const handle = event.target.closest && event.target.closest(".si, .side-brand, .qp-rail");
    if (handle) handle.closest(".sidebar").removeAttribute("data-shut");
  });

  document.addEventListener("keydown", event => {
    const t = event.target;
    if ((event.key === "Enter" || event.key === " ") && t.matches && t.matches('[role="button"][data-act]')) { event.preventDefault(); t.click(); return; }
    const typing = t.matches && t.matches("input, textarea, select");
    if (event.key === "Escape") {
      if (!$("suggest").hidden) { hideSuggestions(); return; }
      if ($("help").open) { $("help").close(); return; }
      const dock = [...document.querySelectorAll(".sidebar")].find(el => floating(el) && (el.dataset.open === "true" || el.contains(document.activeElement)));
      if (dock) { closeDocks(); dock.dataset.shut = "true"; return; }
      if (V.ui.drawer) { V.closeDrawer(); return; }
      if (V.ui.tv) { V.exitTv(); return; }
      if (typing && t.id === "search" && t.value) { t.value = ""; onSearch(); return; }
    }
    if (event.key === "Tab" && V.ui.drawer && !$("drawer").hidden) {
      const items = [...$("drawer").querySelectorAll('button, a[href], [tabindex="0"], select, input')].filter(n => !n.hidden && n.offsetParent !== null);
      if (items.length) {
        const first = items[0], last = items[items.length - 1];
        if (event.shiftKey && (document.activeElement === first || document.activeElement === $("drawer"))) { event.preventDefault(); last.focus(); }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
      }
    }
    if (typing) {
      if (t.id === "search" && event.key === "ArrowDown" && !$("suggest").hidden) { event.preventDefault(); const b = $("suggest").querySelector("button"); if (b) b.focus(); }
      return;
    }
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (V.ui.tv && event.key === "ArrowRight") { setScene(V.ui.scene + 1); return; }
    if (V.ui.tv && event.key === "ArrowLeft") { setScene(V.ui.scene - 1); return; }
    if (V.ui.tv && event.key === " ") { event.preventDefault(); actions["tv-pause"](); return; }
    const key = event.key.toLowerCase();
    if (key === "/") { event.preventDefault(); $("search").focus(); $("search").select(); }
    else if (key === "t") actions.tv();
    else if (key === "r") actions.refresh();
    else if (key === "p") actions.pause();
    else if (key === "?") actions.help();
    else if (key === "e") exportCsv();
  });

  document.addEventListener("change", event => {
    const t = event.target;
    if (!t.dataset || !t.dataset.act) return;
    if (t.dataset.act === "unack") setFilter({ unack: t.checked });
    else if (t.dataset.act === "hide-suppressed") setFilter({ hideSuppressed: t.checked });
    else if (t.dataset.act === "group") setFilter({ group: t.value });
    else if (t.dataset.act === "proxy") setFilter({ proxy: t.value });
    else if (t.dataset.act === "maint") setFilter({ maint: t.value });
    else if (t.dataset.act === "icmp-dest") { V.ui.icmpDest = t.value; render(); }
  });

  $("search").addEventListener("input", onSearch);
  $("search").addEventListener("focus", showSuggestions);
  document.addEventListener("click", event => { if (!event.target.closest(".search")) hideSuggestions(); });
  $("suggest").addEventListener("keydown", event => {
    const items = [...$("suggest").querySelectorAll("button")], i = items.indexOf(document.activeElement);
    if (event.key === "ArrowDown") { event.preventDefault(); (items[i + 1] || items[0]).focus(); }
    else if (event.key === "ArrowUp") { event.preventDefault(); if (i <= 0) $("search").focus(); else items[i - 1].focus(); }
  });
  window.addEventListener("popstate", applyHash);
  window.addEventListener("hashchange", applyHash);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) V.tick(); });
  $("drawerBackdrop").addEventListener("click", () => V.closeDrawer());
  document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement && V.ui.tv) V.exitTv(); });
  let cursorTimer = null;
  document.addEventListener("mousemove", () => { document.body.classList.remove("idle"); clearTimeout(cursorTimer); cursorTimer = setTimeout(() => { if (V.ui.tv) document.body.classList.add("idle"); }, 5000); });

  /* ---------------------------------------------------------------- secao atual (rolagem) */
  if (window.IntersectionObserver) {
    const mark = id => document.querySelectorAll("#sectionNav [data-go], #sideNav [data-go]").forEach(b => b.setAttribute("aria-current", String(b.dataset.go === id)));
    const atTop = () => $("resumo").hidden && window.scrollY < 120;
    const spy = new IntersectionObserver(entries => {
      if (atTop()) { mark("resumo"); return; }
      entries.filter(e => e.isIntersecting).forEach(e => mark(e.target.id));
    }, { rootMargin: "-30% 0px -60% 0px" });
    SCENES.map(s => s[0]).forEach(id => { const el = $(id); if (el) spy.observe(el); });
    window.addEventListener("scroll", () => { if (atTop()) mark("resumo"); }, { passive: true });
  }

  /* ---------------------------------------------------------------- relogio e contagem */
  function everySecond() {
    $("clock").textContent = new Date().toLocaleTimeString("pt-BR", { timeZone: V.FUSO });
    const now = V.serverNow();
    document.querySelectorAll("time[data-since]").forEach(el => {
      const since = Number(el.dataset.since);
      if (since) el.textContent = C.formatDuration(now - since);
    });
    if (V.last) V.renderTop(V.last);
    V.tick();
    tvTick();
  }

  /* ---------------------------------------------------------------- partida */
  function start() {
    const saved = store.get(THEME_KEY);
    const theme = THEMES.includes(saved) ? saved : "soft";
    document.documentElement.dataset.theme = theme;
    themeText(theme);
    layoutSide();
    V.onChange(() => V.schedule());
    applyHash();
    V.lerGuardadas();
    V.tick();
    setInterval(everySecond, 1000);
    everySecond();
  }
  start();
})();
