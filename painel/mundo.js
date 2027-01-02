/* o card do mapa na secao do ping, com duas abas: o mundo e o pais de onde se mede. O desenho mora em mapa.js; aqui ficam o encaixe na
   pagina, o selo do card e o aviso de destino sem lugar. O contorno dos paises (mundo.json, Natural Earth, ver TERCEIROS.md) so e buscado
   quando ha ping para mostrar; se faltar, as listas de tempos continuam. */
(function () {
  "use strict";
  const V = window.NOC, C = V.C, esc = V.esc;
  const LINKS = (V.CFG.links || []).map(l => ({ id: l.id, nome: l.nome })), LUGARES = V.CFG.lugares || {}, ORIGEM = V.CFG.origem;
  const PAIS = LUGARES[ORIGEM] ? LUGARES[ORIGEM].label.split(", ").pop() : "";
  const ABAS = { mundo: ["Mundo", "Caminhos do mundo"], casa: [PAIS, V.UM ? "Tempo até cada destino" : "Quem chega primeiro"] };
  const SEM = "Sem dados do ping agora (carregando ou API indisponível). Isto não significa que os destinos estejam bem.";
  const CONTORNO = "/mundo.json" + ((document.currentScript.src.match(/\?.*/) || [""])[0]);
  const $ = id => document.getElementById(id);
  const text = (id, value) => { const el = $(id); if (el && el.textContent !== value) el.textContent = value; };
  const plural = (n, one, many) => n + " " + (n === 1 ? one : many);
  const known = () => { const d = V.store.icmp.data; return Boolean(d && Array.isArray(d.links) && d.links.length); };
  let mapa = null, aba = "mundo";

  /** O ping de agora por destino, na ordem de LINKS. Sem ping vira null (nunca 0); destino descartado, sem ping ha dias, nao entra. */
  function leituras() {
    const ov = V.last && V.last.icmp;
    if (!known() || !ov) return null;
    const por = new Map();
    for (const l of ov.links) {
      const i = LINKS.findIndex(x => x.id === l.id);
      if (i < 0) continue;
      for (const e of l.entries) {
        if (e.discarded) continue;
        if (!por.has(e.name)) por.set(e.name, { n: e.name, v: LINKS.map(() => null), lugar: (V.CFG.destinos || {})[e.name] || "" });
        por.get(e.name).v[i] = e.state === "down" || !(e.ms > 0) ? null : e.ms;
      }
    }
    return [...por.values()];
  }

  /** Se o mapa quebrar, o resto do painel continua. */
  const guard = fn => function () {
    try { return fn.apply(this, arguments); } catch (error) {
      console.error(error);
      const tag = $("mundoState");
      if (tag) { tag.textContent = "Erro ao desenhar"; tag.className = "state-tag bad"; }
    }
  };

  function tagFor(m) {
    if (!known() || !m.places.length) return ["Sem dados", "state-tag warn"];
    const bad = m.places.filter(p => p.state === "down" || p.state === "slow" || p.state === "loss"), total = m.places.reduce((n, p) => n + p.counted, 0);
    return [(bad.length ? plural(bad.length, "lugar com problema", "lugares com problema") : "Tudo normal") + " · " + plural(total, "destino", "destinos"),
      "state-tag " + (bad.some(p => p.state === "down") ? "bad" : bad.length ? "warn" : "ok")];
  }

  V.renderMundo = guard(function (d) {
    const m = V.lastWorld = C.worldModel(d.icmp, V.icmpAnalysis()), [label, cls] = tagFor(m), tag = $("mundoState");
    tag.textContent = label; tag.className = cls;
    text("mundoTitulo", ABAS[aba][1]);
    V.put($("mundoAbas"), Object.keys(ABAS).map(a => '<button type="button" data-act="mundo-aba" data-aba="' + a + '" aria-pressed="' + (aba === a) + '">' + esc(ABAS[a][0]) + "</button>").join(""));
    const fora = known() ? m.unplaced.map(u => u.name) : [];
    $("mundoUnplaced").hidden = !fora.length;
    text("mundoUnplaced", fora.length ? "Sem lugar no noc.yaml, por isso fora do mapa: " + fora.join(", ") + "." : "");
  });

  /** Chamado quando chega ping ou rota nova, a aba muda ou a tela sai do modo TV (la o card nao aparece). */
  V.drawWorld = guard(function () {
    const raiz = $("mundoCorpo");
    if (V.ui.tv || !raiz || !LUGARES[ORIGEM]) return;
    if (!mapa) {
      if (!known()) { raiz.innerHTML = '<p class="mw0">' + SEM + "</p>"; return; }
      const painel = $("mundoPanel");
      LINKS.forEach(l => painel.style.setProperty("--lk-" + l.id, V.opColor(l.id)));
      painel.style.setProperty("--n", LINKS.length);
      painel.classList.toggle("largo", LINKS.length > 5);
      mapa = V.mapa = window.NOC_MAPA.criar({ raiz, links: LINKS, lugares: LUGARES, origem: ORIGEM, fuso: V.FUSO, leituras, rotas: () => V.store.routes.data, contorno: CONTORNO, semDados: SEM });
    }
    if (mapa.estado.aba !== aba) mapa.abrir(aba); else mapa.atualizar();
  });

  V.setMundoAba = function (qual) { if (!ABAS[qual]) return; aba = qual; V.renderMundo(V.last); V.drawWorld(); };
})();
