/* modulos opcionais: trafego e volume por link, sinal das conexoes, tempo, mapa da rede local, roteador, Proxmox, nobreak, AdGuard e sensores do Home Assistant.
   Cada quadro so aparece se o bloco dele estiver no noc.yaml. O mapa se desenha sozinho a partir de quem liga em quem. */
(function () {
  "use strict";
  const V = window.NOC, C = V.C, esc = V.esc, fmt = V.fmt;
  const $ = id => document.getElementById(id);
  const put = (id, html) => V.put($(id), html);
  const marca = (id, texto, tom) => { $(id).textContent = texto; $(id).className = "state-tag" + (tom ? " " + tom : ""); };
  const tem = V.CFG.modulos || {};
  const ESTADO = { ok: ["No ar", "ok"], atencao: ["Perdendo pacotes", "warn"], fora: ["Não responde", "bad"], sem_leitura: ["Sem leitura", ""], sem_ping: ["Sem ping", ""] };

  $("trafficPanel").hidden = !tem.trafego;
  $("sigPanel").hidden = !tem.sinais;
  $("wxPanel").hidden = !tem.clima;
  $("rede").hidden = !tem.rede;
  document.querySelectorAll('[data-go="rede"]').forEach(b => { b.hidden = !tem.rede; });

  function escala(v, passos, casas) {
    const n = V.num(v);
    if (n === null) return "—";
    let i = 0, x = n;
    while (x >= 1000 && i < passos.length - 1) { x /= 1000; i++; }
    return fmt(x, i === 0 ? 0 : x >= 100 ? 0 : casas, " " + passos[i]);
  }
  const taxa = v => escala(v, ["bps", "kbps", "Mbps", "Gbps"], 1);
  const volume = v => escala(v, ["B", "kB", "MB", "GB", "TB"], 1);
  const giga = v => fmt(v / 2 ** 30, v >= 2 ** 33 ? 0 : 1);
  const barra = (pct, aviso, ruim) => '<div class="bar lvl-' + (pct >= ruim ? "bad" : pct >= aviso ? "warn" : "great") + '"><i style="width:' + Math.max(0, Math.min(100, pct)).toFixed(0) + '%"></i></div>';
  const medida = (nome, valor, extra) => '<div class="metric"><span>' + nome + "</span><b>" + valor + "</b>" + (extra ? "<small>" + extra + "</small>" : "") + "</div>";
  const serie = pontos => (pontos || []).map(([clock, value]) => ({ clock, value }));
  const tabela = (titulos, linhas) => '<table class="mtab"><thead><tr>' + titulos.map(t => "<th>" + t + "</th>").join("") + "</tr></thead><tbody>" +
    linhas.map(l => "<tr>" + l.map((c, i) => '<td data-l="' + titulos[i] + '">' + c + "</td>").join("") + "</tr>").join("") + "</tbody></table>";

  /* ---------------------------------------------------------------- trafego e volume por link */
  V.renderTraffic = function () {
    if (!tem.trafego) return;
    const r = V.store.traffic.data;
    if (!r) { marca("trafficState", "Sem dados", "warn"); put("trafficCards", '<p class="empty">Sem dados do tráfego agora.</p>'); return; }
    const soma = (lado, campo) => { const v = r.links.map(l => V.num(l[lado][campo])).filter(x => x !== null); return v.length ? v.reduce((a, b) => a + b, 0) : null; };
    const lidos = r.links.filter(l => V.num(l.download.agora_bps) !== null).length;
    marca("trafficState", V.UM && lidos ? "Medido" : lidos === r.links.length ? "Todos medidos" : lidos + " de " + r.links.length + " medidos", lidos === r.links.length ? "ok" : "warn");
    const total = l => (V.num(l.download.mes) || 0) + (V.num(l.upload.mes) || 0), maior = Math.max(1, ...r.links.map(total));
    put("trafficTotal", [["Download agora", taxa(soma("download", "agora_bps"))], ["Upload agora", taxa(soma("upload", "agora_bps"))], ["Baixado no mês", volume(soma("download", "mes"))], ["Enviado no mês", volume(soma("upload", "mes"))]].map(([n, v]) => medida(n, v)).join(""));
    put("trafficCards", r.links.map(l => {
      const d = serie(l.download.hora), u = serie(l.upload.hora), teto = Math.max(1, ...d.concat(u).map(p => p.value)), op = { min: 0, max: teto, gapSeconds: 400, smooth: true };
      const desenho = d.length > 1 ? '<svg class="spark alta" viewBox="0 0 140 44" preserveAspectRatio="none" role="img" aria-label="Tráfego da última hora"><path class="area" d="' + C.sparkArea(d, 140, 44, op) + '"/><path d="' + C.sparkPath(d, 140, 44, op) + '"/><path class="up" d="' + C.sparkPath(u, 140, 44, op) + '"/></svg>' : '<span class="spark-none">sem histórico ainda</span>';
      const lado = (seta, nome, x) => '<div class="tr-lado"><span><em aria-hidden="true">' + seta + "</em> " + nome + "</span><b>" + taxa(x.agora_bps) + "</b>" + (x.contratado_mbps ? "<small>" + fmt((V.num(x.agora_bps) || 0) / x.contratado_mbps / 1e4, 0, "% do contratado") + "</small>" : "") + "</div>";
      return '<article class="tr-card" style="--accent:' + V.opColor(l.id) + '"><header>' + V.logoChip(l.id) + "<strong>" + esc(V.opLabel(l.id)) + "</strong>" + (l.ligada === false ? '<span class="badge bad">Sem ligação</span>' : "") + "</header>" +
        '<div class="tr-agora">' + lado("↓", "Download", l.download) + lado("↑", "Upload", l.upload) + "</div>" + desenho +
        '<div class="tr-vol"><span>Hoje</span><b>' + volume(l.download.hoje === null && l.upload.hoje === null ? null : (l.download.hoje || 0) + (l.upload.hoje || 0)) + "</b><span>No mês</span><b>" + volume(l.download.mes === null && l.upload.mes === null ? null : total(l)) + '</b><div class="bar lvl-ref"><i style="width:' + (total(l) / maior * 100).toFixed(1) + '%"></i></div></div>' +
        (l.desde ? "<small>medido desde " + new Date(l.desde * 1000).toLocaleDateString("pt-BR", { timeZone: V.FUSO, day: "2-digit", month: "2-digit" }) + "</small>" : "") + "</article>";
    }).join(""));
  };

  /* ---------------------------------------------------------------- sinal das conexoes e tempo */
  const NOTA = { ok: ["Bom", "ok"], atencao: ["Atenção", "warn"], ruim: ["Fora do normal", "bad"], sem_leitura: ["Sem leitura", ""] };
  const MEDIDAS = {
    fibra: { rx: "Recebido", tx: "Enviado" },
    cabo: { rx: "Recebido", snr: "SNR", tx: "Enviado", canais: "Canais ↓", canais_tx: "Canais ↑", erros: "Erros, 24 h" },
    movel: { rsrp: "RSRP", rsrq: "RSRQ", sinr: "SINR", rsrp_4g: "RSRP", rsrq_4g: "RSRQ", sinr_4g: "SINR", temperatura: "Modem", ligado: "Ligado há" },
    satelite: { ping: "Resposta", perda: "Perda", obstrucao: "Obstruído", ligado: "Ligada há" }
  };
  const AJUDA = { cabo: "No cabo, o recebido é a média dos canais, o SNR (sinal sobre ruído) é o do pior canal e o enviado, o do mais forte.", movel: "No celular, RSRP é a força do sinal, RSRQ a qualidade e SINR o quanto ele passa do ruído." };
  const DIA = { rx: "sinal recebido", snr: "sinal-ruído", rsrp: "força do 5G", rsrp_4g: "força do 4G", ping: "resposta", obstrucao: "céu obstruído" };
  function sinal(s) {
    const nomes = MEDIDAS[s.tipo], t = s.textos;
    const valor = m => m.id === "ligado" ? C.formatDuration(m.valor) : fmt(m.valor, m.unidade === "" || m.unidade === "°C" ? 0 : m.id === "obstrucao" ? 2 : 1, m.unidade === "%" ? "%" : m.unidade ? " " + m.unidade : "");
    const quadro = ms => ms.length ? '<div class="metrics">' + ms.map(m => medida((m.nota ? '<i class="sig-nota ' + m.nota + '" title="' + NOTA[m.nota][0] + '"></i>' : "") + nomes[m.id], valor(m))).join("") + "</div>" : "";
    const de4g = m => /_4g$/.test(m.id), so = f => s.medidas.filter(f);
    const corpo = s.tipo !== "movel" ? quadro(s.medidas) : (so(m => /^(rsrp|rsrq|sinr)$/.test(m.id)).length ? "<h4>5G" + (t.banda ? " · " + esc(t.banda) : "") + "</h4>" + quadro(so(m => /^(rsrp|rsrq|sinr)$/.test(m.id))) : "") +
      (so(de4g).length ? "<h4>4G" + (t.banda_4g ? " · " + esc(t.banda_4g) : "") + "</h4>" + quadro(so(de4g)) : "") + quadro(so(m => m.id === "temperatura" || m.id === "ligado"));
    const estado = (t.estado ? '<span class="tag ' + (t.estado === "Conectada" ? "ok" : "bad") + '">' + esc(t.estado) + "</span> " : "") + (t.avisos && t.avisos !== "nenhum" ? t.avisos.split(", ").map(a => '<span class="tag warn">' + esc(a) + "</span>").join(" ") : "");
    /* um desenho so: o da primeira medida que tem historia */
    const k = Object.keys(s.dia).find(x => s.dia[x].length > 1), p = k ? C.sparkPath(serie(s.dia[k]), 140, 34, { gapSeconds: 3600, smooth: true }) : "";
    return '<article class="tr-card sig-card" style="--accent:' + V.opColor(s.id) + '"><header>' + V.logoChip(s.id) + "<strong>" + esc(V.opLabel(s.id)) + '</strong><span class="badge ' + NOTA[s.estado][1] + '">' + NOTA[s.estado][0] + "</span></header>" +
      (estado ? "<div>" + estado + "</div>" : "") + (s.estado === "sem_leitura" ? '<p class="empty">' + esc(s.motivo) + "</p>" : corpo) +
      (p ? '<div><svg class="spark" viewBox="0 0 140 34" preserveAspectRatio="none" role="img" aria-label="Últimas 24 horas"><path d="' + p + '"/></svg><small>' + DIA[k] + ", 24 h</small></div>" : "") + "</article>";
  }

  function tempo(x) {
    $("wxName").textContent = x.nome;
    if (!x.em_dia) { marca("wxState", x.lido_em ? "Sem resposta" : "Sem dados", "warn"); put("wxBody", '<p class="empty">O serviço do tempo ainda não respondeu.</p>'); return; }
    marca("wxState", x.texto, x.codigo >= 95 || x.codigo === 82 || x.codigo === 65 ? "warn" : "");
    const maior = Math.max(1, ...x.proximas.map(h => h[2] || 0));
    put("wxBody", '<div class="metrics">' + [["Temperatura", fmt(x.temperatura, 0, " °C"), "sensação de " + fmt(x.sensacao, 0, " °C")], ["Mínima e máxima", fmt(x.minima, 0) + " / " + fmt(x.maxima, 0, " °C")], ["Umidade", fmt(x.umidade, 0, "%")],
      ["Chuva hoje", fmt(x.chuva_do_dia, 1, " mm"), "previsão do dia"], ["Vento", fmt(x.vento, 0, " km/h"), "rajadas de " + fmt(x.rajada, 0, " km/h")]].map(t => medida(t[0], t[1], t[2])).join("") + "</div>" +
      '<div class="wx-horas" role="img" aria-label="Temperatura e chuva nas próximas 24 horas">' + x.proximas.map(h => "<div><b>" + fmt(h[1], 0, "°") + '</b><i style="height:' + ((h[2] || 0) / maior * 2).toFixed(2) + 'rem" title="' + fmt(h[2], 1, " mm") + '"></i>' + (h[2] ? fmt(h[2], 1) + "<br>" : "") + h[0].slice(0, 2) + "h</div>").join("") + "</div>");
  }

  V.renderSignals = function () {
    if (!tem.sinais && !tem.clima) return;
    const r = V.store.signals.data;
    if (!r) {
      const erro = V.store.signals.error;
      if (tem.sinais) marca("sigState", erro ? "Sem dados" : "Consultando", erro ? "warn" : "");
      if (tem.clima) marca("wxState", erro ? "Sem dados" : "Consultando", erro ? "warn" : "");
      return;
    }
    if (tem.sinais) {
      const conta = e => r.links.filter(s => s.estado === e).length, ruins = conta("ruim"), mudos = conta("sem_leitura"), atentos = conta("atencao");
      marca("sigState", ruins ? ruins + " fora do normal" : mudos ? mudos + " sem leitura" : atentos ? atentos + " pedindo atenção" : "Tudo bom", ruins ? "bad" : mudos || atentos ? "warn" : "ok");
      put("sigCards", r.links.map(sinal).join(""));
      put("sigAjuda", Object.keys(AJUDA).filter(t => r.links.some(s => s.tipo === t)).map(t => "<span>" + AJUDA[t] + "</span>").join(" "));
    }
    if (tem.clima) tempo(r.clima);
  };

  /* ---------------------------------------------------------------- mapa: da internet (esquerda) para os aparelhos (direita) */
  function arvore(r, d) {
    const nos = [], fios = [], porPai = {};
    for (const a of r.aparelhos) (porPai[a.liga_em] = porPai[a.liga_em] || []).push(a);
    const portas = r.roteador ? r.roteador.portas : [];
    const links = Object.keys(V.OPS).filter(id => porPai[id] || portas.some(p => p.link === id));
    const temModem = links.some(id => porPai[id]), colRaiz = links.length ? (temModem ? 2 : 1) : 0;
    let linha = 0, fundo = colRaiz;
    /* cada folha ocupa uma linha; quem tem filhos fica no meio deles. A volta foi barrada na configuracao. */
    const desce = (a, col) => {
      fundo = Math.max(fundo, col);
      const no = { col, a, y: 0, filhos: (porPai[a.id] || []).map(f => desce(f, col + 1)) };
      no.y = no.filhos.length ? (no.filhos[0].y + no.filhos[no.filhos.length - 1].y) / 2 : linha++;
      no.filhos.forEach(f => fios.push([no, f]));
      nos.push(no);
      return no;
    };
    const raizes = [], modens = {};
    if (r.roteador) raizes.push(desce(Object.assign({ id: "roteador", tipo: "roteador" }, r.roteador), colRaiz));
    for (const id of links) for (const m of porPai[id] || []) modens[id] = { a: m, filhos: (porPai[m.id] || []).map(f => { const n = desce(f, colRaiz); raizes.push(n); return n; }) };
    for (const a of porPai[null] || []) raizes.push(desce(a, colRaiz));
    const altura = Math.max(linha, links.length), dentro = (altura - linha) / 2, fora = (altura - links.length) / 2;
    nos.forEach(n => { n.y += dentro; });
    links.forEach((id, i) => {
      const l = d.linkList.find(x => x.id === id), porta = portas.find(p => p.link === id), no_ar = l && l.status ? l.status.online : null;
      const topo = { col: 0, y: fora + i, a: { id, nome: V.opLabel(id), tipo: "link", cor: V.opColor(id), estado: no_ar === true ? "ok" : no_ar === false ? "fora" : "sem_leitura", ms: l ? l.rtt : null } };
      nos.push(topo);
      let ponta = topo;
      if (modens[id]) { ponta = { col: 1, y: fora + i, a: modens[id].a }; nos.push(ponta); fios.push([topo, ponta]); modens[id].filhos.forEach(f => fios.push([ponta, f])); }
      if (porta) fios.push([ponta, raizes[0], porta.ligada === false]);
    });
    return { nos, fios, colunas: fundo + 1, altura: Math.max(1, altura), raizes, links };
  }
  const DESENHO = {
    link: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3.5 3 14.5 0 18M12 3c-3 3.5-3 14.5 0 18"/>', modem: '<rect x="3" y="13" width="18" height="6" rx="1.5"/><path d="M7 16h.01M11 16h.01M12 10V5M8.5 7.5L12 4l3.5 3.5"/>',
    roteador: '<path d="M12 3l8 3.5v5c0 5-3.5 8-8 9.5-4.5-1.5-8-4.5-8-9.5v-5z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>', switch: '<rect x="3" y="7" width="18" height="10" rx="1.5"/><path d="M7 11v2M10.5 11v2M14 11v2M17.5 11v2"/>',
    wifi: '<path d="M4 10a11.5 11.5 0 0 1 16 0M7 13.5a7 7 0 0 1 10 0"/><circle cx="12" cy="17" r="1.5"/>', servidor: '<rect x="3" y="4" width="18" height="6" rx="1.5"/><rect x="3" y="14" width="18" height="6" rx="1.5"/><path d="M7 7h.01M7 17h.01"/>',
    outro: '<rect x="4" y="5" width="16" height="11" rx="1.5"/><path d="M9 20h6M12 16v4"/>'
  };
  const icone = t => '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true">' + DESENHO[t] + "</svg>";
  const legenda = a => [a.sem_fio ? "sem fio" : "", a.por ? esc(a.por) : "", a.estado === "fora" ? "não responde" : V.num(a.ms) !== null ? fmt(a.ms, a.ms < 10 ? 1 : 0, " ms") : a.estado === "sem_ping" ? "sem ping" : a.estado === "sem_leitura" ? "sem leitura" : "", a.estado === "atencao" ? fmt(a.perda, 0, "% de perda") : ""].filter(Boolean).map(x => "<span>" + x + "</span>").join(" · ");
  const caixa = (a, estilo) => '<div class="rn st-' + (ESTADO[a.estado] || ["", ""])[1] + '" style="' + (estilo || "") + (a.cor ? ";--accent:" + a.cor : "") + '">' + icone(a.tipo) + "<div><strong title=\"" + esc(a.nome) + "\">" + esc(a.nome) + "</strong><small>" + legenda(a) + "</small></div></div>";

  function mapa(r, d) {
    const m = arvore(r, d);
    if (!m.nos.length) { put("netMap", '<p class="empty">Nenhum aparelho no mapa. Eles entram pela lista "aparelhos" do noc.yaml.</p>'); return; }
    /* o desenho usa 100 unidades por coluna e por linha; a caixa ocupa 86% da coluna, e a ultima coluna acaba na caixa */
    const larg = m.colunas - .14;
    const fio = ([de, para, solta]) => {
      const x1 = de.col * 100 + 86, x2 = para.col * 100, y1 = de.y * 100 + 50, y2 = para.y * 100 + 50, meio = x2 - 7;
      return '<path class="' + (para.a.sem_fio ? "ar " : "") + (solta || para.a.estado === "fora" || de.a.estado === "fora" ? "ruim" : "") + '" d="M' + x1 + " " + y1.toFixed(0) + "H" + meio + "V" + y2.toFixed(0) + "H" + x2 + '"/>';
    };
    const desenho = '<div class="rede-mapa" aria-hidden="true" style="--cols:' + larg + ";--linhas:" + m.altura + '"><svg viewBox="0 0 ' + (larg * 100).toFixed(0) + " " + m.altura * 100 + '" preserveAspectRatio="none">' + m.fios.map(fio).join("") + "</svg>" +
      m.nos.map(n => caixa(n.a, "left:" + (n.col / larg * 100).toFixed(2) + "%;top:" + (n.y / m.altura * 100).toFixed(2) + "%")).join("") + "</div>";
    /* no celular (e para leitor de tela), a mesma arvore como lista */
    const linhas = [], galho = (n, nivel) => { linhas.push(caixa(n.a, "--nivel:" + nivel)); n.filhos.forEach(f => galho(f, nivel + 1)); };
    m.nos.filter(n => n.a.tipo === "link").forEach(n => { linhas.push(caixa(n.a, "--nivel:0")); m.fios.filter(f => f[0] === n && f[1].col === 1 && f[1].a.tipo !== "roteador" && !m.raizes.includes(f[1])).forEach(f => linhas.push(caixa(f[1].a, "--nivel:1"))); });
    m.raizes.forEach(n => galho(n, 0));
    put("netMap", desenho + '<div class="rede-lista">' + linhas.join("") + "</div>");
  }

  /* ---------------------------------------------------------------- roteador, Proxmox e energia */
  function roteador(x) {
    const e = ESTADO[x.estado], usadas = x.conexoes !== null && x.conexoes_max ? x.conexoes / x.conexoes_max * 100 : null;
    marca("routerState", e[0], e[1]);
    $("routerName").textContent = x.nome;
    const tiles = [["Processador", x.cpu === null ? null : fmt(x.cpu, 0, "%")], ["Memória", x.memoria === null ? null : fmt(x.memoria, 0, "%")], ["Conexões", x.conexoes === null ? null : fmt(x.conexoes, 0), usadas === null ? "" : fmt(usadas, 0, "% do limite")],
      ["Ligado há", x.ligado_s === null ? null : C.formatDuration(x.ligado_s)]].filter(t => t[1] !== null);
    put("routerBody", (tiles.length ? '<div class="metrics">' + tiles.map(t => medida(t[0], t[1], t[2])).join("") + "</div>" : '<p class="empty">O roteador ainda não respondeu por SNMP.</p>') +
      tabela(["Porta", "Ligação", "Entrando", "Saindo", "Erros em 24 h"], x.portas.map(p => ["<strong>" + (p.link ? '<i class="dot" style="--c:' + V.opColor(p.link) + '"></i> ' : "") + esc(p.nome) + "</strong>",
        '<span class="tag ' + (p.ligada === null ? "" : p.ligada ? "ok" : "bad") + '">' + (p.ligada === null ? "sem leitura" : p.ligada ? "ligada" : "sem ligação") + "</span>", taxa(p.entrada_bps), taxa(p.saida_bps),
        p.erros_24h === null ? "—" : '<span class="tag ' + (p.erros_24h ? "warn" : "ok") + '">' + fmt(p.erros_24h, 0) + "</span>"])));
  }

  function proxmox(x) {
    $("pveName").textContent = x.nome;
    if (!x.em_dia) { marca("pveState", x.lido_em ? "Sem resposta" : "Sem dados", "warn"); put("pveBody", '<p class="empty">' + (x.lido_em ? "O Proxmox parou de responder." : "O Proxmox ainda não respondeu.") + "</p>"); return; }
    const fora = x.servidores.filter(s => !s.no_ar).length, ligadas = x.maquinas.filter(m => m.ligada).length;
    marca("pveState", fora ? fora + " fora do ar" : "Tudo no ar", fora ? "bad" : "ok");
    const uso = (nome, pct, texto, aviso, ruim) => '<div class="uso"><span>' + nome + "</span><b>" + texto + "</b>" + barra(pct, aviso, ruim) + "</div>";
    const memoria = s => (s.mem_total ? s.mem / s.mem_total * 100 : 0);
    put("pveBody", '<div class="pve-grid">' + x.servidores.map(s => '<div class="pve-no"><header><strong>' + esc(s.nome) + '</strong><span class="badge ' + (s.no_ar ? "ok" : "bad") + '">' + (s.no_ar ? "No ar" : "Fora do ar") + "</span></header>" +
      (s.no_ar ? uso("Processador", s.cpu || 0, fmt(s.cpu, 0, "%"), 80, 95) + uso("Memória", memoria(s), giga(s.mem) + " de " + giga(s.mem_total) + " GB", 85, 95) + "<small>ligado há " + C.formatDuration(s.ligado_s) + "</small>" : "") + "</div>").join("") +
      '<div class="pve-no"><header><strong>Armazenamento</strong></header>' + x.discos.map(a => uso("<i>" + esc(a.nome) + "</i>" + (a.no ? " <small>" + esc(a.no) + "</small>" : ""), a.usado / a.total * 100, fmt(a.usado / a.total * 100, 0, "%"), 80, 90)).join("") + "</div></div>" +
      '<p class="legend-line"><span>' + ligadas + " de " + x.maquinas.length + " máquinas ligadas</span></p>" +
      tabela(["Máquina", "Situação", "Servidor", "Processador", "Memória"], x.maquinas.map(m => ["<strong>" + esc(m.nome) + "</strong> <small>" + m.tipo + "</small>", '<span class="tag ' + (m.ligada ? "ok" : "") + '">' + (m.ligada ? "ligada" : "desligada") + "</span>", esc(m.no),
        m.ligada ? fmt(m.cpu, 0, "%") : "—", m.ligada ? fmt(memoria(m), 0, "%") : "—"])));
  }

  function energia(n, casa) {
    let html = "";
    if (n) {
      const tiles = [["Bateria", n.bateria, "%", 0], ["Carga em uso", n.carga, "%", 0], ["Potência", n.potencia, " W", 0], ["Tensão entrada", n.entrada, " V", 0], ["Tensão saída", n.saida, " V", 0]].filter(t => n.estado !== "sem_leitura" && V.num(t[1]) !== null).map(t => medida(t[0], fmt(t[1], t[3], t[2])));
      if (n.estado !== "sem_leitura" && n.autonomia !== null) tiles.splice(1, 0, medida("Autonomia", C.formatDuration(n.autonomia)));
      html += '<div class="en-grupo"><h4>' + esc(n.nome) + " " + n.estados.map(e => '<span class="tag ' + (n.estado === "ok" ? "ok" : n.estado === "fora" ? "bad" : "warn") + '">' + esc(e) + "</span>").join(" ") + "</h4>" + (tiles.length ? '<div class="metrics">' + tiles.join("") + "</div>" : '<p class="empty">Sem leitura do nobreak.</p>') + "</div>";
    }
    if (casa) {
      html += '<div class="en-grupo"><h4>Sensores do Home Assistant</h4><div class="metrics">' + casa.sensores.map(s => {
        const p = C.sparkPath(serie(s.dia), 140, 34, { gapSeconds: 3600, smooth: true });
        return '<div class="metric" style="--accent:var(--purple)"><span title="' + esc(s.nome) + '">' + esc(s.nome) + "</span><b>" + (s.valor === null ? "—" : fmt(s.valor, 1) + (s.unidade ? " <small>" + esc(s.unidade) + "</small>" : "")) + "</b>" +
          (p ? '<svg class="spark" viewBox="0 0 140 34" preserveAspectRatio="none" role="img" aria-label="Últimas 24 horas"><path d="' + p + '"/></svg>' : "") + (s.valor === null ? "<small>" + (s.lido_em ? "parou às " + V.time(s.lido_em, true) : "sem leitura") + "</small>" : "") + "</div>";
      }).join("") + "</div></div>";
    }
    put("powerBody", html);
    if (!n) { const lidos = casa.sensores.filter(s => s.valor !== null).length; marca("powerState", lidos + " de " + casa.sensores.length + " medidos", lidos === casa.sensores.length ? "ok" : "warn"); return; }
    marca("powerState", n.estado === "ok" ? "Na tomada" : n.estado === "sem_leitura" ? "Sem leitura" : n.estados[0] || "Atenção", n.estado === "ok" ? "ok" : n.estado === "fora" ? "bad" : "warn");
  }

  function dns(x) {
    $("dnsName").textContent = x.nome;
    marca("dnsState", x.protecao === null ? "Sem leitura" : x.protecao ? "Filtrando" : "Desligado", x.protecao === null ? "warn" : x.protecao ? "ok" : "bad");
    put("dnsBody", x.consultas === null ? '<p class="empty">O AdGuard ainda não respondeu.</p>' : '<div class="metrics">' + medida("Consultas", fmt(x.consultas, 0), "no período guardado por ele") + medida("Bloqueadas", fmt(x.bloqueadas, 0), x.bloqueio_pct === null ? "" : fmt(x.bloqueio_pct, 1, "% do total")) +
      medida("Tempo de resposta", fmt(x.tempo_ms, 1, " ms"), "em média") + "</div>");
  }

  V.renderLan = function (d) {
    if (!tem.rede) return;
    const r = V.store.lan.data;
    if (!r) { marca("redeState", V.store.lan.error ? "Sem dados" : "Consultando", V.store.lan.error ? "warn" : ""); return; }
    const vigiados = r.aparelhos.concat(r.roteador ? [r.roteador] : []).filter(a => a.estado !== "sem_ping"), fora = vigiados.filter(a => a.estado === "fora").length, mudos = vigiados.filter(a => a.estado === "sem_leitura").length;
    marca("redeState", !vigiados.length ? "" : fora ? fora + " fora do ar" : mudos === vigiados.length ? "Sem leitura" : vigiados.length - mudos + " de " + vigiados.length + " no ar", fora ? "bad" : mudos ? "warn" : "ok");
    $("redeState").hidden = !vigiados.length;
    $("netPanel").hidden = !r.roteador && !r.aparelhos.length;
    $("routerPanel").hidden = !r.roteador; $("pvePanel").hidden = !r.proxmox; $("powerPanel").hidden = !r.nobreak && !r.casa; $("dnsPanel").hidden = !r.adguard;
    if (!$("netPanel").hidden) mapa(r, d);
    if (r.roteador) roteador(r.roteador);
    if (r.proxmox) proxmox(r.proxmox);
    if (r.nobreak || r.casa) energia(r.nobreak, r.casa);
    if (r.adguard) dns(r.adguard);
  };
})();
