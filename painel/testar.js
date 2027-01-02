/* looking glass: ping ou rota de um endereco, medidos na hora por cada link. So aparece com looking_glass, na_tela: true. */
(function () {
  "use strict";
  const V = window.NOC, esc = V.esc, fmt = V.fmt;
  const $ = id => document.getElementById(id);
  const ligado = ((V.CFG.modulos || {}).testar);
  $("testPanel").hidden = !ligado;
  if (!ligado) return;

  let tipo = "ping", vez = 0;
  const TIPOS = [["ping", "Ping"], ["rota", "Rota"]];
  const marca = (texto, tom) => { $("testState").textContent = texto; $("testState").className = "state-tag" + (tom ? " " + tom : ""); };
  const ms = v => fmt(v, v >= 100 ? 0 : 1, " ms");
  const nome = l => '<span class="test-link" style="--accent:' + V.opColor(l.id) + '">' + V.logoChip(l.id) + "<strong>" + esc(V.opLabel(l.id)) + "</strong></span>";
  const espera = l => l.estado === "erro" ? '<span class="tag bad">' + esc(l.erro) + "</span>" : l.estado === "pronto" ? "" : '<span class="tag">Medindo...</span>';

  function abas() {
    V.put($("testTipo"), TIPOS.map(([id, t]) => '<button type="button" data-tipo="' + id + '" aria-pressed="' + (id === tipo) + '">' + t + "</button>").join(""));
  }

  function ping(r) {
    const titulos = ["Link", "Resposta", "Mais rápida", "Mais lenta", "Perda"];
    return '<div class="table-wrap"><table class="mtab"><thead><tr>' + titulos.map(t => "<th>" + t + "</th>").join("") + "</tr></thead><tbody>" + r.links.map(l => {
      const valores = l.estado !== "pronto" ? null : l.media == null ? ['<span class="tag bad">Não respondeu</span>', "—", "—", fmt(l.perda, 0, "%")] : ["<b>" + ms(l.media) + "</b>", ms(l.min), ms(l.max), fmt(l.perda, 0, "%")];
      return "<tr><td>" + nome(l) + "</td>" + (valores ? valores.map((v, i) => '<td data-l="' + titulos[i + 1] + '">' + v + "</td>").join("") : '<td colspan="4">' + espera(l) + "</td>") + "</tr>";
    }).join("") + "</tbody></table></div>";
  }

  function rota(r) {
    return '<div class="test-rotas">' + r.links.map(l => '<article class="tr-card" style="--accent:' + V.opColor(l.id) + '"><header>' + nome(l) + (l.estado === "pronto" ? '<span class="badge ' + (l.chegou ? "ok" : "warn") + '">' + (l.chegou ? ms(l.media) : "Não chegou") + "</span>" : "") + "</header>" +
      (l.estado !== "pronto" ? "<div>" + espera(l) + "</div>" : "<ol>" + l.saltos.map(s => {
        const quem = s.situacao === "mudo" ? "<em>não respondeu</em>" : s.situacao === "interno" ? "<em>rede interna</em>" : s.nome ? "<span>" + esc(s.nome) + "</span>" : s.destino ? "<em>o destino</em>" : "<em>roteador sem nome</em>";
        return "<li><i>" + s.n + "</i><span>" + quem + (s.cidade ? "<small>" + esc(s.cidade) + "</small>" : "") + "</span><b>" + (s.ms == null ? "—" : ms(s.ms)) + "</b></li>";
      }).join("") + "</ol>") + "</article>").join("") + "</div>";
  }

  async function pede(url, opcoes) {
    const resposta = await fetch(url, Object.assign({ cache: "no-store", credentials: "same-origin", signal: AbortSignal.timeout(20000) }, opcoes));
    const d = await resposta.json();
    if (!resposta.ok) throw new Error(d.erro || "");
    return d;
  }

  async function testar() {
    const alvo = $("testAlvo").value.trim(), qual = tipo, minha = ++vez;
    if (!alvo) { $("testAlvo").focus(); return; }
    marca("Medindo"); $("testBotao").disabled = true;
    V.put($("testCorpo"), '<p class="empty">' + (V.UM ? "Pedindo o teste..." : "Pedindo o teste a cada link...") + '</p>');
    try {
      const { id } = await pede("/api/testar", { method: "POST", headers: { "Content-Type": "application/json", "X-NOC": "testar" }, body: JSON.stringify({ tipo: qual, alvo }) });
      for (let n = 0; n < 80; n++) {
        await new Promise(f => setTimeout(f, 1500));
        const r = await pede("/api/testar?id=" + encodeURIComponent(id));
        if (minha !== vez) return;
        V.put($("testCorpo"), (qual === "ping" ? ping : rota)(r));
        if (r.pronto) {
          const falhas = r.links.filter(l => l.estado === "erro" || (qual === "ping" ? l.media == null : !l.chegou)).length;
          marca(V.UM ? (falhas ? "Sem resposta" : "Respondeu") : falhas ? falhas + " sem resposta" : "Todos responderam", falhas ? "warn" : "ok");
          return;
        }
      }
      throw new Error("");
    } catch (erro) {
      if (minha !== vez) return;
      const texto = erro.name === "Error" && erro.message ? erro.message : "não deu para fazer o teste agora";
      marca("Não testado", "warn");
      V.put($("testCorpo"), '<p class="empty">' + esc(texto.charAt(0).toUpperCase() + texto.slice(1)) + ".</p>");
    } finally {
      if (minha === vez) $("testBotao").disabled = false;
    }
  }

  abas();
  $("testTipo").addEventListener("click", e => { const b = e.target.closest("[data-tipo]"); if (b) { tipo = b.dataset.tipo; abas(); } });
  $("testForm").addEventListener("submit", e => { e.preventDefault(); testar(); });
})();
