/* pagina da auditoria: le /api/auditoria e desenha um bloco por link. */
(function () {
  "use strict";
  const CFG = window.NOC_CONFIG || {}, $ = id => document.getElementById(id);
  const esc = v => String(v ?? "").replace(/[&<>"']/g, x => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[x]));
  const n = (v, casas = 1) => (v === null || v === undefined ? "—" : v.toLocaleString("pt-BR", { maximumFractionDigits: casas }));
  const quando = s => (s ? new Date(s * 1000).toLocaleString("pt-BR", { timeZone: CFG.fuso, day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "—");
  const COR = Object.fromEntries((CFG.links || []).map(l => [l.id, l.cor]));
  const TEC = { fibra: "Fibra", cabo: "Cabo", radio: "Rádio", movel: "Internet móvel", satelite: "Satélite", outra: "" };
  const SITUACAO = { cumpre: ["Cumpre", "ok"], nao_cumpre: ["Não cumpre", "bad"], sem_dados: ["Sem dados", ""], sem_meta: ["Sem meta", ""] };
  const SEM_NOTA = {
    sem_plano: "Velocidade sem meta: o noc.yaml não diz quanto foi contratado.",
    desligada: "Velocidade sem meta: este link está com avaliar_velocidade desligado no noc.yaml.",
    longe: "Velocidade sem meta: o servidor do teste está a mais de 40 ms, e a essa distância o teste mede o caminho, não o link."
  };
  const HORAS = { "12h": 12, "24h": 24, "7d": 168 };
  const estado = { dado: null, janela: "24h", filtro: "horario" };

  try { const t = localStorage.getItem("noc-tema"); if (["soft", "dark", "oled"].includes(t)) document.documentElement.dataset.theme = t; } catch (e) { /* modo privado */ }
  document.querySelectorAll("[data-nome]").forEach(el => { el.textContent = CFG.nome || "NOC"; });
  $("demoAviso").hidden = !CFG.demo;
  if ((CFG.links || []).length === 1) {
    document.title = "Auditoria do link";
    document.querySelectorAll("[data-um]").forEach(el => { el.textContent = el.dataset.um; });
  }

  const selo = s => '<span class="state-tag ' + SITUACAO[s][1] + '">' + SITUACAO[s][0] + "</span>";
  const linha = (nome, sub, meta, resultado, medicoes, situacao) => "<tr><td><strong>" + nome + "</strong><small>" + sub + '</small></td><td data-l="Meta"><div>' + meta + '</div></td><td data-l="Resultado"><div>' + resultado +
    '</div></td><td class="num" data-l="Medições">' + n(medicoes, 0) + '</td><td data-l="Situação"><div>' + selo(situacao) + "</div></td></tr>";
  function velocidade(nome, v, m) {
    const de = pct => (v.contratada_mbps ? "<small>" + n(v.contratada_mbps * pct / 100, 0) + " Mbps</small>" : "");
    return linha(nome + ": cada teste", "velocidade instantânea", m.instantanea_pct + "% do contratado, em " + m.medicoes_pct + "% dos testes" + de(m.instantanea_pct),
      (v.instantanea_pct === null ? "—" : n(v.instantanea_pct) + "% dos testes") + "<small>de " + n(v.minimo_mbps) + " a " + n(v.maximo_mbps) + " Mbps</small>", v.testes, v.instantanea) +
      linha(nome + ": média", "de todos os testes", m.media_pct + "% do contratado" + de(m.media_pct), n(v.media_mbps) + " Mbps" + (v.media_pct === null ? "" : "<small>" + n(v.media_pct) + "% do contratado</small>"), v.testes, v.media);
  }
  const limite = (nome, sub, x, un, m) => linha(nome, sub, "até " + n(x.limite, 0) + un + " em " + m.medicoes_pct + "% das medições",
    (x.dentro_pct === null ? "—" : n(x.dentro_pct) + "% dentro") + "<small>mediana " + n(x.mediana) + un + "; 95% até " + n(x.p95) + un + "; pior " + n(x.pior) + un + "</small>", x.medicoes, x.situacao);

  function situacoes(j) { return [j.download.instantanea, j.download.media, j.upload.instantanea, j.upload.media, j.latencia.situacao, j.jitter.situacao, j.perda.situacao, j.no_ar.situacao].filter(s => s === "cumpre" || s === "nao_cumpre"); }

  function desenhar() {
    const d = estado.dado, m = d.metas;
    $("gerado").textContent = "Calculado em " + quando(d.generated_at);
    $("resumo").innerHTML = d.links.map(l => {
      const s = situacoes(l.janelas[estado.janela][estado.filtro]), ok = s.filter(x => x === "cumpre").length;
      return '<a class="panel" href="#link-' + esc(l.id) + '" style="--c:' + COR[l.id] + '"><span>' + esc(l.nome) + "</span><strong>" + (s.length ? ok + " de " + s.length : "—") + "</strong><small>" + (s.length ? "metas cumpridas" : "sem dados") + "</small></a>";
    }).join("");
    $("links").innerHTML = d.links.map(l => {
      const j = l.janelas[estado.janela][estado.filtro], a = j.no_ar, desde = d.generated_at - HORAS[estado.janela] * 3600;
      const avisos = (l.sem_nota ? [SEM_NOTA[l.sem_nota]] : []).concat(
        l.movel ? ["Internet móvel: estas metas são de banda larga fixa e aqui servem só de referência."] : [], l.satelite ? ["Satélite: a meta de resposta é de até " + m.latencia_satelite_ms + " ms."] : [],
        l.pausas.filter(p => p.fim >= desde).map(p => "Fora da conta: manutenção de " + quando(p.inicio) + (p.aberta ? ", ainda aberta." : " a " + quando(p.fim) + ".")));
      return '<section class="panel op" id="link-' + esc(l.id) + '" style="--c:' + COR[l.id] + '"><div class="op-head"><h2>' + esc(l.nome) + "</h2><span>" +
        [TEC[l.tecnologia], l.contratado ? "contratado " + n(l.contratado.download, 0) + "/" + n(l.contratado.upload, 0) + " Mbps" : "", "último teste de velocidade: " + quando(l.ultimo_teste)].filter(Boolean).join("</span><span>") + "</span></div>" +
        avisos.map(x => '<p class="aviso">' + esc(x) + "</p>").join("") +
        '<div class="table-wrap"><table><thead><tr><th>Indicador</th><th>Meta</th><th>Resultado</th><th>Medições</th><th>Situação</th></tr></thead><tbody>' +
        velocidade("Download", j.download, m) + velocidade("Upload", j.upload, m) +
        limite("Resposta", "ida e volta até a referência", j.latencia, " ms", m) + limite("Variação da resposta", "jitter do teste de velocidade", j.jitter, " ms", m) + limite("Perda de pacotes", "no ping contínuo", j.perda, "%", m) +
        linha("No ar", "alguma referência respondeu", m.no_ar_pct + "% do tempo", (a.pct === null ? "—" : n(a.pct, 2) + "%") + "<small>quedas: " + a.quedas + "; minutos fora: " + n(a.minutos_fora, 0) + (a.minutos_descontados ? "; minutos de manutenção: " + n(a.minutos_descontados, 0) : "") + "</small>", a.medicoes, a.situacao) +
        "</tbody></table></div></section>";
    }).join("");
  }

  async function carregar() {
    $("atualizar").disabled = true;
    try {
      const r = await fetch("/api/auditoria", { cache: "no-store", signal: AbortSignal.timeout(90000) });
      if (!r.ok) throw new Error("HTTP " + r.status);
      estado.dado = await r.json();
      desenhar();
    } catch (e) {
      console.error(e);
      if (estado.dado) $("gerado").textContent = "Não consegui atualizar agora. Os números são de " + quando(estado.dado.generated_at);
      else $("links").innerHTML = '<p class="empty">Não consegui ler os dados agora. Tente de novo em instantes.</p>';
    }
    $("atualizar").disabled = false;
  }
  const escolha = (id, campo) => $(id).addEventListener("click", ev => {
    const b = ev.target.closest("button");
    if (!b) return;
    estado[campo] = b.dataset.v;
    $(id).querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", String(x === b)));
    if (estado.dado) desenhar();
  });
  escolha("janelas", "janela"); escolha("filtros", "filtro");
  $("atualizar").addEventListener("click", carregar);
  $("idioma").addEventListener("click", () => window.NOC_IDIOMA.trocar());
  $("imprimir").addEventListener("click", () => window.print());
  carregar();
})();
