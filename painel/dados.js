/* dados. Agendador das fontes, cache, hora do servidor e frescor. Sem DOM. */
(function () {
  "use strict";
  const V = (window.NOC = window.NOC || {});
  const C = (V.C = window.NOC_NUCLEO);

  const CFG = window.NOC_CONFIG || {};
  V.CFG = CFG;
  V.FUSO = CFG.fuso || "America/Sao_Paulo";
  V.OPS = {};
  for (const l of CFG.links || []) V.OPS[l.id] = { label: l.nome, color: l.cor };
  /** Um link so: nao ha com quem comparar. As frases trocam (data-um no HTML) e o que e so disputa some. */
  V.UM = (CFG.links || []).length === 1;
  /** Marca do link: a inicial do nome na cor dele. */
  V.logoChip = id => (V.OPS[id] ? '<span class="logo inicial" style="--c:' + V.OPS[id].color + '" aria-hidden="true">' + V.esc([...V.OPS[id].label][0].toUpperCase()) + "</span>" : "");
  V.opColor = id => (V.OPS[id] ? V.OPS[id].color : "#8c96a8");
  V.opLabel = (id, fallback) => (V.OPS[id] ? V.OPS[id].label : fallback || id);

  V.esc = value => String(value ?? "").replace(/[&<>"']/g, x => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[x]));
  V.num = (value, fallback = null) => {
    if (value === null || value === undefined || value === "" || typeof value === "boolean") return fallback;
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : fallback;
  };
  V.fmt = (value, digits = 1, unit = "") => {
    const n = V.num(value);
    return n === null ? "—" : n.toLocaleString("pt-BR", { minimumFractionDigits: 0, maximumFractionDigits: digits }) + unit;
  };
  V.pct = (value, digits = 2) => {
    const n = V.num(value);
    return n === null ? "—" : n.toLocaleString("pt-BR", { minimumFractionDigits: digits, maximumFractionDigits: digits }) + "%";
  };
  V.time = (seconds, withDate) => {
    const n = V.num(seconds);
    if (!n || n <= 0) return "—";
    return new Date(n * 1000).toLocaleString("pt-BR", Object.assign({ timeZone: V.FUSO, hour: "2-digit", minute: "2-digit", second: "2-digit" },
      withDate ? { day: "2-digit", month: "2-digit" } : {}));
  };

  /** Historico do ping no formato compacto (t = primeiro horario e diferencas, v = ms, l = perda, lt = horarios da perda quando sao outros)
      de volta ao formato que o resto da pagina le. Resposta no formato antigo passa direto. */
  V.expandirIcmp = function (data) {
    if (!data || data.formato !== "compacto-1" || !Array.isArray(data.links)) return data;
    const pontos = (tempos, valores) => {
      let clock = 0;
      return (valores || []).map((value, i) => ({ clock: (clock += tempos[i]), value }));
    };
    return Object.assign({}, data, { links: data.links.map(link => Object.assign({}, link, {
      routes: (link.routes || []).map(({ t, v, l, lt, ...rota }) => Object.assign(rota, { history: pontos(t, v), loss_history: pontos(lt || t, l) }))
    })) });
  };

  /* ---------------------------------------------------------------- fontes */
  const MIN = 60 * 1000;
  V.SOURCES = {
    overview: { url: "/api/visao", every: 30000, label: "Zabbix (alertas e equipamentos)", timeout: 25000 },
    links: { url: "/api/links", every: 30000, label: "Links" },
    health: { url: "/api/saude", every: 30000, label: "Saúde do NOC" },
    speed: { url: "/api/velocidade", every: 2 * MIN, label: "Velocidade" },
    web: { url: "/api/navegacao", every: 2 * MIN, label: "Tempo de resposta de páginas" },
    scoreboard: { url: "/api/placar", every: 5 * MIN, label: "Placar dos links", timeout: 30000 },
    icmp: { url: "/api/ping", every: MIN, label: "Ping dos destinos", timeout: 45000 },
    icmpHist: { url: "/api/ping/historico?horas=1", every: 5 * MIN, label: "Histórico do ping", timeout: 90000, abrir: V.expandirIcmp },
    history: { url: "/api/links/historico?horas=24", every: 2 * MIN, label: "Histórico dos links", timeout: 45000 },
    routes: { url: "/api/rotas", every: 10 * MIN, label: "Rotas" }
  };

  const MODULOS = CFG.modulos || {};
  if (MODULOS.trafego) V.SOURCES.traffic = { url: "/api/trafego", every: MIN, label: "Tráfego dos links", timeout: 45000 };
  if (MODULOS.rede) V.SOURCES.lan = { url: "/api/rede", every: 30000, label: "Rede local", timeout: 30000 };
  if (MODULOS.sinais || MODULOS.clima) V.SOURCES.signals = { url: "/api/sinais", every: MIN, label: "Sinal das conexões", timeout: 30000 };

  V.store = {};
  for (const key of Object.keys(V.SOURCES)) V.store[key] = { data: null, at: 0, error: "", busy: false, next: 0, failures: 0, ms: null };
  V.listeners = [];
  V.onChange = fn => V.listeners.push(fn);
  const notify = key => V.listeners.forEach(fn => { try { fn(key); } catch (error) { console.error(error); } });

  V.serverNow = () => {
    const o = V.store.overview;
    if (o.data && o.data.generated_at) return o.data.generated_at + (Date.now() - o.at) / 1000;
    return Date.now() / 1000;
  };

  async function getJSON(url, timeout) {
    const started = performance.now();
    const response = await fetch(url, { cache: "no-store", credentials: "same-origin", signal: AbortSignal.timeout(timeout || 20000) });
    if (!response.ok) throw new Error("HTTP " + response.status);
    const data = await response.json();
    /* resposta que o servidor mantem pronta diz ha quantos segundos foi lida */
    return { data, ms: Math.round(performance.now() - started), idade: Math.max(0, Number(response.headers.get("X-Idade-S")) || 0) * 1000 };
  }
  V.getJSON = async (url, timeout) => (await getJSON(url, timeout)).data;

  /* ---------------------------------------------------------------- ultima leitura guardada no navegador
     A pagina abre com o que viu por ultimo e a hora dessa leitura, e troca pelo dado novo assim que ele chega. Se o navegador
     nao deixar guardar (modo privado, sem espaco), tudo segue como antes. */
  const GUARDA_MAX = 12 * 60 * MIN, GUARDA_CADA = 5 * MIN, PRINCIPAIS = ["overview", "links"];
  const APAGA_IDADE = 5 * MIN, APAGA_ESPERA = 3000;   /* leitura guardada velha, ou a atual demorando: a tela fica apagada */
  const guardadoEm = {};
  let banco = null;
  function abrirBanco() {
    return banco || (banco = new Promise((ok, falha) => {
      const pedido = indexedDB.open(CFG.demo ? "noc-demo" : "noc", 1);
      pedido.onupgradeneeded = () => pedido.result.createObjectStore("leituras");
      pedido.onsuccess = () => ok(pedido.result);
      pedido.onerror = () => falha(pedido.error);
    }));
  }
  async function guardar(key, data, at) {
    if (guardadoEm[key] && Date.now() - guardadoEm[key] < (PRINCIPAIS.includes(key) ? MIN : GUARDA_CADA)) return;
    guardadoEm[key] = Date.now();
    try { (await abrirBanco()).transaction("leituras", "readwrite").objectStore("leituras").put({ url: V.SOURCES[key].url, at, data }, key); }
    catch (error) { /* sem guarda: a proxima abertura comeca vazia */ }
  }
  /** Preenche as fontes que ainda nao responderam. Nunca passa por cima de dado novo. */
  V.lerGuardadas = async function () {
    try {
      const loja = (await abrirBanco()).transaction("leituras").objectStore("leituras");
      await Promise.all(Object.keys(V.SOURCES).map(key => new Promise(ok => {
        const pedido = loja.get(key);
        pedido.onerror = ok;
        pedido.onsuccess = () => {
          const lido = pedido.result, slot = V.store[key], source = V.SOURCES[key], idade = lido ? Date.now() - lido.at : -1;
          if (lido && lido.url === source.url && !slot.data && idade >= 0 && idade <= GUARDA_MAX) {
            slot.data = source.abrir ? source.abrir(lido.data) : lido.data; slot.at = lido.at; slot.guardado = Date.now();
          }
          ok();
        };
      })));
      if (Object.values(V.store).some(slot => slot.guardado)) notify("guardadas");
    } catch (error) { /* sem guarda */ }
  };
  /** Hora da leitura guardada que ainda esta na tela, ou null. `apagar`: alertas ou links (o que mais pesa na tela) guardados ha mais
      de 5 min, ou esperando a leitura atual ha mais de 3 s. Num recarregar comum nada disso acontece e a tela nao pisca. */
  V.leituraGuardada = function () {
    const velhas = Object.keys(V.store).filter(key => V.store[key].guardado);
    if (!velhas.length) return null;
    return { at: Math.min(...velhas.map(key => V.store[key].at)), apagar: PRINCIPAIS.some(key => {
      const slot = V.store[key], agora = Date.now();
      return slot.guardado && (agora - slot.at > APAGA_IDADE || agora - slot.guardado > APAGA_ESPERA);
    }) };
  };

  V.load = async function (key) {
    const source = V.SOURCES[key], slot = V.store[key];
    if (slot.busy) return;
    slot.busy = true;
    try {
      const { data, ms, idade } = await getJSON(source.url, source.timeout);
      slot.data = source.abrir ? source.abrir(data) : data; slot.at = Date.now() - idade; slot.guardado = false; slot.error = ""; slot.failures = 0; slot.ms = ms;
      slot.atrasada = idade >= source.every;
      guardar(key, data, slot.at);
    } catch (error) {
      slot.error = error && error.name === "TimeoutError" ? "tempo esgotado" : String(error && error.message || error);
      slot.failures++;
    } finally {
      slot.busy = false;
      /* o servidor estava sem ninguem olhando e entregou uma leitura de antes: ele ja esta lendo de novo, volta logo */
      slot.next = Date.now() + (slot.failures ? Math.min(source.every, 10000 * slot.failures) : slot.atrasada ? 8000 : source.every);
      notify(key);
    }
  };

  V.paused = false;
  V.refreshNow = function () {
    for (const key of Object.keys(V.SOURCES)) V.store[key].next = 0;
    V.tick();
  };
  V.tick = function () {
    if (document.hidden) return;
    const now = Date.now();
    const due = Object.keys(V.SOURCES).filter(key => now >= V.store[key].next && !V.store[key].busy);
    if (V.paused && Object.keys(V.SOURCES).every(key => V.store[key].at && !V.store[key].guardado)) return;
    due.forEach(key => V.load(key));
  };

  /** Fontes que deveriam ter atualizado e nao atualizaram (3 ciclos) ou que falham. */
  V.staleSources = function () {
    const now = Date.now(), out = [];
    for (const [key, source] of Object.entries(V.SOURCES)) {
      const slot = V.store[key];
      if (!slot.error && (!slot.at || slot.guardado)) continue;   /* a leitura guardada tem o seu proprio aviso no topo */
      if (slot.error || (now - slot.at > Math.max(3 * source.every, 90000))) out.push(source.label);
    }
    return out;
  };

  /* ---------------------------------------------------------------- historico por periodo */
  V.historyCache = {};
  V.loadHistory = async function (hours) {
    const cached = V.historyCache[hours];
    if (cached && Date.now() - cached.at < 60000) return cached.data;
    if (cached && cached.pending) return cached.pending;
    const pending = V.getJSON("/api/links/historico?horas=" + hours, 45000).then(data => {
      V.historyCache[hours] = { data, at: Date.now() };
      return data;
    }).catch(error => { delete V.historyCache[hours]; throw error; });
    V.historyCache[hours] = Object.assign({ at: 0, data: cached ? cached.data : null }, { pending });
    return pending;
  };

  /* ---------------------------------------------------------------- historico do ping dos hosts (1 h vem da fonte; 6 h so quando pedido) */
  V.icmpCache = {};
  V.loadIcmpHistory = async function (hours) {
    if (hours === 1) return V.store.icmpHist.data;
    const cached = V.icmpCache[hours];
    if (cached && cached.pending) return cached.pending;
    if (cached && cached.at && Date.now() - cached.at < 10 * MIN) return cached.data;
    const pending = V.getJSON("/api/ping/historico?horas=" + hours, 120000).then(V.expandirIcmp).then(data => {
      V.icmpCache[hours] = { data, at: Date.now() };
      notify("icmpHist");
      return data;
    }).catch(error => {
      V.icmpCache[hours] = { data: cached ? cached.data : null, at: 0, error: String(error && error.message || error), failedAt: Date.now() };
      notify("icmpHist");
      throw error;
    });
    V.icmpCache[hours] = { data: cached ? cached.data : null, at: cached ? cached.at : 0, pending };
    pending.then(() => {}, () => {});
    return pending;
  };
  /** Dados de historico do periodo escolhido (1 ou 6 h). Enquanto as 6 h chegam, vale a 1 h. */
  V.icmpHistory = function (hours) {
    if (hours === 1) return { data: V.store.icmpHist.data, loading: false, error: V.store.icmpHist.error };
    const c = V.icmpCache[hours];
    if (c && c.data) return { data: c.data, loading: Boolean(c.pending), error: "" };
    return { data: null, loading: !c || Boolean(c.pending), error: c && c.error || "" };
  };

  /** Analise (estados, episodios) do periodo escolhido na secao de ping; guardada por consulta no nucleo. */
  V.icmpAnalysis = function () {
    const range = V.ui && V.ui.icmpRange === 6 ? 6 : 1;
    const data = V.icmpHistory(range).data || V.icmpHistory(1).data;
    return C.icmpAnalyze(data);
  };

  /* ---------------------------------------------------------------- derivados (calculados uma vez por mudanca) */
  V.derived = function () {
    const o = V.store.overview.data;
    const model = o ? C.normalizeOverview(o) : C.normalizeOverview(null);
    const links = V.store.links.data;
    const linkList = links && Array.isArray(links.links) ? links.links : [];
    const groupMap = C.groupLinkMap(V.store.icmp.data);
    const health = V.store.health.data;
    const checks = health && Array.isArray(health.checks) ? health.checks : [];
    const counts = C.severityCounts(model.problems);
    const sources = V.staleSources();
    return {
      model, counts, linkList, groupMap,
      known: { overview: Boolean(o), links: Boolean(links && Array.isArray(links.links)) },
      linkSummary: C.linkSummary(linkList, links && links.summary),
      proxySummary: C.proxySummary(model.proxies),
      healthSummary: C.healthSummary(checks), checks,
      hostsWithProblems: C.hostsWithProblems(model.problems, model.hosts),
      clusters: C.clusterByName(model.problems),
      perLink: C.problemsPerLink(model.problems, groupMap),
      icmp: C.icmpOverview({ icmp: V.store.icmp.data, analysis: V.icmpAnalysis(), now: V.serverNow(), problems: model.problems }),
      stale: sources
    };
  };
})();
