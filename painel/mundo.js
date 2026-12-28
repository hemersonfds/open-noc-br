/* mapa-mundi dos destinos do ping. Um ponto por lugar (e um circulo para destino nacional sem cidade certa) e, ao passar o mouse, a media do ping
   de cada link nos destinos daquele lugar. O contorno dos paises vem de mundo.json (Natural Earth, ver TERCEIROS.md) e so e buscado
   quando o card tem o que mostrar; sem ele (ou sem a biblioteca de graficos) os mesmos dados continuam na lista logo abaixo do mapa. */
(function () {
  "use strict";
  const V = window.NOC, C = V.C, esc = V.esc, fmt = V.fmt;

  const put = (id, html) => { const el = document.getElementById(id); if (el) V.put(el, html); };
  const text = (id, value) => { const el = document.getElementById(id); if (el && el.textContent !== value) el.textContent = value; };
  const STATE = { down: "Sem ping", slow: "Ping alto", loss: "Perda de pacotes", ok: "Normal", unknown: "Sem leitura", discarded: "Descartado" };
  const COLOR = { down: "#f3485b", slow: "#f5a524", loss: "#ff8a3d", ok: "#10d99a", unknown: "#8c96a8", discarded: "#8c96a8" };
  const MAP_NAME = "noc-mundo";
  const ms = v => (v === null || v === undefined ? "—" : fmt(v, v < 10 ? 1 : 0, " ms"));
  const plural = (n, one, many) => n + " " + (n === 1 ? one : many);
  const hours = h => (h === 1 ? "1 hora" : h + " horas");
  const rgba = (hex, a) => { const n = parseInt(hex.slice(1), 16); return "rgba(" + (n >> 16) + "," + ((n >> 8) & 255) + "," + (n & 255) + "," + a + ")"; };

  /** Projecao Miller: como a de Mercator (o mapa que todo mundo conhece) sem esticar tanto perto dos polos. Sem ela o mapa sairia achatado. */
  const MILLER = {
    project: pt => [pt[0] / 180 * Math.PI, -1.25 * Math.log(Math.tan(Math.PI / 4 + 0.4 * pt[1] / 180 * Math.PI))],
    unproject: pt => [pt[0] * 180 / Math.PI, (2.5 * Math.atan(Math.exp(0.8 * -pt[1])) - 0.625 * Math.PI) * 180 / Math.PI]
  };

  /* ---------------------------------------------------------------- contorno dos paises (mundo.json) */
  const here = document.currentScript && document.currentScript.src;
  /** Ao lado deste script e com o mesmo ?v= dele: quem publica uma versao nova do painel troca os dois juntos. */
  const WORLD_URL = (() => { try { const u = new URL(here); u.pathname = u.pathname.replace(/[^/]*$/, "mundo.json"); return u.href; } catch (error) { return "/mundo.json"; } })();
  /* aspect: largura / altura do mundo ja projetado, calculada do proprio mundo.json. O ECharts estica o mapa ate preencher a caixa que recebe (nao guarda a proporcao),
     entao a caixa e montada com esta proporcao (ver frame); sem isso os continentes saem achatados ou esticados conforme o tamanho do card. */
  const world = { status: "idle", error: "", failedAt: 0, zoom: 1, center: null, aspect: 2 };

  function worldAspect(geo) {
    let minLon = 180, maxLon = -180, minLat = 90, maxLat = -90;
    const walk = c => {
      if (typeof c[0] === "number") { minLon = Math.min(minLon, c[0]); maxLon = Math.max(maxLon, c[0]); minLat = Math.min(minLat, c[1]); maxLat = Math.max(maxLat, c[1]); } else c.forEach(walk);
    };
    for (const f of geo.features) if (f && f.geometry && Array.isArray(f.geometry.coordinates)) walk(f.geometry.coordinates);
    const width = (maxLon - minLon) / 180 * Math.PI, height = Math.abs(MILLER.project([0, minLat])[1] - MILLER.project([0, maxLat])[1]);
    return width > 0 && height > 0 ? width / height : 2;
  }
  /** Retangulo do mapa dentro da caixa do grafico: o maior com a proporcao do mundo, centralizado. */
  function frame(w, h) {
    const pad = 6, mw = Math.max(1, Math.min(w - 2 * pad, (h - 2 * pad) * world.aspect));
    return { left: Math.round((w - mw) / 2), top: Math.round((h - mw / world.aspect) / 2), width: Math.round(mw), height: Math.round(mw / world.aspect) };
  }

  function loadWorld() {
    if (world.status === "loading" || world.status === "ok") return;
    if (world.status === "error" && Date.now() - world.failedAt < 60000) return;
    world.status = "loading";
    fetch(WORLD_URL, { credentials: "same-origin", signal: AbortSignal.timeout(30000) })
      .then(r => { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(geo => {
        if (!geo || !Array.isArray(geo.features) || !geo.features.length) throw new Error("arquivo do mapa vazio");
        window.echarts.registerMap(MAP_NAME, geo);
        world.aspect = worldAspect(geo);
        world.status = "ok";
      })
      .catch(error => { world.status = "error"; world.error = String(error && error.message || error); world.failedAt = Date.now(); })
      .then(() => V.schedule());
  }
  /** Parte da assinatura do desenho: muda quando o contorno chega, falha ou (na falha) a cada minuto, para tentar de novo. */
  V.worldState = () => world.status + (world.status === "error" ? Math.floor(Date.now() / 60000) : "");

  const known = () => { const d = V.store.icmp.data; return Boolean(d && Array.isArray(d.links) && d.links.length); };

  /** Se o mapa quebrar, o resto do painel continua. */
  const guard = fn => function () {
    try { return fn.apply(this, arguments); } catch (error) {
      console.error(error);
      const tag = document.getElementById("mundoState");
      if (tag) { tag.textContent = "Erro ao desenhar"; tag.className = "state-tag bad"; }
    }
  };

  /* ---------------------------------------------------------------- dica ao passar o mouse */
  const meanCell = l => (l.total === 0 ? "—" : l.answered === 0 ? '<span class="mt-none">sem leitura</span>' : "<b>" + esc(ms(l.mean)) + "</b>" + (l.answered < l.total ? " <small>(" + l.answered + " de " + l.total + ")</small>" : ""));

  /** Conteudo da dica de um lugar: nome, situacao agora, destinos e a media de cada link. Texto de fora (nome do destino) sempre escapado. */
  V.worldTip = function (p, m) {
    const names = p.hosts.filter(h => !h.discarded).map(h => h.name), shown = names.slice(0, 6);
    const presumed = p.hosts.some(h => h.basis === "country");
    const sub = p.counted ? plural(p.counted, "destino", "destinos") + (p.bad ? " · " + p.bad + " com problema agora" : "") : "todos os destinos estão descartados (sem ping há mais de " + V.C.ICMP_DISCARD_DAYS + " dias)";
    return '<div class="mundo-tip"><b>' + esc(p.label) + '</b><span class="mt-sub"><i style="--c:' + COLOR[p.state] + '"></i>' + esc(STATE[p.state]) + " · " + esc(sub) + "</span>" +
      (names.length ? '<span class="mt-hosts">' + esc(shown.join(", ")) + (names.length > shown.length ? " e mais " + (names.length - shown.length) : "") + "</span>" : "") +
      (p.counted ? '<table><caption>' + (m.basis === "media" ? "Média de " + esc(hours(m.hours)) : "Ping de agora (sem histórico)") + "</caption><tbody>" +
        p.byLink.map(l => '<tr><th scope="row"><i style="--c:' + V.opColor(l.id) + '"></i>' + esc(V.opLabel(l.id, l.label)) + "</th><td>" + meanCell(l) + "</td></tr>").join("") + "</tbody></table>" : "") +
      (presumed ? '<span class="mt-foot">Cidade presumida: o nome de pelo menos um destino só diz o país, o estado ou um código de cidade ambíguo.</span>' : "") +
      (p.kind === "area" ? '<span class="mt-foot">CDN, grandes sites e provedores nacionais: respondem do ponto mais perto, não de um lugar fixo.</span>' : "") + "</div>";
  };

  /* ---------------------------------------------------------------- texto, lista e cabecalho do card */
  function tagFor(m) {
    const bad = m.places.filter(p => p.state === "down" || p.state === "slow" || p.state === "loss"), down = bad.some(p => p.state === "down");
    return !m.places.length ? ["Sem dados", "state-tag warn"] : [bad.length ? plural(bad.length, "lugar com problema", "lugares com problema") : "Tudo normal", "state-tag " + (down ? "bad" : bad.length ? "warn" : "ok")];
  }

  function noteFor(m) {
    if (!m.places.length) return "";
    const asked = V.ui.icmpRange;
    const window = m.basis !== "media" ? "O histórico do ping ainda não chegou: o que aparece é o ping de agora, não a média."
      : asked !== m.hours ? "Carregando as " + hours(asked) + " (o Zabbix leva alguns segundos); enquanto isso vale " + (m.hours === 1 ? "a última hora" : "o que já chegou") + "."
        : "Média do ping na janela de " + hours(m.hours) + ", a mesma da tabela de hosts anormais.";
    return window + " Cada link mostra a média dos destinos do lugar (de cada destino, só das leituras que responderam; “2 de 3” diz quantos responderam). " +
      "O lugar vem do noc.yaml, não do endereço IP: um site com CDN responde do ponto mais perto de quem pergunta. Destinos nacionais sem cidade certa ficam juntos no círculo. " +
      "Destinos descartados (sem ping há mais de " + V.C.ICMP_DISCARD_DAYS + " dias) não entram.";
  }

  function unplacedFor(m) {
    const fresh = m.unplaced.map(u => u.name);
    return fresh.length ? "Sem lugar no noc.yaml, por isso fora do mapa: " + fresh.join(", ") + "." : "";
  }

  const listCell = l => (l.total === 0 ? "—" : l.answered === 0 ? "sem leitura" : esc(ms(l.mean)) + (l.answered < l.total ? "<small>" + l.answered + " de " + l.total + "</small>" : ""));
  function listFor(m) {
    if (!m.places.length) return "";
    const head = ["Lugar", "Destinos"].concat(m.links.map(l => esc(V.opLabel(l.id, l.label)))).map(h => "<th>" + h + "</th>").join("");
    const rows = m.places.map(p => '<tr style="--c:' + COLOR[p.state] + '"><td data-l="Lugar"><div class="mundo-place"><i></i><span><strong>' + esc(p.label) + "</strong><small>" + esc(STATE[p.state]) + (p.kind === "area" ? " · círculo" : "") + "</small></span></div></td>" +
      '<td class="num" data-l="Destinos">' + p.counted + (p.hosts.length > p.counted ? "<small>+" + (p.hosts.length - p.counted) + " descartado(s)</small>" : "") + "</td>" +
      p.byLink.map(l => '<td class="num" data-l="' + esc(V.opLabel(l.id, l.label)) + '">' + listCell(l) + "</td>").join("") + "</tr>").join("");
    return "<table class=\"mundo-table\"><thead><tr>" + head + "</tr></thead><tbody>" + rows + "</tbody></table>";
  }

  V.renderMundo = guard(function (d) {
    const ui = V.ui, m = V.lastWorld = C.worldModel(d.icmp, V.icmpAnalysis());
    const [label, cls] = tagFor(m), tag = document.getElementById("mundoState");
    if (tag) { tag.textContent = known() ? label + (m.places.length ? " · " + plural(m.places.reduce((n, p) => n + p.counted, 0), "destino", "destinos") : "") : "Sem dados"; tag.className = known() ? cls : "state-tag warn"; }
    put("mundoRange", [[1, "1 h"], [6, "6 h"]].map(([h, t]) => '<button type="button" data-act="icmp-range" data-h="' + h + '" aria-pressed="' + (ui.icmpRange === h) + '">' + t + "</button>").join(""));
    put("mundoZoom", [["in", "+", "Aproximar o mapa"], ["out", "−", "Afastar o mapa"], ["reset", "↺", "Mostrar o mundo todo"]].map(([k, t, tip]) =>
      '<button type="button" data-act="mundo-zoom" data-d="' + k + '" aria-label="' + tip + '" title="' + tip + '"' + (world.status !== "ok" || (k !== "in" && world.zoom <= 1) ? " disabled" : "") + ">" + t + "</button>").join(""));
    text("mundoNote", known() ? noteFor(m) : "");
    const unplaced = known() ? unplacedFor(m) : "", un = document.getElementById("mundoUnplaced");
    if (un) un.hidden = !unplaced;
    text("mundoUnplaced", unplaced);
    const lista = document.getElementById("mundoLista");
    if (lista) lista.hidden = !m.places.length;
    put("mundoListaBody", listFor(m));
  });

  /* ---------------------------------------------------------------- zoom (so pelos botoes: a roda do mouse continua rolando a pagina) */
  V.zoomWorld = function (how) {
    if (how === "in") world.zoom = Math.min(8, world.zoom * 1.6);
    else if (how === "out") world.zoom = Math.max(1, world.zoom / 1.6);
    else world.zoom = 1;
    if (world.zoom <= 1.01) { world.zoom = 1; world.center = null; }
    V.drawWorld();
    V.renderMundo(V.last);
  };

  /* ---------------------------------------------------------------- mapa */
  const pinSize = n => Math.round(10 + Math.min(12, 2.6 * Math.sqrt(n)));

  /** O retangulo do mapa depende do tamanho da caixa: quando ela muda (janela, celular girado), desenha de novo. */
  let watched = null, watchTimer = 0, lastBox = "";
  function watchSize(box) {
    if (!window.ResizeObserver || watched === box) return;
    watched = box;
    new ResizeObserver(() => {
      const size = Math.round(box.clientWidth) + "x" + Math.round(box.clientHeight);
      if (size === lastBox) return;
      lastBox = size;
      clearTimeout(watchTimer);
      watchTimer = setTimeout(() => V.drawWorld(), 120);
    }).observe(box);
  }

  V.drawWorld = guard(function () {
    const kit = V.chartKit, m = V.lastWorld;
    if (V.ui.tv || !document.getElementById("mundoChart")) return;
    const chart = kit.ensure("mundoChart");
    if (!chart) { kit.setEmpty("mundoEmpty", "Biblioteca de gráficos indisponível. Os mesmos dados estão na lista abaixo."); return; }
    watchSize(document.getElementById("mundoChart"));
    if (!m || !m.places.length) {
      chart.clear();
      kit.setEmpty("mundoEmpty", known() ? "Nenhum destino do ping tem lugar no mapa." : "Sem dados do ping agora (carregando ou API indisponível). Isto não significa que os destinos estejam bem.");
      return;
    }
    loadWorld();
    if (world.status !== "ok") {
      chart.clear();
      kit.setEmpty("mundoEmpty", world.status === "error" ? "Não consegui carregar o contorno do mapa (" + world.error + "). Os mesmos dados estão na lista abaixo; nova tentativa em instantes." : "Carregando o mapa…");
      return;
    }
    kit.setEmpty("mundoEmpty", "");
    const p = kit.palette(), soft = getComputedStyle(document.documentElement).getPropertyValue("--soft").trim() || "#151a24";
    const width = chart.getWidth(), ring = Math.round(Math.min(78, Math.max(36, width * 0.06)));
    const byId = new Map(m.places.map(x => [x.id, x]));
    const point = x => ({ name: x.label, place: x.id, value: [x.lon, x.lat, x.counted] });
    const pins = m.places.filter(x => x.kind === "city").map(x => Object.assign(point(x), { itemStyle: { color: COLOR[x.state], borderColor: p.panel, borderWidth: 1.5 } }));
    const areas = m.places.filter(x => x.kind === "area").map(x => Object.assign(point(x), { itemStyle: { color: rgba(COLOR[x.state], 0.14), borderColor: COLOR[x.state], borderWidth: 2, borderType: "dashed" } }));
    const zoomed = world.zoom > 1;
    chart.setOption({
      backgroundColor: "transparent", animation: false,
      tooltip: Object.assign(kit.tooltipBase(), { triggerOn: "mousemove|click", confine: true, extraCssText: "border-radius:10px;max-width:min(24rem,92vw);white-space:normal", formatter: params => {
        const place = params && params.data && byId.get(params.data.place);
        return place ? V.worldTip(place, m) : "";
      } }),
      geo: Object.assign({ map: MAP_NAME, projection: MILLER, silent: true, roam: zoomed ? "move" : false, zoom: world.zoom, center: zoomed && world.center ? world.center : undefined,
        itemStyle: { areaColor: soft, borderColor: p.border, borderWidth: 0.7 } }, frame(width, chart.getHeight())),
      series: [
        { name: "Circulo", type: "scatter", coordinateSystem: "geo", z: 2, symbol: "circle", symbolSize: ring, data: areas, emphasis: { scale: 1.08 } },
        { name: "Lugares", type: "scatter", coordinateSystem: "geo", z: 3, symbol: "circle", symbolSize: value => pinSize(value[2]), data: pins, emphasis: { scale: 1.35 } }
      ]
    }, true);
    chart.off("georoam");
    chart.on("georoam", () => {
      const geo = (chart.getOption().geo || [])[0];
      if (!geo) return;
      if (Number.isFinite(geo.zoom) && geo.zoom >= 1) world.zoom = geo.zoom;
      if (Array.isArray(geo.center) && geo.center.length === 2 && geo.center.every(Number.isFinite)) world.center = geo.center.slice();
    });
  });
})();
