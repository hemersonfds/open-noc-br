/* servicos do dia a dia: a grade por nome, sobre o ping dos destinos. */
(function () {
  "use strict";
  const V = window.NOC, C = V.C, esc = V.esc, fmt = V.fmt;

  const put = (id, html) => V.put(document.getElementById(id), html);
  const text = (id, value) => { const el = document.getElementById(id); if (el && el.textContent !== value) el.textContent = value; };
  const ms = v => (v === null || v === undefined ? "—" : fmt(v, v < 10 ? 1 : 0, " ms"));
  const STATE = { down: "Sem ping", slow: "Ping alto", loss: "Perda de pacotes", ok: "Normal", unknown: "Sem leitura", discarded: "Descartado" };
  const plural = (n, one, many) => n + " " + (n === 1 ? one : many);
  const offDays = since => Math.max(0, Math.floor((V.serverNow() - since) / 86400));
  const linkName = (id, label) => V.opLabel(id, label);
  const tagState = (id, label, tone) => { const el = document.getElementById(id); el.textContent = label; el.className = "state-tag" + (tone ? " " + tone : ""); };

  /* ---------------------------------------------------------------- servicos do dia a dia */
  function chipText(c) {
    if (c.state === "down") return "sem ping";
    if (c.state === "unknown") return "—";
    if (c.state === "loss") return c.loss === null || c.loss === undefined ? "perda" : fmt(c.loss, 0, "%");
    return ms(c.ms);
  }

  function chipTitle(c, service) {
    const parts = [linkName(c.linkId, c.linkLabel) + " · " + service + ": " + STATE[c.state]];
    if (c.missing) parts.push("este link não devolveu o destino");
    else if (c.state === "ok" || c.state === "slow") parts.push(ms(c.ms));
    else if (c.state === "loss" && c.loss !== null && c.loss !== undefined) parts.push("perda " + fmt(c.loss, 0, "%"));
    if (!c.missing && c.state !== "unknown") parts.push(c.base === null || c.base === undefined ? "sem referência do ping normal" : "normal " + ms(c.base));
    return parts.join(" · ");
  }

  const chip = (c, service) => '<span class="svc-chip st-' + c.state + '" style="--link:' + V.opColor(c.linkId) + '" title="' + esc(chipTitle(c, service)) + '">' + esc(chipText(c)) + "</span>";

  /** Frase e cor do cartao do servico. Servico lido so em parte dos links nao ganha o verde: nao se sabe o resto. */
  function verdict(s) {
    if (s.discarded) return { tone: "", text: "Descartado" };
    if (s.state === "unknown") return { tone: "", text: "Sem leitura" };
    if (V.UM) return s.bad ? { tone: s.state === "down" ? "bad" : "warn", text: { down: "Sem ping", slow: "Ping alto", loss: "Perda de pacotes" }[s.state] } : { tone: "ok", text: "Normal" };
    if (s.bad) return { tone: s.state === "down" ? "bad" : "warn", text: s.bad === 1 ? "1 link com problema" : s.bad + " links com problema" };
    if (s.known === s.total) return { tone: "ok", text: "Normal nos " + s.total + " links" };
    return { tone: "", text: "Normal em " + s.known + " de " + s.total };
  }

  /** Destino sem ping em nenhum link ha mais de C.ICMP_DISCARD_DAYS dias: cartao cinza, sem marcas vermelhas, fora da contagem. Continua clicavel (comparativo do destino). */
  function discardedTile(s) {
    const days = offDays(s.since);
    return '<button type="button" class="svc discarded" data-act="svc-pick" data-name="' + esc(s.key) + '" title="' + esc("Descartado: sem ping em nenhum link há " + plural(days, "dia", "dias") + ". Fora da contagem de problemas; volta a contar assim que responder.") + '">' +
      '<span class="svc-top"><strong>' + esc(s.label) + '</strong><span class="badge">Descartado</span></span>' +
      '<small class="svc-off">Sem ping há ' + esc(plural(days, "dia", "dias")) + "</small></button>";
  }

  function tile(s) {
    if (s.discarded) return discardedTile(s);
    const v = verdict(s);
    const inner = '<span class="svc-top"><strong>' + esc(s.label) + '</strong><span class="badge ' + v.tone + '">' + esc(v.text) + "</span></span>" +
      (s.known ? '<span class="svc-chips">' + s.cells.map(c => chip(c, s.label)).join("") + "</span>" : '<small class="svc-best">Nenhum link devolveu este destino.</small>') +
      (s.best && s.known > 1 ? '<small class="svc-best" title="' + esc("Mais rápido agora: " + linkName(s.best.linkId, s.best.linkLabel) + ", " + ms(s.best.ms)) + '"><i class="dot svc-best-dot" style="--c:' + V.opColor(s.best.linkId) +
             '"></i><span class="svc-best-label">Mais rápido agora: ' + esc(linkName(s.best.linkId, s.best.linkLabel)) + ', </span><span class="svc-best-ms">' + esc(ms(s.best.ms)) + "</span></small>" : "");
    return s.known
      ? '<button type="button" class="svc ' + v.tone + '" data-act="svc-pick" data-name="' + esc(s.key) + '" title="' + esc(V.UM ? "Ver o histórico de " + s.label : "Comparar " + s.label + " nos links") + '">' + inner + "</button>"
      : '<div class="svc idle">' + inner + "</div>";
  }

  /** Linha do melhor link da categoria: o vencedor e o ping normal de cada link, do menor para o maior. Sem historico (sem ping normal) ou com menos de 2 links comparaveis, nao ha linha. */
  function categoryLine(cat, span) {
    if (!cat || !cat.best || !span) return "";
    const when = span === 1 ? "na última hora" : "nas últimas " + span + " h";
    const how = "Mediana do ping normal (" + when + ") de " + plural(cat.common, "serviço", "serviços") + " desta categoria que todos estes links leem" +
      (cat.out.length ? ". Fora da comparação, por ler menos da metade dos serviços: " + cat.out.map(l => linkName(l.linkId, l.linkLabel)).join(", ") : "") + ".";
    return '<p class="svc-cat" title="' + esc(how) + '"><span class="svc-cat-best"><i class="dot" style="--c:' + V.opColor(cat.best.linkId) + '"></i>Melhor ' + esc(when) + ": <b>" +
      esc(linkName(cat.best.linkId, cat.best.linkLabel)) + "</b>, " + esc(ms(cat.best.ms)) + '</span><span class="svc-cat-rank">' +
      cat.ranking.slice(1).map(r => '<span style="--c:' + V.opColor(r.linkId) + '">' + esc(linkName(r.linkId, r.linkLabel)) + " " + esc(ms(r.ms)) + "</span>").join("") + "</span></p>";
  }

  V.renderServices = function (d) {
    const data = V.store.icmp.data, known = Boolean(data && Array.isArray(data.links) && data.links.length);
    const sv = C.icmpServices(known ? d.icmp : null), c = sv.counts;
    if (!known) {
      tagState("svcState", "Sem dados", "warn");
      put("svcGrid", '<p class="empty">Sem dados do ping agora (carregando ou API indisponível). Isto não significa que os serviços estejam bem.</p>');
      text("svcNote", "");
      return;
    }
    const worstBad = sv.groups.some(g => g.services.some(s => s.state === "down"));
    const off = c.discarded ? " · " + plural(c.discarded, "descartado", "descartados") : "";
    if (c.bad) tagState("svcState", (c.bad === 1 ? "1 com problema" : c.bad + " com problema") + off, worstBad ? "bad" : "warn");
    else if (c.unknown) tagState("svcState", "Normais, " + c.unknown + " sem leitura" + off, "warn");
    else tagState("svcState", "Tudo normal" + off, "ok");
    const legend = '<p class="legend-line svc-legend" aria-hidden="true">' + (V.UM ? [] : sv.links).map(l => '<span><i class="dot" style="--c:' + V.opColor(l.id) + '"></i>' + esc(linkName(l.id, l.label)) + "</span>").join("") +
      "<small>" + (V.UM ? "Um percentual é perda de pacotes. Toque num serviço para ver o histórico dele." : "Cada marca é um link, nesta ordem (um percentual é perda de pacotes). Toque num serviço para comparar o ping dele nos " + sv.links.length + " links.") + "</small>" +
      '<small class="svc-key">Verde: normal. Laranja: perda de pacotes. Amarelo: ping alto. Vermelho com ×: sem ping. Vazio: sem leitura.' + (c.discarded ? ' Cinza tracejado: descartado (sem ping em nenhum link há mais de ' + V.C.ICMP_DISCARD_DAYS + ' dias).' : '') + '</small></p>';
    const cats = C.serviceCategoryBest(sv), span = d.icmp && d.icmp.from && d.icmp.to ? Math.max(1, Math.round((d.icmp.to - d.icmp.from) / 3600)) : 0;
    put("svcGrid", legend + sv.groups.map((g, i) => '<section class="svc-group" aria-label="' + esc(g.label) + '"><h4>' + esc(g.label) +
      (g.bad ? '<span class="badge warn">' + g.bad + " com problema</span>" : "") + "</h4>" + categoryLine(cats[i], span) + '<div class="svc-grid">' + g.services.map(tile).join("") + "</div></section>").join(""));
    text("svcNote", "Cada quadro usa a mesma regra do mapa de ping logo abaixo: sem ping, perda acima de 20% e ping alto contra o normal do próprio destino. Serviço que o Zabbix não devolve" + (V.UM ? "" : " para um link") + " aparece como sem leitura, nunca como normal." +
      (c.discarded ? " Serviço descartado = sem ping em nenhum link há mais de " + V.C.ICMP_DISCARD_DAYS + " dias (pelo histórico do Zabbix): não entra na contagem de problemas e volta a contar assim que responder." : ""));
  };

  /* ---------------------------------------------------------------- acao: tocar num servico leva ao comparativo daquele destino */
  V.pickService = function (name) {
    V.ui.icmpDest = name;
    V.render();
    const select = document.getElementById("icmpDest"), panel = select && select.closest(".panel");
    if (panel) panel.scrollIntoView({ block: "center", behavior: window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  };
})();
