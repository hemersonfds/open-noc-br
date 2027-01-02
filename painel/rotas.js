/* tempo ate o primeiro byte de cada link, por onde cada link passa e o aviso de demonstracao. */
(function () {
  "use strict";
  const V = window.NOC, esc = V.esc, fmt = V.fmt;
  const $ = id => document.getElementById(id);
  const put = (id, html) => V.put($(id), html);
  const marca = (id, texto, tom) => { $(id).textContent = texto; $(id).className = "state-tag" + (tom ? " " + tom : ""); };
  const PARTES = [["dns_ms", "DNS", "#22d3ee"], ["tcp_ms", "Conexão", "#a855f7"], ["tls_ms", "Criptografia", "#f5a524"], ["server_wait_ms", "Espera do servidor", "#10d99a"]];

  document.querySelectorAll("[data-nome]").forEach(el => { el.textContent = V.CFG.nome || "NOC"; });
  $("demoAviso").hidden = !V.CFG.demo;
  if (V.UM) {
    document.querySelectorAll("[data-um]").forEach(el => { el.textContent = el.dataset.um; });
    document.querySelectorAll('[data-tab="placar"], #scorePanel, #routesLink').forEach(el => { el.hidden = true; });
  }
  if (!(V.CFG.servicos || []).length) $("svcPanel").hidden = true;
  if (!(V.CFG.velocidade || {}).cada_min) $("speedPanel").hidden = true;

  V.renderWeb = function () {
    const links = (V.store.web.data && V.store.web.data.links) || [], lidos = links.filter(l => V.num(l.ttfb_ms) !== null);
    if (!lidos.length) { marca("webState", "Sem dados", "warn"); put("webBars", '<p class="empty">Nenhuma medição recente.</p>'); return; }
    marca("webState", V.UM ? "Medido" : lidos.length === links.length ? "Todos medidos" : lidos.length + " de " + links.length + " medidos", lidos.length === links.length ? "ok" : "warn");
    const maior = Math.max(...lidos.map(l => l.ttfb_ms));
    put("webBars", links.map(l => {
      const t = V.num(l.ttfb_ms), partes = PARTES.map(([k, nome, cor]) => ({ nome, cor, v: V.num((l.breakdown || {})[k]) })).filter(p => p.v);
      return '<div class="wb"><span><i class="dot" style="--c:' + V.opColor(l.id) + '"></i>' + esc(V.opLabel(l.id, l.label)) + '</span><div class="trilho">' + (t === null ? "" : '<div style="width:' + (t / maior * 100).toFixed(1) + '%">' +
        partes.map(p => '<i style="flex:' + p.v + " 1 0;--c:" + p.cor + '" title="' + p.nome + ": " + fmt(p.v, 1, " ms") + '"></i>').join("") + "</div>") + "</div><b>" + (t === null ? "—" : fmt(t, 0, " ms")) + "</b></div>";
    }).join("") + '<p class="legend-line" aria-hidden="true">' + PARTES.map(([, nome, cor]) => '<span><i class="dot" style="--c:' + cor + '"></i>' + nome + "</span>").join("") + "</p>");
  };

  const data = (seg, comHora) => new Date(seg * 1000).toLocaleString("pt-BR", Object.assign({ timeZone: V.FUSO, day: "2-digit", month: "2-digit" }, comHora ? { hour: "2-digit", minute: "2-digit" } : {}));

  V.renderRoutes = function () {
    const r = V.store.routes.data;
    $("routesPanel").hidden = Boolean(r && !r.enabled);
    if (!r) { put("routesLink", ""); put("routesList", '<p class="empty">Sem dados das rotas agora.</p>'); return; }
    if (!r.enabled || !r.links.length) return;
    const l = r.links.find(x => x.id === V.ui.routeLink) || r.links[0];
    put("routesLink", r.links.map(x => '<button type="button" data-act="route-link" data-id="' + esc(x.id) + '" aria-pressed="' + (x === l) + '">' + esc(V.opLabel(x.id, x.label)) + "</button>").join(""));
    const nome = id => ((r.places[id] || {}).label || id).split(",")[0];
    const linhas = Object.entries(l.routes).sort((a, b) => a[1].ms - b[1].ms).map(([lugar, x]) => {
      const pontos = x.p.map(p => {
        const [id, m] = p.split("|"), dica = m === "?" ? "um salto deste trecho não se identificou" : m === "d" ? "deduzido pelo tempo, sem nome no caminho" : "";
        return '<span class="ponto' + (m ? " incerto" : "") + '"' + (dica ? ' title="' + dica + '"' : "") + ">" + esc(nome(id)) + (m ? " ?" : "") + "</span>";
      }).join('<span class="seta" aria-hidden="true">→</span>');
      return "<tr><td><strong>" + esc(nome(lugar)) + "</strong><small> " + esc(x.d) + "</small></td><td class=\"num\">" + fmt(x.ms, 0, " ms") + '</td><td><div class="rota">' + pontos + "</div>" + (x.de ? "<small>medido em " + esc(x.de.split("-").reverse().join("/")) + "</small>" : "") + "</td></tr>";
    }).join("");
    put("routesList", linhas ? "<table><thead><tr><th>Destino</th><th>Ida e volta</th><th>Caminho</th></tr></thead><tbody>" + linhas + "</tbody></table>" : '<p class="empty">Este link ainda não tem rota medida. A medição acontece uma vez por dia, às ' + esc(V.CFG.rotas || "") + ".</p>");
    $("routesNote").textContent = (l.measured_at ? "Medido em " + data(l.measured_at, true) + ". " : "") + "As cidades saem do nome que os roteadores do caminho divulgam e do tempo de resposta de cada um. Cidade com “?” é estimativa.";
  };
})();
