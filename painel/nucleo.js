/* logica pura da Visao operacional (sem DOM). Links, lugares e grupos vem de config.js, gerado a partir do noc.yaml. */
(function (root, factory) {
  const api = factory(root.NOC_CONFIG || {});
  if (typeof module === "object" && module.exports) module.exports = api;
  root.NOC_NUCLEO = api;
})(typeof self !== "undefined" ? self : this, function (CFG) {
  "use strict";
  const FUSO = CFG.fuso || "America/Sao_Paulo";

  const SEVERITY = {
    5: { label: "Crítico", short: "CRI", color: "#f3485b" },
    4: { label: "Importante", short: "IMP", color: "#ff6b4a" },
    3: { label: "Moderado", short: "MOD", color: "#f5a524" },
    2: { label: "Atenção", short: "ATE", color: "#eab308" },
    1: { label: "Aviso", short: "AVI", color: "#38bdf8" },
    0: { label: "Sem classe", short: "S/C", color: "#8c96a8" }
  };

  const arr = value => (Array.isArray(value) ? value : []);
  const str = value => (value === null || value === undefined ? "" : String(value));
  const num = (value, fallback = 0) => {
    if (value === null || value === undefined || value === "" || typeof value === "boolean") return fallback;
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : fallback;
  };

  function severityInfo(value) {
    const level = Math.min(5, Math.max(0, Math.trunc(num(value))));
    return Object.assign({ level }, SEVERITY[level]);
  }

  /** Remove acentos e caixa para buscas. */
  function fold(text) {
    return str(text).normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  }

  function formatDuration(seconds) {
    const total = Math.max(0, Math.floor(num(seconds)));
    if (total < 60) return total + " s";
    const minutes = Math.floor(total / 60);
    if (minutes < 60) return minutes + " min";
    const hours = Math.floor(minutes / 60);
    if (hours < 24) return hours + " h " + String(minutes % 60).padStart(2, "0") + " min";
    const days = Math.floor(hours / 24);
    return days + " d " + (hours % 24) + " h";
  }

  /** Idade em palavras: "agora há pouco", "há 12 min", "há 5 h", "há 28 dias". */
  function plainAge(seconds) {
    const total = Math.max(0, Math.floor(num(seconds)));
    if (total < 60) return "agora há pouco";
    const minutes = Math.floor(total / 60);
    if (minutes < 60) return "há " + minutes + " min";
    const hours = Math.floor(minutes / 60);
    if (hours < 48) return "há " + hours + " h";
    return "há " + Math.floor(hours / 24) + " dias";
  }

  /* ---------------------------------------------------------------- normalizacao do /api/visao */
  function normalizeProblem(p) {
    p = p || {};
    const hosts = arr(p.hosts);
    return {
      id: str(p.eventid),
      name: str(p.name) || "Problema",
      severity: severityInfo(p.severity).level,
      clock: Math.trunc(num(p.clock)),
      acknowledged: p.acknowledged === true || str(p.acknowledged) === "1",
      suppressed: p.suppressed === true || str(p.suppressed) === "1",
      opdata: str(p.opdata),
      hostIds: hosts.map(h => str(h.hostid)),
      hostNames: hosts.map(h => str(h.name) || "Host")
    };
  }

  /* Endereço de equipamento nunca entra na tela: o servidor já não manda; se um dia mandar no texto de um erro, aqui ele some. */
  const IPV4_TEXT = /\b(?:\d{1,3}\.){3}\d{1,3}\b/g;
  function hideAddress(text, secrets) {
    let out = str(text);
    (secrets || []).map(str).filter(s => s.length >= 4).sort((a, b) => b.length - a.length).forEach(s => { out = out.split(s).join("[oculto]"); });
    return out.replace(IPV4_TEXT, "[oculto]");
  }

  function normalizeHost(h) {
    h = h || {};
    const secrets = arr(h.interfaces).flatMap(i => [i.ip, i.dns]);
    const state = ["unavailable", "available", "unknown"].includes(h.state) ? h.state : "unknown";
    return {
      id: str(h.hostid),
      name: str(h.name) || str(h.technical_name) || "Host",
      technical: str(h.technical_name),
      state,
      maintenance: h.maintenance === true,
      groups: arr(h.groups).map(g => str(g.name)).filter(Boolean),
      error: hideAddress(h.error, secrets),
      interfaces: arr(h.interfaces).map(i => ({
        type: str(i.type), available: str(i.available), error: hideAddress(i.error, secrets)
      })),
      proxyId: str(h.proxyid || h.proxy_id)
    };
  }

  function normalizeProxy(p, now) {
    p = p || {};
    const last = Math.trunc(num(p.lastaccess));
    const age = p.age !== undefined && p.age !== null ? num(p.age, null) : (last && now ? now - last : null);
    return {
      id: str(p.proxyid),
      name: str(p.name) || "Proxy",
      lastAccess: last,
      age,
      online: typeof p.online === "boolean" ? p.online : (age !== null && age <= 180)
    };
  }

  function normalizeMaintenance(m) {
    m = m || {};
    return {
      id: str(m.maintenanceid),
      name: str(m.name) || "Manutenção",
      since: Math.trunc(num(m.active_since)),
      till: Math.trunc(num(m.active_till)),
      hostNames: arr(m.hosts).map(h => str(h.name)).filter(Boolean)
    };
  }

  function normalizeOverview(raw) {
    raw = raw && typeof raw === "object" ? raw : {};
    const generatedAt = Math.trunc(num(raw.generated_at));
    const hosts = arr(raw.hosts).map(normalizeHost);
    const problems = arr(raw.problems).map(normalizeProblem);
    const byId = new Map(hosts.map(h => [h.id, h]));
    for (const problem of problems) {
      const related = problem.hostIds.map(id => byId.get(id)).filter(Boolean);
      problem.groups = [...new Set(related.flatMap(h => h.groups))];
      problem.proxyIds = [...new Set(related.map(h => h.proxyId).filter(Boolean))];
      problem.inMaintenance = related.some(h => h.maintenance);
      problem.hostLabel = problem.hostNames.length
        ? problem.hostNames[0] + (problem.hostNames.length > 1 ? " +" + (problem.hostNames.length - 1) : "")
        : "Ambiente";
    }
    return {
      generatedAt,
      problems,
      hosts,
      proxies: arr(raw.proxies).map(p => normalizeProxy(p, generatedAt)),
      maintenances: arr(raw.maintenances).map(normalizeMaintenance),
      resolved: resolvedModel(raw.resolved),
      summary: raw.summary && typeof raw.summary === "object" ? raw.summary : {},
      errors: arr(raw.errors)
    };
  }

  /* Alertas que fecharam nas ultimas 24 h (campo "resolved" de /api/visao). Os que duraram menos de 5 min (piscadas) ficam fora
     da lista e so entram na conta. Servidor antigo, sem o campo: known false (a tela diz que a API ainda nao manda, nunca "nenhum resolvido"). */
  const RESOLVED_SHORT_S = 300;
  function resolvedModel(raw) {
    if (!raw || typeof raw !== "object") return { known: false, available: false, stale: false, truncated: false, total: 0, items: [], short: 0, hours: 24 };
    const all = arr(raw.items).map(i => {
      const p = normalizeProblem(i);
      p.resolvedAt = Math.trunc(num(i && i.resolved_at));
      p.duration = Math.max(0, p.resolvedAt - p.clock);
      p.hostLabel = p.hostNames.length ? p.hostNames[0] + (p.hostNames.length > 1 ? " +" + (p.hostNames.length - 1) : "") : "Ambiente";
      return p;
    }).filter(p => p.clock > 0 && p.resolvedAt >= p.clock).sort((a, b) => b.resolvedAt - a.resolvedAt);
    const items = all.filter(p => p.duration >= RESOLVED_SHORT_S);
    return { known: true, available: raw.available !== false, stale: raw.stale === true, truncated: raw.truncated === true,
      total: Math.max(all.length, Math.trunc(num(raw.total, all.length))), items, short: all.length - items.length, hours: Math.round(num(raw.window, 86400) / 3600) || 24 };
  }

  /* ---------------------------------------------------------------- filtros */
  const DEFAULT_FILTERS = Object.freeze({ sev: [], q: "", unack: false, hideSuppressed: false, group: "", proxy: "", name: "", host: "", maint: "" });

  function haystack(problem) {
    return fold([problem.name, problem.opdata, problem.hostNames.join(" "), problem.groups.join(" ")].join(" "));
  }

  function matchProblem(problem, filters) {
    const f = Object.assign({}, DEFAULT_FILTERS, filters);
    if (f.sev.length && !f.sev.includes(problem.severity)) return false;
    if (f.unack && problem.acknowledged) return false;
    if (f.hideSuppressed && problem.suppressed) return false;
    if (f.group && !problem.groups.includes(f.group)) return false;
    if (f.proxy && !problem.proxyIds.includes(f.proxy)) return false;
    if (f.name && problem.name !== f.name) return false;
    if (f.host && !problem.hostIds.includes(f.host)) return false;
    if (f.maint === "only" && !problem.inMaintenance) return false;
    if (f.maint === "hide" && problem.inMaintenance) return false;
    const tokens = fold(f.q).split(/\s+/).filter(Boolean);
    if (tokens.length) {
      const text = haystack(problem);
      if (!tokens.every(token => text.includes(token))) return false;
    }
    return true;
  }

  function filterProblems(problems, filters) {
    return arr(problems).filter(problem => matchProblem(problem, filters));
  }

  function sortProblems(problems, key = "severity", direction = "desc") {
    const sign = direction === "asc" ? 1 : -1;
    const value = {
      severity: p => p.severity * 1e12 + p.clock,
      age: p => -p.clock,
      name: p => fold(p.name),
      host: p => fold(p.hostLabel)
    }[key] || (p => p.severity);
    return [...arr(problems)].sort((a, b) => {
      const x = value(a), y = value(b);
      if (x < y) return -sign;
      if (x > y) return sign;
      return a.id < b.id ? -1 : a.id > b.id ? 1 : 0;
    });
  }

  function activeFilterCount(filters) {
    const f = Object.assign({}, DEFAULT_FILTERS, filters);
    return (f.sev.length ? 1 : 0) + (f.q.trim() ? 1 : 0) + (f.unack ? 1 : 0) + (f.hideSuppressed ? 1 : 0)
      + (f.group ? 1 : 0) + (f.proxy ? 1 : 0) + (f.name ? 1 : 0) + (f.host ? 1 : 0) + (f.maint ? 1 : 0);
  }

  /* ---------------------------------------------------------------- agrupamentos */
  function severityCounts(problems) {
    const counts = { 0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0 };
    for (const p of arr(problems)) counts[p.severity] = (counts[p.severity] || 0) + 1;
    return counts;
  }

  /** Padroes: mesmo nome de incidente em varios hosts (ex.: varias vezes "Unavailable by ICMP ping"). */
  function clusterByName(problems) {
    const map = new Map();
    for (const p of arr(problems)) {
      let c = map.get(p.name);
      if (!c) map.set(p.name, c = { name: p.name, count: 0, maxSeverity: 0, hostIds: new Set(), oldest: Infinity, groups: {} });
      c.count++;
      c.maxSeverity = Math.max(c.maxSeverity, p.severity);
      p.hostIds.forEach(id => c.hostIds.add(id));
      if (p.clock) c.oldest = Math.min(c.oldest, p.clock);
      for (const g of p.groups) c.groups[g] = (c.groups[g] || 0) + 1;
    }
    return [...map.values()]
      .map(c => ({ name: c.name, count: c.count, maxSeverity: c.maxSeverity, hostCount: c.hostIds.size, oldest: c.oldest === Infinity ? 0 : c.oldest, groups: c.groups }))
      .sort((a, b) => b.count - a.count || b.maxSeverity - a.maxSeverity || (a.name < b.name ? -1 : 1));
  }

  /** Hosts com incidente, do pior para o menos grave. */
  function hostsWithProblems(problems, hosts) {
    const byId = new Map(arr(hosts).map(h => [h.id, h]));
    const map = new Map();
    for (const p of arr(problems)) {
      const ids = p.hostIds.length ? p.hostIds : ["-"];
      ids.forEach((id, index) => {
        let h = map.get(id);
        if (!h) {
          const known = byId.get(id);
          map.set(id, h = {
            id, name: known ? known.name : (p.hostNames[index] || "Ambiente"), host: known || null,
            count: 0, maxSeverity: 0, oldest: Infinity, problems: []
          });
        }
        h.count++;
        h.maxSeverity = Math.max(h.maxSeverity, p.severity);
        if (p.clock) h.oldest = Math.min(h.oldest, p.clock);
        h.problems.push(p);
      });
    }
    return [...map.values()]
      .map(h => Object.assign(h, { oldest: h.oldest === Infinity ? 0 : h.oldest }))
      .sort((a, b) => b.maxSeverity - a.maxSeverity || b.count - a.count || (fold(a.name) < fold(b.name) ? -1 : 1));
  }

  function groupBy(problems, mode) {
    if (mode === "name") return clusterByName(problems).map(c => ({ key: c.name, label: c.name, count: c.count, maxSeverity: c.maxSeverity, items: filterProblems(problems, { name: c.name }) }));
    if (mode === "host") return hostsWithProblems(problems, []).map(h => ({ key: h.id, label: h.name, count: h.count, maxSeverity: h.maxSeverity, items: h.problems }));
    return [];
  }

  /** grupo do Zabbix -> link (a partir de /api/ping: links[].group). */
  function groupLinkMap(icmp) {
    const map = {};
    for (const link of arr(icmp && icmp.links)) {
      if (str(link.group)) map[link.group] = { id: str(link.id), label: str(link.label) };
    }
    return map;
  }

  /** Quantos incidentes de um conjunto caem em cada link (via grupo do host). */
  function problemsPerLink(problems, groupMap) {
    const out = {};
    for (const p of arr(problems)) {
      for (const g of p.groups) {
        const link = groupMap[g];
        if (link) out[link.id] = (out[link.id] || 0) + 1;
      }
    }
    return out;
  }

  /* ---------------------------------------------------------------- saude */
  function healthSummary(checks) {
    const out = { ok: 0, warn: 0, error: 0, unknown: 0, running: 0, total: 0, level: "unknown" };
    for (const c of arr(checks)) {
      out.total++;
      const state = ["ok", "warn", "error", "running"].includes(c.state) ? c.state : "unknown";
      out[state]++;
    }
    if (!out.total) return out;
    out.level = out.error ? "error" : out.warn ? "warn" : out.unknown ? "unknown" : "ok";
    return out;
  }

  function proxySummary(proxies) {
    const list = arr(proxies);
    const offline = list.filter(p => !p.online);
    const ages = list.map(p => p.age).filter(a => a !== null && a !== undefined);
    return { total: list.length, online: list.length - offline.length, offline: offline.length, oldestAge: ages.length ? Math.max(...ages) : null };
  }

  /** `summary` e o bloco summary de /api/links; quando traz degraded_links ele manda (e a regra de saude do servidor). */
  function linkSummary(links, summary) {
    const list = arr(links);
    const online = list.filter(l => l.status && l.status.online === true).length;
    const computed = list.filter(l => l.status && l.status.online === true && l.health && ["degraded", "warning", "poor", "critical"].includes(str(l.health.level))).length;
    const given = summary && summary.degraded_links !== undefined && summary.degraded_links !== null ? num(summary.degraded_links, null) : null;
    const semLeitura = list.filter(l => !l.status || l.status.online === null || l.status.online === undefined).length;
    return { total: list.length, online, unknown: semLeitura, offline: list.length - online - semLeitura, degraded: given !== null ? given : computed };
  }

  /* ---------------------------------------------------------------- estado geral */
  function overallState(input) {
    const counts = input.counts || { 0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0 };
    const total = Object.values(counts).reduce((a, b) => a + b, 0);
    const high = (counts[4] || 0) + (counts[5] || 0);
    const links = input.links || { total: 0, offline: 0, degraded: 0 };
    const proxies = input.proxies || { offline: 0 };
    const health = input.health || { level: "unknown", warn: 0, error: 0 };
    const reasons = [];
    let level = "ok";
    const raise = (to, reason) => {
      reasons.push(Object.assign({ tone: to }, reason));
      level = to === "bad" || level === "bad" ? "bad" : (to === "warn" || level === "warn" ? "warn" : level);
    };
    if (counts[5]) raise("bad", { text: counts[5] + (counts[5] === 1 ? " alerta crítico" : " alertas críticos"), filter: { sev: [5] } });
    if (links.offline) raise("bad", { text: links.offline + (links.offline === 1 ? " link de internet fora do ar" : " links de internet fora do ar"), go: "wan" });
    if (proxies.offline) raise("bad", { text: proxies.offline + (proxies.offline === 1 ? " ponto de coleta sem contato" : " pontos de coleta sem contato"), go: "infra" });
    if (counts[4]) raise("bad", { text: counts[4] + (counts[4] === 1 ? " alerta importante" : " alertas importantes"), filter: { sev: [4] } });
    if (input.hostsUnavailable) raise("bad", { text: input.hostsUnavailable + (input.hostsUnavailable === 1 ? " equipamento fora do ar" : " equipamentos fora do ar"), go: "infra" });
    if (links.unknown) raise("warn", { text: links.unknown + (links.unknown === 1 ? " link sem leitura" : " links sem leitura"), go: "wan" });
    if (links.degraded) raise("warn", { text: links.degraded + (links.degraded === 1 ? " link com desempenho abaixo do normal" : " links com desempenho abaixo do normal"), go: "wan" });
    const lower = total - high;
    if (lower > 0) raise("warn", { text: lower + (lower === 1 ? " alerta menor" : " alertas menores"), filter: { sev: [3, 2, 1, 0] } });
    if (health.error) raise("bad", { text: health.error + (health.error === 1 ? " falha no monitoramento do NOC" : " falhas no monitoramento do NOC"), go: "health" });
    else if (health.warn || health.level === "unknown") raise("warn", { text: health.warn ? health.warn + (health.warn === 1 ? " aviso no monitoramento do NOC" : " avisos no monitoramento do NOC") : "monitoramento do NOC sem confirmação", go: "health" });
    if (input.stale) raise("warn", { text: "alguns dados estão desatualizados: " + input.stale, go: "" });
    const title = { ok: "Tudo em ordem", warn: "Alguns pontos pedem atenção", bad: "Há itens que pedem atenção agora" }[level];
    const text = reasons.length ? reasons.slice(0, 3).map(r => r.text).join(" · ") : "Nenhum ponto de atenção no momento.";
    return { level, title, text, reasons };
  }

  /** Frases curtas do topo. So afirma o que os dados mostram: sem dados da fonte, nao diz que esta tudo bem. */
  function plainSummary(input) {
    const known = input.known || {}, links = input.links || { total: 0, offline: 0, degraded: 0 }, counts = input.counts || {};
    const plural = (n, one, many) => n + " " + (n === 1 ? one : many);
    const out = [];
    if (known.links && links.total) {
      if (links.offline && links.total === 1) out.push("O link de internet está fora do ar.");
      else if (links.offline) out.push(links.offline + " dos " + links.total + (links.offline === 1 ? " links de internet está fora do ar." : " links de internet estão fora do ar."));
      else if (links.unknown) out.push(links.total === 1 ? "Ainda sem leitura do link." : links.unknown === links.total ? "Ainda sem leitura dos links." : links.unknown + " de " + links.total + " links sem leitura.");
      else out.push(links.total === 1 ? "O link de internet está no ar." : "Os " + links.total + " links de internet estão no ar.");
      if (links.degraded) out.push(links.total === 1 ? "O desempenho dele está abaixo do normal." : plural(links.degraded, "link está", "links estão") + " com desempenho abaixo do normal.");
    }
    if (known.overview) {
      const hosts = num(input.hostsTotal), down = num(input.hostsUnavailable);
      if (down) out.push(down + " de " + hosts + (down === 1 ? " hosts monitorados está sem resposta." : " hosts monitorados estão sem resposta."));
      else if (hosts) out.push("Todos os " + hosts + " hosts monitorados respondem.");
      const total = Object.values(counts).reduce((a, b) => a + num(b), 0), high = num(counts[4]) + num(counts[5]);
      out.push(total ? plural(total, "alerta ativo", "alertas ativos") + (high ? ", " + high + (high === 1 ? " importante." : " importantes.") : ".") : "Nenhum alerta ativo.");
    } else out.push("Sem dados do Zabbix agora.");
    return out;
  }

  /** Nome de incidente em linguagem simples. Nome que nao conhecemos volta como veio (nunca inventa). `technical` e o original. */
  function plainName(name) {
    const raw = str(name).trim();
    const rules = [
      [/^Unavailable by ICMP ping$/i, () => "Sem resposta ao ping"],
      [/^High ICMP ping response time$/i, () => "Ping alto"],
      [/^High ICMP ping loss$/i, () => "Perda de pacotes no ping"],
      [/^Zabbix agent is not available(?: \(for [^)]+\))?$/i, () => "Equipamento sem contato com o monitor"],
      [/^Service (.+?) is not running$/i, m => "Serviço parado: " + m[1]],
      [/^Packages Update Available on (.+)$/i, m => "Atualizações disponíveis em " + m[1]]
    ];
    for (const [re, make] of rules) {
      const m = raw.match(re);
      if (m) return { text: make(m), technical: raw, known: true };
    }
    return { text: raw, technical: raw, known: false };
  }

  /* ---------------------------------------------------------------- disponibilidade (placar) */
  function dailyEntries(scoreboard, linkId) {
    const rows = [];
    for (const day of arr(scoreboard && scoreboard.daily_history)) {
      const standing = arr(day.standings).find(s => s.link_id === linkId);
      if (standing) rows.push({ date: str(day.date), standing, provisional: day.provisional === true });
    }
    return rows.sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
  }

  /** Disponibilidade ponderada pelas amostras nos ultimos `days` dias que existem no placar. */
  function availability(scoreboard, linkId, days) {
    const rows = dailyEntries(scoreboard, linkId).slice(-Math.max(1, days));
    let samples = 0, online = 0;
    for (const r of rows) {
      samples += num(r.standing.samples);
      online += num(r.standing.online_samples);
    }
    if (!samples) return null;
    return { percent: Math.round(online / samples * 10000) / 100, samples, days: rows.length };
  }

  function addDays(date, delta) {
    const [y, m, d] = date.split("-").map(Number);
    const t = new Date(Date.UTC(y, m - 1, d + delta));
    return t.getUTCFullYear() + "-" + String(t.getUTCMonth() + 1).padStart(2, "0") + "-" + String(t.getUTCDate()).padStart(2, "0");
  }

  /** Uma celula por dia, do mais antigo ao mais novo, terminando no dia atual do placar (null = sem dado). */
  function dailyStrip(scoreboard, linkId, days) {
    const last = str(scoreboard && scoreboard.today && scoreboard.today.date) || (dailyEntries(scoreboard, linkId).slice(-1)[0] || {}).date;
    if (!last) return [];
    const byDate = new Map(dailyEntries(scoreboard, linkId).map(r => [r.date, r]));
    const out = [];
    for (let i = days - 1; i >= 0; i--) {
      const date = addDays(last, -i);
      const row = byDate.get(date);
      out.push({
        date,
        availability: row ? num(row.standing.availability, null) : null,
        index: row ? num(row.standing.index, null) : null,
        provisional: row ? row.provisional : false
      });
    }
    return out;
  }

  function availabilityLevel(percent) {
    if (percent === null || percent === undefined) return "none";
    if (percent >= 99.9) return "great";
    if (percent >= 99) return "good";
    if (percent >= 95) return "warn";
    return "bad";
  }

  /** Maior velocidade contratada da rede em cada sentido (so quem tem contrato). Serve de regua para o link sem contrato. */
  function speedReference(links) {
    const maior = key => arr(links).reduce((m, l) => {
      const c = num(l && l.contract && l.contract[key], null);
      return c && c > 0 && (m === null || c > m) ? c : m;
    }, null);
    return { download: maior("download_mbps"), upload: maior("upload_mbps") };
  }

  /**
   * Barra de velocidade de um link, num sentido.
   * Com contrato: percentual do contrato e cor por faixa (modo "contract").
   * Com limite mas sem avaliar (judge === false, avaliar_velocidade: false no noc.yaml): percentual do limite e nivel "ref", sem juizo de qualidade (modo "limit").
   * Sem contrato: percentual contra a regua da rede e nivel "ref", sem juizo de qualidade (modo "reference").
   * Sem leitura ou sem regua nenhuma: barra vazia (modo "none").
   */
  function speedBar(value, contract, reference, judge) {
    const v = num(value, null), c = num(contract, null), r = num(reference, null);
    if (v === null || v < 0) return { pct: null, level: "none", mode: "none" };
    if (c && c > 0) {
      const pct = Math.min(100, v / c * 100);
      if (judge === false) return { pct, level: "ref", mode: "limit" };
      return { pct, level: pct >= 80 ? "great" : pct >= 50 ? "warn" : "bad", mode: "contract" };
    }
    if (r && r > 0) return { pct: Math.min(100, v / r * 100), level: "ref", mode: "reference" };
    return { pct: null, level: "none", mode: "none" };
  }

  /* ---------------------------------------------------------------- historico dos links */
  /** Serie em faixas de `passo` segundos: a mediana, o menor e o maior de cada uma. Faixa com metade ou mais das leituras sem valor fica vazia. */
  function resumirSerie(pontos, passo) {
    const por = new Map();
    for (const p of arr(pontos)) {
      const k = Math.floor(num(p.clock) / passo), v = p.value === null || p.value === undefined ? null : num(p.value, null);
      if (!por.has(k)) por.set(k, { bons: [], todos: 0 });
      const f = por.get(k);
      f.todos++;
      if (v !== null) f.bons.push(v);
    }
    const saida = [];
    let antes = null;
    for (const k of [...por.keys()].sort((a, b) => a - b)) {
      if (antes !== null && k > antes + 1) saida.push({ clock: (antes + 1.5) * passo, mediana: null, menor: null, maior: null });   /* buraco: a linha quebra */
      const f = por.get(k), ok = f.bons.length * 2 > f.todos;
      saida.push({ clock: (k + .5) * passo, mediana: ok ? median(f.bons) : null, menor: ok ? Math.min(...f.bons) : null, maior: ok ? Math.max(...f.bons) : null });
      antes = k;
    }
    return saida;
  }

  /** Intervalos com perda alta ou sem leitura de RTT. Pontos proximos (<= gapMs) viram um intervalo so. */
  function findOutages(link, opts) {
    const options = Object.assign({ lossThreshold: 50, gapMs: 6 * 60 * 1000 }, opts);
    const flagged = [];
    for (const p of arr(link && link.loss)) {
      if (p && p.value !== null && p.value !== undefined && num(p.value) >= options.lossThreshold) flagged.push({ t: num(p.clock) * 1000, loss: num(p.value) });
    }
    for (const p of arr(link && link.rtt)) {
      if (p && (p.value === null || p.value === undefined)) flagged.push({ t: num(p.clock) * 1000, loss: null });
    }
    flagged.sort((a, b) => a.t - b.t);
    const out = [];
    for (const f of flagged) {
      const last = out[out.length - 1];
      if (last && f.t - last.to <= options.gapMs) {
        last.to = Math.max(last.to, f.t);
        if (f.loss !== null) last.peakLoss = Math.max(last.peakLoss, f.loss);
      } else {
        out.push({ from: f.t, to: f.t, peakLoss: f.loss === null ? 0 : f.loss });
      }
    }
    return out;
  }

  function seriesStats(points) {
    const values = arr(points).map(p => (p && p.value !== null && p.value !== undefined ? num(p.value, null) : null)).filter(v => v !== null);
    if (!values.length) return null;
    const sorted = [...values].sort((a, b) => a - b);
    const pick = q => sorted[Math.min(sorted.length - 1, Math.floor((sorted.length - 1) * q))];
    return { min: sorted[0], max: sorted[sorted.length - 1], avg: values.reduce((a, b) => a + b, 0) / values.length, p95: pick(0.95), last: values[values.length - 1], count: values.length };
  }

  /** Trechos continuos de uma serie em coordenadas do SVG (um trecho novo onde ha null ou lacuna de tempo). */
  function sparkSegments(points, width, height, opts) {
    const options = Object.assign({ pad: 2 }, opts);
    const valid = arr(points).filter(p => p && p.value !== null && p.value !== undefined && Number.isFinite(num(p.value, NaN)));
    if (valid.length < 2) return [];
    const t0 = num(valid[0].clock), t1 = num(valid[valid.length - 1].clock);
    const values = valid.map(p => num(p.value));
    const min = options.min !== undefined ? options.min : Math.min(...values);
    const max = options.max !== undefined ? options.max : Math.max(...values);
    const span = max - min || 1;
    const spanT = t1 - t0 || 1;
    const segments = [];
    let previous = null, current = null;
    const gap = options.gapSeconds || Infinity;
    for (const p of arr(points)) {
      if (!p || p.value === null || p.value === undefined) { previous = null; continue; }
      const x = options.pad + (num(p.clock) - t0) / spanT * (width - 2 * options.pad);
      const y = height - options.pad - (num(p.value) - min) / span * (height - 2 * options.pad);
      if (previous === null || num(p.clock) - previous > gap) { current = []; segments.push(current); }
      current.push([x, y]);
      previous = num(p.clock);
    }
    return segments;
  }

  /** Um trecho como caminho SVG: retas (padrao) ou curva suave que passa por todos os pontos sem passar do maior nem do menor valor (spline monotona, Fritsch-Carlson). */
  function sparkTrace(seg, smooth) {
    const f = v => v.toFixed(1), n = seg.length;
    if (!smooth || n < 3) return seg.map(([x, y], i) => (i ? "L" : "M") + f(x) + " " + f(y)).join("");
    const dx = [], d = [], m = new Array(n);
    for (let i = 0; i < n - 1; i++) { dx[i] = seg[i + 1][0] - seg[i][0]; d[i] = dx[i] ? (seg[i + 1][1] - seg[i][1]) / dx[i] : 0; }
    m[0] = d[0]; m[n - 1] = d[n - 2];
    for (let i = 1; i < n - 1; i++) m[i] = d[i - 1] * d[i] > 0 ? (d[i - 1] + d[i]) / 2 : 0;
    for (let i = 0; i < n - 1; i++) {
      if (d[i] === 0) continue; /* trecho plano: as duas inclinacoes ja sao 0 (ver acima); so evita a divisao 0/0 */
      const a = m[i] / d[i], b = m[i + 1] / d[i], s = a * a + b * b;
      if (s > 9) { const t = 3 / Math.sqrt(s); m[i] = t * a * d[i]; m[i + 1] = t * b * d[i]; }
    }
    let out = "M" + f(seg[0][0]) + " " + f(seg[0][1]);
    for (let i = 0; i < n - 1; i++) {
      const h = dx[i] / 3;
      out += "C" + f(seg[i][0] + h) + " " + f(seg[i][1] + m[i] * h) + " " + f(seg[i + 1][0] - h) + " " + f(seg[i + 1][1] - m[i + 1] * h) + " " + f(seg[i + 1][0]) + " " + f(seg[i + 1][1]);
    }
    return out;
  }

  /** Caminho SVG de uma serie (quebra a linha onde ha lacuna de dados). Com opts.smooth a linha e curva. */
  function sparkPath(points, width, height, opts) {
    return sparkSegments(points, width, height, opts).map(seg => sparkTrace(seg, opts && opts.smooth)).join("");
  }

  /** Fundo da serie: cada trecho (com 2 pontos ou mais) fechado ate a borda de baixo, para pintar com a cor da linha em transparencia. */
  function sparkArea(points, width, height, opts) {
    const f = v => v.toFixed(1);
    return sparkSegments(points, width, height, opts).filter(seg => seg.length > 1)
      .map(seg => sparkTrace(seg, opts && opts.smooth) + "L" + f(seg[seg.length - 1][0]) + " " + f(height) + "L" + f(seg[0][0]) + " " + f(height) + "Z").join("");
  }

  /* ---------------------------------------------------------------- linha do tempo */
  function timelineEvents(input) {
    const to = input.now * 1000;
    const from = to - input.hours * 3600 * 1000;
    const incidents = [];
    let before = 0;
    for (const p of arr(input.problems)) {
      if (!p.clock) continue;
      if (p.clock * 1000 < from) { before++; continue; }
      incidents.push({ id: p.id, t: p.clock * 1000, severity: p.severity, name: p.name, host: p.hostLabel });
    }
    incidents.sort((a, b) => a.t - b.t);
    const outages = {};
    for (const link of arr(input.history)) {
      const list = findOutages(link).filter(o => o.to >= from);
      if (list.length) outages[link.id] = list;
    }
    const maintenances = arr(input.maintenances)
      .filter(m => m.till * 1000 >= from && m.since * 1000 <= to)
      .map(m => ({ id: m.id, name: m.name, from: Math.max(m.since * 1000, from), to: Math.min(m.till * 1000, to), hosts: m.hostNames.length }));
    return { from, to, incidents, before, outages, maintenances };
  }

  /* ---------------------------------------------------------------- ping dos hosts (ICMP) */
  /* ping alto = acima de 1,5 vez o ping normal do proprio destino (mediana da janela) e pelo menos 20 ms acima dele; sem numero fixo */
  const ICMP_SLOW_FACTOR = 1.5, ICMP_SLOW_MIN_DELTA_MS = 20, ICMP_BASE_MIN_SAMPLES = 20, ICMP_LOSS_PCT = 20;
  const ICMP_RANK = { ok: 0, loss: 1, slow: 2, down: 3 };
  /* destino sem ping em nenhum link ha mais de 5 dias sai da contagem, do mapa, da tabela e da grade ate voltar a responder */
  const ICMP_DISCARD_DAYS = 5, ICMP_DISCARD_S = ICMP_DISCARD_DAYS * 86400;
  /** Desde quando um ping esta sem resposta: a hora do alerta no Zabbix. null = nao ha como saber. */
  function icmpDeadSince(z, r) {
    const all = [z && z.down ? num(z.down.clock, 0) : 0, num(r && r.sem_resposta_desde, 0)].filter(t => t > 0);
    return all.length ? Math.min(...all) : null;
  }
  const median = values => {
    if (!values.length) return null;
    const sorted = [...values].sort((a, b) => a - b), mid = sorted.length >> 1;
    return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  };

  /** Destino sem o sufixo do link ("GitHub - Fibra" -> "GitHub"): a mesma chave em todos os links. */
  const SUFIXOS = arr(CFG.links).map(l => " - " + str(l.nome));
  function icmpDestination(name) {
    const raw = str(name), fim = SUFIXOS.find(s => raw.endsWith(s));
    return (fim ? raw.slice(0, -fim.length) : raw).trim();
  }

  /** Ping normal de um destino, em ms: a mediana das leituras com resposta da janela (a mediana nao e puxada pelos picos que queremos achar). Menos de 20 leituras = sem referencia (null). */
  function icmpBaseline(values) {
    const good = arr(values).filter(v => v !== null && v !== undefined && Number.isFinite(num(v, NaN))).map(v => num(v));
    return good.length >= ICMP_BASE_MIN_SAMPLES ? median(good) : null;
  }

  /** Ping alto: acima de 1,5x o normal do proprio destino e 20 ms ou mais acima dele. Sem referencia (base null) nunca e "alto": nao ha media para comparar. */
  function icmpIsSlow(ms, base) {
    return ms !== null && ms !== undefined && base !== null && base !== undefined && ms > base * ICMP_SLOW_FACTOR && ms - base >= ICMP_SLOW_MIN_DELTA_MS;
  }

  /** Estado de uma leitura de /api/ping: down (sem ping), loss (perda), slow (ping alto frente ao normal do destino), ok ou unknown (sem leitura). Leitura isolada, sem janela.
      "Sem ping" exige perda de 100%: destino marcado como indisponivel mas sem perda registrada e sem tempo de resposta e um item parado, nao uma queda confirmada. */
  function icmpInstant(route, base) {
    if (!route) return "unknown";
    const loss = route.loss === null || route.loss === undefined ? null : num(route.loss, null);
    const ms = route.latency_ms === null || route.latency_ms === undefined ? null : num(route.latency_ms, null);
    if (route.available === false) return loss !== null && loss >= 100 ? "down" : "unknown";
    if (loss !== null && loss >= 100) return "down";
    if (ms === null && loss === null) return "unknown";
    if (loss !== null && loss > ICMP_LOSS_PCT) return "loss";
    if (icmpIsSlow(ms, base)) return "slow";
    return "ok";
  }

  /** Estado de agora. A leitura atual manda no "sem ping" (e e a mais nova); perda e ping alto so contam se o historico confirma na janela de 5 min. Sem historico, vale a leitura isolada (e sem historico nao ha normal para comparar, entao nao existe "ping alto"). */
  function icmpNow(route, base, sustained) {
    const instant = icmpInstant(route, base);
    if (instant === "down" || instant === "unknown") return instant;
    if (sustained && sustained !== "down") return sustained;
    return instant;
  }

  /** Estado de cada amostra de uma rota: sem ping = 3 leituras seguidas sem resposta; perda = minimo acima de 20% (e abaixo de 100) em 5 min; ping alto = ping tipico de 5 min (mediana das leituras, que um pico isolado nao move) acima de 1,5x o normal do destino (mediana da janela). */
  function icmpClassify(route, opts) {
    const o = Object.assign({ windowS: 300, downSamples: 3, lossPct: ICMP_LOSS_PCT }, opts);
    const lat = arr(route && route.history).filter(p => p && Number.isFinite(num(p.clock, NaN))).sort((a, b) => num(a.clock) - num(b.clock));
    const lossAt = new Map();
    for (const p of arr(route && route.loss_history)) if (p && p.value !== null && p.value !== undefined) lossAt.set(num(p.clock), num(p.value));
    const n = lat.length;
    const t = new Array(n), s = new Array(n), ms = new Array(n), loss = new Array(n);
    for (let i = 0; i < n; i++) {
      const clock = num(lat[i].clock);
      const l = lossAt.has(clock) ? lossAt.get(clock) : null;
      t[i] = clock; ms[i] = lat[i].value === null || lat[i].value === undefined ? null : num(lat[i].value, null); loss[i] = l;
    }
    const base = icmpBaseline(ms);
    let start = 0, dead = 0;
    for (let i = 0; i < n; i++) {
      dead = ms[i] === null || (loss[i] !== null && loss[i] >= 100) ? dead + 1 : 0;
      while (t[start] < t[i] - o.windowS) start++;
      const seen = [];
      let minLoss = Infinity;
      for (let k = start; k <= i; k++) {
        if (ms[k] !== null) seen.push(ms[k]);
        if (loss[k] !== null && loss[k] < minLoss) minLoss = loss[k];
      }
      s[i] = dead >= o.downSamples ? "down" : seen.length && icmpIsSlow(median(seen), base) ? "slow" : minLoss > o.lossPct && minLoss < 100 ? "loss" : "ok";
    }
    return { t, s, ms, loss, base };
  }

  /** Episodios de anormalidade de uma rota classificada. `to` e a primeira amostra normal depois da ultima ruim (o momento da normalizacao); sem ela o episodio segue em andamento. Lacunas de ate 5 min viram um episodio so. */
  function icmpEpisodes(cls, opts) {
    const o = Object.assign({ mergeGapS: 300 }, opts);
    const out = [];
    let cur = null;
    for (let i = 0; i < cls.t.length; i++) {
      const state = cls.s[i];
      if (state === "ok") continue;
      if (cur && cls.t[i] - cur.lastBad <= o.mergeGapS) { cur.lastBad = cls.t[i]; cur.lastIdx = i; }
      else { cur = { from: cls.t[i], lastBad: cls.t[i], firstIdx: i, lastIdx: i, kind: state, peakMs: null, peakLoss: null }; out.push(cur); }
      if (ICMP_RANK[state] > ICMP_RANK[cur.kind]) cur.kind = state;
      if (cls.ms[i] !== null && (cur.peakMs === null || cls.ms[i] > cur.peakMs)) cur.peakMs = cls.ms[i];
      if (cls.loss[i] !== null && (cur.peakLoss === null || cls.loss[i] > cur.peakLoss)) cur.peakLoss = cls.loss[i];
    }
    const lastT = cls.t.length ? cls.t[cls.t.length - 1] : 0;
    return out.map(e => {
      const next = e.lastIdx + 1;
      const ongoing = next >= cls.t.length;
      const to = ongoing ? null : (cls.s[next] === "ok" ? cls.t[next] : e.lastBad);
      return { from: e.from, to, ongoing, kind: e.kind, peakMs: e.peakMs, peakLoss: e.peakLoss, duration: Math.max(0, (to === null ? lastT : to) - e.from), startedBefore: e.firstIdx <= 2 };
    });
  }

  /** Classifica e extrai os episodios de todas as rotas de /api/ping/historico. O resultado fica guardado por objeto de historico (uma conta so por consulta). */
  const analysisCache = new WeakMap();
  function icmpAnalyze(history) {
    if (!history || typeof history !== "object" || !Array.isArray(history.links)) return null;
    const cached = analysisCache.get(history);
    if (cached) return cached;
    let from = Infinity, to = 0;
    const links = history.links.map(link => ({
      id: str(link.id), label: str(link.label), group: str(link.group),
      routes: arr(link.routes).map(r => {
        const raw = str(r.raw_name || r.name), cls = icmpClassify(r);
        if (cls.t.length) { from = Math.min(from, cls.t[0]); to = Math.max(to, cls.t[cls.t.length - 1]); }
        return { name: icmpDestination(r.name || raw), raw, scope: str(r.scope), base: cls.base, cls, episodes: icmpEpisodes(cls) };
      })
    }));
    const result = { hours: num(history.hours), from: Number.isFinite(from) ? from : null, to: to || null, links };
    analysisCache.set(history, result);
    return result;
  }

  /** Alertas do Zabbix de ping, por nome de host: { nome: { down: problema, slow: problema, loss: problema } }. So os tres tipos de ICMP. */
  function icmpProblemIndex(problems) {
    const kinds = [[/^(Sem resposta ao ping|Unavailable by ICMP ping)$/i, "down"], [/^(Ping alto|High ICMP ping response time)$/i, "slow"], [/^(Perda de pacotes no ping|High ICMP ping loss)$/i, "loss"]];
    const out = {};
    for (const p of arr(problems)) {
      const hit = kinds.find(([re]) => re.test(str(p.name).trim()));
      if (!hit) continue;
      for (const host of arr(p.hostNames)) {
        const slot = out[host] || (out[host] = {});
        if (!slot[hit[1]] || num(p.clock) < num(slot[hit[1]].clock)) slot[hit[1]] = p;
      }
    }
    return out;
  }

  /** Visao do ping dos hosts agora: por link, os destinos em ordem alfabetica (a mesma em todos os links) com o estado de cada um, mais a lista de linhas
      para a tabela: quem esta anormal agora (inicio pelo alerta do Zabbix, ou pelo historico) e quem voltou ao normal dentro da janela (com a hora da normalizacao).
      O estado de agora e o pior entre a leitura atual/historico e os alertas ativos do Zabbix: o que o Zabbix alerta nunca some do mapa. */
  function icmpOverview(input) {
    const icmp = input && input.icmp, analysis = input && input.analysis, now = num(input && input.now);
    const zx = icmpProblemIndex(input && input.problems);
    const byLink = {};
    for (const l of arr(analysis && analysis.links)) { const m = {}; l.routes.forEach(r => { m[r.raw] = r; }); byLink[l.id] = m; }
    const links = [], rows = [];
    const blank = () => ({ down: 0, slow: 0, loss: 0, unknown: 0, ok: 0, discarded: 0, total: 0 });
    const counts = blank();
    let zabbixSlowOk = 0;
    for (const link of arr(icmp && icmp.links)) {
      const entries = [], c = blank();
      for (const r of arr(link.routes)) {
        const raw = str(r.raw_name || r.name), a = byLink[str(link.id)] && byLink[str(link.id)][raw], base = a ? a.base : null;
        const lastT = a && a.cls.t.length ? a.cls.t[a.cls.t.length - 1] : null;
        const sustained = a && lastT !== null && now - lastT <= 900 ? a.cls.s[a.cls.s.length - 1] : null;
        let state = icmpNow(r, base, sustained), problem = null, source = state === "ok" || state === "unknown" ? "" : (sustained && sustained !== "down" ? "historico" : "leitura");
        const z = zx[raw];
        const live = state;
        let zabbixSlowOnly = false;
        if (z) {
          /* sem ping e perda do Zabbix sempre valem; o "ping alto" do Zabbix usa um limite fixo: so entra se o ping tambem estiver acima do normal do destino, ou se nao ha normal para comparar (poucas leituras) */
          const worst = ["down", "loss"].find(k => z[k]);
          if (worst && ICMP_RANK[worst] >= (state in ICMP_RANK ? ICMP_RANK[state] : -1)) { state = worst; problem = z[worst]; source = "zabbix"; }
          else if (z.slow && (state === "slow" || (base === null && (state === "ok" || state === "loss")))) { state = "slow"; problem = z.slow; source = "zabbix"; }
          zabbixSlowOnly = Boolean(z.slow) && state === "ok";
        }
        if (zabbixSlowOnly) zabbixSlowOk++;
        const entry = { id: str(link.id) + "|" + raw, linkId: str(link.id), linkLabel: str(link.label), name: icmpDestination(r.name || raw), raw, scope: str(r.scope), base, state, source, zabbixSlowOnly,
          ms: r.latency_ms === null || r.latency_ms === undefined ? null : num(r.latency_ms, null), loss: r.loss === null || r.loss === undefined ? null : num(r.loss, null),
          incidentId: problem ? str(problem.id) : "",
          deadSince: live === "down" || live === "unknown" ? icmpDeadSince(z, r) : null,
          deadMin: !(z && z.down && num(z.down.clock, 0) > 0) && Boolean(r.sem_resposta_desde_minimo), idle: live === "unknown" && !z && !(num(r.sem_resposta_desde, 0) > 0), discarded: false };
        entries.push(entry);
        const eps = a ? a.episodes : [];
        const open = eps.length && eps[eps.length - 1].ongoing ? eps[eps.length - 1] : null;
        for (const e of eps) {
          if (e === open) continue;
          rows.push(Object.assign({}, entry, { state: e.kind, source: "historico", incidentId: "", now: false, from: e.from, to: e.to, ongoing: false, duration: e.duration, peakMs: e.peakMs, peakLoss: e.peakLoss, startedBefore: e.startedBefore }));
        }
        if (state !== "ok" && state !== "unknown") {
          const from = problem ? num(problem.clock) : open ? open.from : null;
          rows.push(Object.assign({}, entry, { now: true, from, to: null, ongoing: true, duration: from !== null && now ? Math.max(0, now - from) : open ? open.duration : null,
            peakMs: open ? open.peakMs : entry.ms, peakLoss: open ? open.peakLoss : entry.loss, startedBefore: problem ? false : open ? open.startedBefore : false }));
        } else if (open) {
          rows.push(Object.assign({}, entry, { state: open.kind, source: "historico", incidentId: "", now: false, from: open.from, to: null, ongoing: false, recovered: true, duration: open.duration, peakMs: open.peakMs, peakLoss: open.peakLoss, startedBefore: open.startedBefore }));
        }
      }
      entries.sort((x, y) => (fold(x.name) < fold(y.name) ? -1 : fold(x.name) > fold(y.name) ? 1 : 0));
      links.push({ id: str(link.id), label: str(link.label), group: str(link.group), entries, counts: c });
    }
    /* Descarte: o destino so sai quando NENHUM link responde. Cada link tem de dar prova (sem ping ou sem leitura agora ha mais de 5 dias, pelo alerta do Zabbix ou pelas tendencias do item,
       ver icmpDeadSince) ou ser neutro (sem leitura agora e sem data nenhuma: nao ha o que ler), e pelo menos um link tem de dar prova.
       Quem ja responde nao descarta e o destino volta a contar na hora. Um link vivo, um link sem ping sem data ou ha ate 5 dias mantem o destino na contagem. */
    const dests = new Map();
    for (const l of links) for (const e of l.entries) {
      const key = fold(e.name), slot = dests.get(key) || { name: e.name, all: true, proof: 0, since: 0, links: 0 };
      const proof = e.deadSince !== null && now - e.deadSince > ICMP_DISCARD_S;
      slot.all = slot.all && (proof || e.idle);
      if (proof) slot.proof++;
      if ((e.deadSince || 0) >= slot.since) { slot.since = e.deadSince || 0; slot.atLeast = Boolean(e.deadMin); }
      slot.links++;
      dests.set(key, slot);
    }
    const dropped = new Set(), discarded = [];
    for (const [key, slot] of dests) if (slot.all && slot.proof) { dropped.add(key); discarded.push({ name: slot.name, since: slot.since, seconds: now - slot.since, links: slot.links, atLeast: Boolean(slot.atLeast) }); }
    discarded.sort((x, y) => (fold(x.name) < fold(y.name) ? -1 : fold(x.name) > fold(y.name) ? 1 : 0));
    for (let i = rows.length - 1; i >= 0; i--) if (dropped.has(fold(rows[i].name))) rows.splice(i, 1);
    for (const l of links) for (const e of l.entries) {
      e.discarded = dropped.has(fold(e.name));
      const k = e.discarded ? "discarded" : e.state;
      l.counts[k]++; l.counts.total++; counts[k]++; counts.total++;
    }
    const recent = x => x.to || x.from || 0;
    rows.sort((x, y) => (Number(y.now) - Number(x.now)) || (x.now
      ? (ICMP_RANK[y.state] - ICMP_RANK[x.state]) || (Number(x.from === null) - Number(y.from === null)) || ((x.from || 0) - (y.from || 0))
      : recent(y) - recent(x)));
    return { links, rows, counts, discarded, zabbixSlowOk, from: analysis ? analysis.from : null, to: analysis ? analysis.to : null, hasHistory: Boolean(analysis) };
  }

  /** Series por link para comparar: ping tipico (mediana dos destinos), perda media e quantos destinos estavam com problema, em faixas de `bucketS` segundos. */
  function icmpAggregate(analysis, opts) {
    const o = Object.assign({ bucketS: 60, scope: "all" }, opts);
    return arr(analysis && analysis.links).map(link => {
      const buckets = new Map();
      for (const r of link.routes) {
        if (o.scope !== "all" && r.scope !== o.scope) continue;
        const c = r.cls;
        for (let i = 0; i < c.t.length; i++) {
          const key = Math.floor(c.t[i] / o.bucketS);
          let b = buckets.get(key);
          if (!b) { b = { lat: [], loss: [], bad: 0, total: 0, lastRoute: null, lastBad: null }; buckets.set(key, b); }
          if (b.lastRoute !== r) { b.lastRoute = r; b.total++; }
          if (c.ms[i] !== null) b.lat.push(c.ms[i]);
          if (c.loss[i] !== null) b.loss.push(c.loss[i]);
          if (c.s[i] !== "ok" && b.lastBad !== r) { b.lastBad = r; b.bad++; }
        }
      }
      /* as faixas da ponta so tem parte dos destinos (cada um e medido num segundo diferente): a mediana delas compararia outra coisa */
      const faixas = [...buckets.entries()].sort((x, y) => x[0] - y[0]), cheia = Math.max(0, ...faixas.map(f => f[1].total)) / 2;
      while (faixas.length > 2 && faixas[0][1].total < cheia) faixas.shift();
      while (faixas.length > 2 && faixas[faixas.length - 1][1].total < cheia) faixas.pop();
      const points = faixas.map(([key, b]) => ({ t: key * o.bucketS, median: median(b.lat), loss: b.loss.length ? b.loss.reduce((x, y) => x + y, 0) / b.loss.length : null, bad: b.bad, total: b.total }));
      return { id: link.id, label: link.label, points };
    });
  }

  /* ---------------------------------------------------------------- ponto de atencao (problema de ping que persiste) */
  /* So entra quem esta anormal agora ha pelo menos 10 min com inicio conhecido: um pico de uma leitura nao vira ponto de atencao.
     Muitos destinos ruins pelo mesmo link (5 ou mais e pelo menos 1/4 dos destinos dele) viram um ponto do link; os demais sao agrupados por destino
     e comparados com os outros links: ruim em todos os links que tem leitura = problema do destino; normal em algum = problema do caminho pelo link ruim. */
  const ATTN_MIN_S = 600, ATTN_LINK_MIN = 5, ATTN_LINK_SHARE = 0.25;
  const UM_LINK = arr(CFG.links).length === 1;
  const ATTN_WORD = { down: "sem ping", slow: "com ping alto", loss: "com perda de pacotes" };

  function attentionPoints(ov, opts) {
    const o = Object.assign({ minS: ATTN_MIN_S }, opts);
    const links = arr(ov && ov.links);
    const rank = r => (r.state in ICMP_RANK ? ICMP_RANK[r.state] : -1);
    const persistent = arr(ov && ov.rows).filter(r => r && r.now && r.from !== null && r.from !== undefined && rank(r) > 0 && num(r.duration, 0) >= o.minS);
    const longest = rs => rs.reduce((w, r) => (num(r.duration) > num(w.duration) ? r : w));
    const worstOf = rs => rs.reduce((w, r) => (rank(r) > rank(w) || (rank(r) === rank(w) && num(r.duration) > num(w.duration)) ? r : w));
    const out = [], used = new Set();
    for (const l of links) {
      const counted = arr(l.entries).filter(e => !e.discarded).length;
      const mine = persistent.filter(r => r.linkId === l.id);
      if (mine.length < ATTN_LINK_MIN || mine.length < counted * ATTN_LINK_SHARE) continue;
      mine.forEach(r => used.add(r.id));
      const long = longest(mine);
      out.push({ kind: "link", linkId: str(l.id), linkLabel: str(l.label), state: worstOf(mine).state, count: mine.length, total: counted,
        duration: num(long.duration), startedBefore: Boolean(long.startedBefore), links: 1 });
    }
    const byDest = new Map();
    for (const r of persistent) {
      if (used.has(r.id)) continue;
      const key = fold(r.name);
      if (!byDest.has(key)) byDest.set(key, []);
      byDest.get(key).push(r);
    }
    for (const [key, rs] of byDest) {
      const seen = links.map(l => ({ l, e: arr(l.entries).find(e => fold(e.name) === key) })).filter(x => x.e && !x.e.discarded && x.e.state !== "unknown");
      const fine = seen.filter(x => x.e.state === "ok");
      const timed = fine.filter(x => x.e.ms !== null && x.e.ms !== undefined);
      const best = timed.length ? timed.reduce((w, x) => (x.e.ms < w.e.ms ? x : w)) : fine[0] || null;
      const worst = worstOf(rs), long = longest(rs);
      const bad = [...rs].sort((x, y) => rank(y) - rank(x) || num(y.duration) - num(x.duration))
        .map(r => ({ id: r.id, linkId: r.linkId, linkLabel: r.linkLabel, state: r.state, peakMs: r.peakMs, base: r.base, loss: r.loss }));
      out.push({ kind: "dest", scope: !fine.length && seen.length >= 2 ? "destino" : "link", name: worst.name, id: worst.id, state: worst.state, bad, links: bad.length,
        duration: num(long.duration), startedBefore: Boolean(long.startedBefore),
        alt: best ? { linkId: str(best.l.id), linkLabel: str(best.l.label), ms: best.e.ms === undefined ? null : best.e.ms } : null });
    }
    return out.sort((x, y) => (Number(y.kind === "link") - Number(x.kind === "link")) || (ICMP_RANK[y.state] - ICMP_RANK[x.state]) || (y.links - x.links) || (y.duration - x.duration));
  }

  /** Titulo e detalhe de um ponto de atencao, em texto simples. `label(id, nome)` da o nome do link mostrado . */
  function attentionText(p, label) {
    const name = label || ((id, fallback) => fallback || id);
    const ms = v => Math.round(num(v)) + " ms";
    const since = (p.startedBefore ? "Há mais de " : "Há ") + formatDuration(p.duration);
    const and = list => (list.length > 1 ? list.slice(0, -1).join(", ") + " e " + list[list.length - 1] : list[0] || "");
    if (p.kind === "link") {
      return { title: name(p.linkId, p.linkLabel) + ": " + p.count + " de " + p.total + " destinos com problema",
        detail: since + ". Quando tantos destinos falham pelo mesmo link, o mais provável é o próprio link." };
    }
    if (p.scope === "destino") {
      return { title: p.name + " " + ATTN_WORD[p.state] + " em todos os links",
        detail: since + ". Nenhum link chega normal a ele: o problema deve ser do destino, não da nossa rede." };
    }
    const one = p.bad.length === 1 ? p.bad[0] : null;
    /* ping alto e o ping tipico de 5 min, nao a ultima leitura (que pode ja ter baixado): o numero mostrado e o pico do episodio */
    const value = !one ? "" : one.state === "slow" && one.peakMs !== null && one.peakMs !== undefined ? " (chegou a " + ms(one.peakMs) + (one.base !== null && one.base !== undefined ? "; o normal é " + ms(one.base) : "") + ")"
      : one.state === "loss" && one.loss !== null && one.loss !== undefined ? " (" + Math.round(num(one.loss)) + "% de perda)" : "";
    const alt = p.alt ? " Por " + name(p.alt.linkId, p.alt.linkLabel) + " está normal" + (p.alt.ms !== null ? " (" + ms(p.alt.ms) + ")" : "") + "." : UM_LINK ? "" : " Nenhum outro link tem leitura para comparar.";
    return { title: p.name + " " + ATTN_WORD[p.state] + (UM_LINK ? "" : " por " + and(p.bad.map(b => name(b.linkId, b.linkLabel)))), detail: since + value + "." + alt };
  }

  /* ---------------------------------------------------------------- servicos do dia a dia (grade por nome, sobre o ping dos hosts) */
  /* Grupos e destinos vem do noc.yaml (campo "grupo"). Destino que nao vem da API aparece como "sem leitura", nunca como normal. */
  const SERVICE_GROUPS = arr(CFG.servicos).map(g => ({ id: str(g.id), label: str(g.label), items: arr(g.items).map(n => [n, n]) }));

  /** Grade de servicos a partir de icmpOverview: para cada servico do catalogo, a leitura em cada link (mesma ordem de `ov.links`), o pior estado, quantos links com problema e o link mais rapido entre os normais. */
  function icmpServices(ov) {
    const links = arr(ov && ov.links);
    const rank = state => (ICMP_RANK[state] !== undefined ? ICMP_RANK[state] : -1);
    const index = links.map(link => {
      const map = new Map();
      for (const e of arr(link.entries)) {
        const key = fold(e.name), old = map.get(key);
        if (!old || rank(e.state) > rank(old.state)) map.set(key, e);
      }
      return map;
    });
    const counts = { total: 0, ok: 0, bad: 0, unknown: 0, discarded: 0 };
    const groups = SERVICE_GROUPS.map(group => {
      const services = group.items.map(([name, label]) => {
        const cells = links.map((link, i) => {
          const e = index[i].get(fold(name));
          return e
            ? { linkId: str(link.id), linkLabel: str(link.label), state: e.state, ms: e.ms, loss: e.loss, base: e.base, entryId: e.id, missing: false, discarded: Boolean(e.discarded), deadSince: e.deadSince === undefined ? null : e.deadSince }
            : { linkId: str(link.id), linkLabel: str(link.label), state: "unknown", ms: null, loss: null, base: null, entryId: "", missing: true, discarded: false, deadSince: null };
        });
        const cut = cells.filter(c => c.discarded);
        if (cut.length && cells.every(c => c.discarded || c.missing)) {
          counts.total++; counts.discarded++;
          return { key: name, label, state: "discarded", discarded: true, since: Math.max(...cut.map(c => c.deadSince || 0)), bad: 0, known: cells.filter(c => !c.missing).length, total: cells.length, best: null, cells };
        }
        const known = cells.filter(c => c.state !== "unknown");
        const bad = known.filter(c => c.state !== "ok").length;
        const state = known.length ? known.reduce((worst, c) => (rank(c.state) > rank(worst) ? c.state : worst), "ok") : "unknown";
        let best = null;
        for (const c of cells) if (c.state === "ok" && c.ms !== null && c.ms !== undefined && (best === null || c.ms < best.ms)) best = { linkId: c.linkId, linkLabel: c.linkLabel, ms: c.ms };
        counts.total++;
        counts[state === "unknown" ? "unknown" : bad ? "bad" : "ok"]++;
        return { key: name, label, state, bad, known: known.length, total: cells.length, best, cells };
      });
      return { id: group.id, label: group.label, services, bad: services.filter(s => s.bad).length, total: services.length };
    });
    return { links: links.map(l => ({ id: str(l.id), label: str(l.label) })), groups, counts };
  }

  /** Melhor link por categoria (sobre o resultado de icmpServices). Usa o ping NORMAL de cada servico em cada link (a mediana do historico, `base`), nao a leitura do momento:
      um pico isolado nao troca o vencedor. So entra o link que tem o normal de pelo menos metade dos servicos da categoria; a comparacao usa so os servicos que TODOS esses links
      leem (o mesmo conjunto para todos), e o valor de cada link e a mediana desses normais. Com menos de 2 links comparaveis nao ha "melhor". Servico descartado nao conta. */
  function serviceCategoryBest(sv) {
    const links = arr(sv && sv.links);
    const has = c => Boolean(c) && !c.missing && !c.discarded && c.base !== null && c.base !== undefined && Number.isFinite(num(c.base, NaN));
    return arr(sv && sv.groups).map(g => {
      const services = arr(g.services).filter(s => !s.discarded);
      const idx = links.map((l, i) => i).filter(i => services.length && services.filter(s => has(arr(s.cells)[i])).length * 2 >= services.length);
      const common = idx.length ? services.filter(s => idx.every(i => has(arr(s.cells)[i]))) : [];
      const ranking = common.length ? idx.map(i => ({ linkId: str(links[i].id), linkLabel: str(links[i].label), ms: median(common.map(s => num(s.cells[i].base))) }))
        .sort((a, b) => a.ms - b.ms) : [];
      const out = links.filter((l, i) => !idx.includes(i)).map(l => ({ linkId: str(l.id), linkLabel: str(l.label) }));
      return { id: str(g.id), label: str(g.label), ranking, best: ranking.length >= 2 ? ranking[0] : null, common: common.length, total: services.length, out };
    });
  }

  /* ---------------------------------------------------------------- mapa-mundi dos destinos do ping */
  /* Onde fica cada destino vem do noc.yaml (campo "lugar"), nao de geolocalizacao de IP: site com CDN responde de perto de quem pergunta e o IP dele nao diz onde ele esta.
     "area" = destino nacional sem cidade certa: vira um circulo, nao um ponto. Destino sem lugar aparece numa linha de aviso, fora do mapa. */
  const WORLD_PLACES = CFG.lugares || {};
  const WORLD_INDEX = new Map();
  for (const [name, place] of Object.entries(CFG.destinos || {})) WORLD_INDEX.set(fold(name), { place, basis: (WORLD_PLACES[place] || {}).kind || "city" });

  /** Os destinos do ping agrupados por local, com a media de ping de cada link nos hosts de cada local.
      A media e a do periodo do historico (analysis, de icmpAnalyze): media dos hosts do local, cada host com a media das suas leituras que responderam.
      Sem historico (ainda carregando) vale o ping de agora e `basis` diz "agora". Destino descartado (sem ping em nenhum link ha mais de ICMP_DISCARD_DAYS dias) nao entra na media. */
  function worldModel(ov, analysis) {
    const links = arr(ov && ov.links).map(l => ({ id: str(l.id), label: str(l.label) }));
    const mean = list => (list.length ? list.reduce((a, b) => a + b, 0) / list.length : null);
    const hist = new Map();
    for (const l of arr(analysis && analysis.links)) for (const r of arr(l.routes)) {
      const v = arr(r.cls && r.cls.ms).filter(x => x !== null && x !== undefined && Number.isFinite(num(x, NaN))).map(x => num(x));
      if (v.length) hist.set(str(l.id) + "|" + fold(r.name), mean(v));
    }
    const hosts = new Map();
    for (const link of arr(ov && ov.links)) for (const e of arr(link.entries)) {
      const key = fold(e.name), h = hosts.get(key) || { name: e.name, scope: e.scope, discarded: Boolean(e.discarded), states: [], byLink: {} };
      const avg = hist.has(str(link.id) + "|" + key) ? hist.get(str(link.id) + "|" + key) : null;
      h.byLink[str(link.id)] = { value: analysis ? avg : (e.ms === null || e.ms === undefined ? null : num(e.ms, null)), state: e.state };
      h.states.push(e.state);
      hosts.set(key, h);
    }
    const worst = states => {
      const live = states.filter(s => s in ICMP_RANK);
      return live.length ? live.reduce((w, s) => (ICMP_RANK[s] > ICMP_RANK[w] ? s : w), "ok") : "unknown";
    };
    const placeMap = new Map(), unplaced = [];
    for (const [key, h] of hosts) {
      const where = WORLD_INDEX.get(key), state = h.discarded ? "discarded" : worst(h.states);
      if (!where || !WORLD_PLACES[where.place]) { unplaced.push({ name: h.name, state, scope: h.scope, byLink: h.byLink }); continue; }
      let p = placeMap.get(where.place);
      if (!p) { p = Object.assign({ id: where.place, hosts: [] }, WORLD_PLACES[where.place]); placeMap.set(where.place, p); }
      p.hosts.push({ name: h.name, basis: where.basis, state, discarded: h.discarded, scope: h.scope, byLink: h.byLink });
    }
    const places = [...placeMap.values()].map(p => {
      const counted = p.hosts.filter(h => !h.discarded);
      const states = counted.map(h => h.state);
      return Object.assign(p, {
        hosts: p.hosts.sort((x, y) => (fold(x.name) < fold(y.name) ? -1 : 1)),
        state: counted.length ? worst(states) : "discarded",
        bad: counted.filter(h => h.state === "down" || h.state === "slow" || h.state === "loss").length,
        counted: counted.length,
        byLink: links.map(l => {
          const withLink = counted.filter(h => h.byLink[l.id]), vals = withLink.map(h => h.byLink[l.id].value).filter(v => v !== null && v !== undefined);
          return { id: l.id, label: l.label, mean: mean(vals), answered: vals.length, total: withLink.length };
        })
      });
    }).sort((x, y) => (fold(x.label) < fold(y.label) ? -1 : 1));
    unplaced.sort((x, y) => (fold(x.name) < fold(y.name) ? -1 : 1));
    return { places, unplaced, links, basis: analysis ? "media" : "agora", hours: analysis ? num(analysis.hours, null) : null, total: hosts.size };
  }

  /* ---------------------------------------------------------------- historico dos testes de velocidade (download, upload e ping de cada link) */
  const SPEED_METRICS = { download: { unit: "Mbps", contract: "download_mbps", label: "Download" }, upload: { unit: "Mbps", contract: "upload_mbps", label: "Upload" }, ping: { unit: "ms", contract: null, label: "Ping" } };
  const SPEED_RANGES = [24, 168, 720];
  const SPEED_ORDER = arr(CFG.links).map(l => str(l.id));
  /* passou de tres testes e meio sem medida, a linha quebra em vez de ligar dois pontos distantes (a linha reta inventaria medidas que ninguem fez) */
  const SPEED_GAP_S = 3.5 * 60 * ((CFG.velocidade || {}).cada_min || 60);

  /** Periodo que vale: 24 h, 7 dias ou 30 dias. Na visao por hora do dia o de 24 h nao serve (1 teste por hora nao tem mediana), entao sobe para 7 dias. */
  function speedRange(range, view) {
    const r = SPEED_RANGES.includes(num(range, 0)) ? num(range, 0) : 168;
    return view === "hour" && r < 168 ? 168 : r;
  }

  const speedHourCache = new Map();
  let speedHourFormat = null;
  /** Hora cheia (0 a 23) no fuso do noc.yaml. */
  function horaLocal(seconds) {
    const bucket = Math.floor(seconds / 3600);
    if (speedHourCache.has(bucket)) return speedHourCache.get(bucket);
    let hour;
    try {
      if (!speedHourFormat) speedHourFormat = new Intl.DateTimeFormat("en-GB", { timeZone: FUSO, hour: "2-digit", hourCycle: "h23" });
      hour = Number(speedHourFormat.formatToParts(new Date(bucket * 3600000)).find(p => p.type === "hour").value) % 24;
    } catch (error) { hour = bucket % 24; }
    if (speedHourCache.size > 2000) speedHourCache.clear();
    speedHourCache.set(bucket, hour);
    return hour;
  }

  /**
   * Historico dos testes de velocidade pronto para desenhar (/api/velocidade/historico): uma entrada por link, na ordem do noc.yaml.
   * opts: metric (download, upload ou ping), contracts (id do link -> { download_mbps, upload_mbps }).
   * Cada link traz os testes em ordem (points: [segundos, valor]), a linha com quebra nas lacunas (line: [milissegundos, valor ou null]),
   * mediana, minimo, maximo, ultimo teste, a mediana em % do contrato (so download e upload, com contrato e em link que o painel avalia: judged) e a mediana de cada hora do dia (byHour, 24 posicoes).
   */
  function speedModel(data, opts) {
    const o = Object.assign({ metric: "download", contracts: {} }, opts);
    const metric = SPEED_METRICS[o.metric] ? o.metric : "download", spec = SPEED_METRICS[metric];
    const rank = id => { const i = SPEED_ORDER.indexOf(id); return i < 0 ? SPEED_ORDER.length : i; };
    const links = arr(data && data.links).filter(l => l && str(l.id)).map(l => {
      const points = arr(l[metric]).map(p => [num(p && p.clock, 0), p && p.value !== null && p.value !== undefined ? num(p.value, null) : null])
        .filter(p => p[0] > 0 && p[1] !== null && p[1] >= 0).sort((a, b) => a[0] - b[0]);
      const values = points.map(p => p[1]), line = [];
      points.forEach((p, i) => {
        if (i && p[0] - points[i - 1][0] > SPEED_GAP_S) line.push([Math.round((p[0] + points[i - 1][0]) / 2 * 1000), null]);
        line.push([p[0] * 1000, p[1]]);
      });
      const groups = Array.from({ length: 24 }, () => []);
      points.forEach(p => groups[horaLocal(p[0])].push(p[1]));
      const own = o.contracts && o.contracts[str(l.id)], contract = spec.contract ? num(own && own[spec.contract], null) : null, mid = median(values);
      const judged = !(own && own.ignore_bandwidth_score === true);
      return {
        id: str(l.id), label: str(l.label) || str(l.id), points, line, count: values.length, median: mid,
        min: values.length ? Math.min(...values) : null, max: values.length ? Math.max(...values) : null,
        last: values.length ? values[values.length - 1] : null, lastAt: points.length ? points[points.length - 1][0] : null,
        contract: contract && contract > 0 ? contract : null, judged, pctOfContract: judged && mid !== null && contract && contract > 0 ? mid / contract * 100 : null,
        byHour: groups.map((g, hour) => ({ hour, median: median(g), count: g.length }))
      };
    }).sort((a, b) => rank(a.id) - rank(b.id) || (fold(a.label) < fold(b.label) ? -1 : 1));
    const stamps = links.map(l => l.lastAt).filter(t => t !== null);
    return { metric, unit: spec.unit, hours: num(data && data.hours, null), links, count: links.reduce((n, l) => n + l.count, 0), lastAt: stamps.length ? Math.max(...stamps) : null };
  }

  /**
   * Teste de um link mais perto de um instante (segundos): { value, at, distance, gap } ou null se o link nao tem teste. Em empate vale o mais antigo.
   * gap = o teste mais perto esta a mais de metade do vao que quebra a linha: naquele instante o link nao tinha teste (a dica diz "sem teste" em vez de emprestar um valor de horas atras).
   * O eixo de tempo do grafico so lista a serie cujo ponto esta mais perto do cursor, e os links testam em minutos diferentes: por isso a dica busca o teste de cada link aqui.
   */
  function speedNearest(link, seconds) {
    const pts = link && Array.isArray(link.points) ? link.points : [], t = num(seconds, null);
    if (!pts.length || t === null) return null;
    let lo = 0, hi = pts.length - 1;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (pts[mid][0] < t) lo = mid + 1; else hi = mid; }
    const after = pts[lo], before = lo > 0 ? pts[lo - 1] : null;
    const best = before && Math.abs(t - before[0]) <= Math.abs(after[0] - t) ? before : after, distance = Math.abs(t - best[0]);
    return { value: best[1], at: best[0], distance, gap: distance > SPEED_GAP_S / 2 };
  }

  /* ---------------------------------------------------------------- busca rapida */
  function suggest(query, data, limit = 8) {
    const tokens = fold(query).split(/\s+/).filter(Boolean);
    if (!tokens.length) return [];
    const hit = text => { const t = fold(text); return tokens.every(k => t.includes(k)); };
    const out = [];
    for (const link of arr(data.links)) if (hit(link.label + " " + link.id)) out.push({ kind: "link", id: link.id, label: link.label, sub: "Link de internet" });
    for (const proxy of arr(data.proxies)) if (hit(proxy.name)) out.push({ kind: "proxy", id: proxy.id, label: proxy.name, sub: "Ponto de coleta" });
    for (const host of hostsWithProblems(data.problems, data.hosts)) if (host.id !== "-" && hit(host.name)) out.push({ kind: "host", id: host.id, label: host.name, sub: host.count + (host.count === 1 ? " incidente" : " incidentes") });
    for (const host of arr(data.hosts)) {
      if (out.length >= limit * 3) break;
      if (!out.some(o => o.kind === "host" && o.id === host.id) && hit(host.name)) out.push({ kind: "host", id: host.id, label: host.name, sub: "Sem incidente" });
    }
    for (const problem of sortProblems(data.problems)) if (hit(problem.name + " " + problem.hostNames.join(" "))) out.push({ kind: "incident", id: problem.id, label: problem.name, sub: problem.hostLabel });
    return out.slice(0, limit);
  }

  /* ---------------------------------------------------------------- hash da URL */
  function parseHash(hash) {
    const text = str(hash).replace(/^#\/?/, "");
    const params = new URLSearchParams(text);
    const list = key => str(params.get(key)).split(",").map(s => s.trim()).filter(Boolean);
    const filters = Object.assign({}, DEFAULT_FILTERS, {
      sev: list("sev").map(Number).filter(n => Number.isInteger(n) && n >= 0 && n <= 5),
      q: str(params.get("q")),
      unack: params.get("unack") === "1",
      hideSuppressed: params.get("hs") === "1",
      group: str(params.get("g")),
      proxy: str(params.get("p")),
      name: str(params.get("n")),
      host: str(params.get("h")),
      maint: ["only", "hide"].includes(params.get("m")) ? params.get("m") : ""
    });
    const drawerText = str(params.get("d"));
    const separator = drawerText.indexOf(":");
    const drawer = separator > 0 && drawerText.length > separator + 1 && ["incident", "host", "link", "proxy", "health", "core", "icmp", "ha", "sinal"].includes(drawerText.slice(0, separator))
      ? { kind: drawerText.slice(0, separator), id: drawerText.slice(separator + 1) } : null;
    const tv = params.get("tv");
    return {
      filters,
      drawer,
      page: /^[a-z]{1,12}$/.test(str(params.get("pg"))) ? params.get("pg") : "",
      tv: tv === null ? null : Math.min(120, Math.max(5, Math.trunc(num(tv, 20)))),
      range: ["1", "6", "24", "168"].includes(str(params.get("r"))) ? Number(params.get("r")) : null,
      group_by: ["name", "host"].includes(params.get("by")) ? params.get("by") : ""
    };
  }

  /* Quem chega por /?mode=tv abre direto no modo TV, com a troca de cena padrao de 20 s. */
  function tvFromSearch(search) {
    return new URLSearchParams(str(search)).get("mode") === "tv" ? 20 : null;
  }

  function buildHash(state) {
    const f = Object.assign({}, DEFAULT_FILTERS, state.filters);
    const params = new URLSearchParams();
    if (f.sev.length) params.set("sev", [...f.sev].sort((a, b) => b - a).join(","));
    if (f.q.trim()) params.set("q", f.q.trim());
    if (f.unack) params.set("unack", "1");
    if (f.hideSuppressed) params.set("hs", "1");
    if (f.group) params.set("g", f.group);
    if (f.proxy) params.set("p", f.proxy);
    if (f.name) params.set("n", f.name);
    if (f.host) params.set("h", f.host);
    if (f.maint) params.set("m", f.maint);
    if (state.group_by) params.set("by", state.group_by);
    if (state.range) params.set("r", String(state.range));
    if (state.drawer) params.set("d", state.drawer.kind + ":" + state.drawer.id);
    if (state.tv) params.set("tv", String(state.tv));
    if (state.page && state.page !== "resumo") params.set("pg", state.page);
    const text = params.toString();
    return text ? "#" + text : "";
  }

  /* ---------------------------------------------------------------- exportacao */
  function csvCell(value) {
    const text = str(value);
    return /[",\n\r;]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
  }

  function toCsv(problems, now) {
    const header = ["severidade", "incidente", "hosts", "grupos", "inicio", "duracao_s", "reconhecido", "suprimido", "manutencao", "dados_operacionais"];
    const lines = [header.join(";")];
    for (const p of arr(problems)) {
      lines.push([
        severityInfo(p.severity).label, p.name, p.hostNames.join(" | "), p.groups.join(" | "),
        p.clock ? new Date(p.clock * 1000).toISOString() : "", p.clock ? Math.max(0, now - p.clock) : "",
        p.acknowledged ? "sim" : "nao", p.suppressed ? "sim" : "nao", p.inMaintenance ? "sim" : "nao", p.opdata
      ].map(csvCell).join(";"));
    }
    return lines.join("\r\n");
  }

  return {
    SEVERITY, DEFAULT_FILTERS, severityInfo, fold, formatDuration, normalizeOverview, normalizeProblem, resolvedModel, normalizeHost, normalizeProxy, hideAddress,
    normalizeMaintenance, matchProblem, filterProblems, sortProblems, activeFilterCount, severityCounts, clusterByName,
    hostsWithProblems, groupBy, groupLinkMap, problemsPerLink, healthSummary, proxySummary, linkSummary, overallState, plainSummary, plainName, plainAge,
    icmpDestination, icmpBaseline, icmpIsSlow, icmpInstant, icmpNow, icmpClassify, icmpEpisodes, icmpAnalyze, icmpProblemIndex, icmpDeadSince, ICMP_DISCARD_DAYS, icmpOverview, icmpAggregate, attentionPoints, attentionText, SERVICE_GROUPS, icmpServices, serviceCategoryBest, WORLD_PLACES, worldModel, SPEED_METRICS, SPEED_RANGES, speedRange, speedModel, speedNearest, horaLocal,
    availability, dailyStrip, availabilityLevel, speedReference, speedBar, findOutages, resumirSerie, seriesStats, sparkPath, sparkArea, timelineEvents, suggest, parseHash,
    buildHash, tvFromSearch, toCsv
  };
});
