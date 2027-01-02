/* o mapa dos caminhos: por onde cada link chega em cada cidade, quem chega primeiro e o cabo de guerra entre dois links.
   Duas vistas: o mundo e o pais de onde voce mede (a "casa", tirada de "origem" no noc.yaml).
   Quem usa entrega em `cfg`: raiz (onde desenhar), links [{id, nome}], leituras() [{n: destino, v: [ms por link ou null], lugar}] ou null sem dados,
   rotas() no formato da API, e o endereco do contorno dos paises. Os caminhos sao medidos uma vez por dia; o traco entre duas cidades e ilustrativo. */
(function () {
"use strict";
const SVG = "http://www.w3.org/2000/svg", DESVIO = 50, EMPATE = 1, CHAVE = "noc-mapa-par";
function criar(cfg) {
const raiz = cfg.raiz, LK = cfg.links, SP = cfg.origem, $ = i => document.getElementById(i);
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const n0 = v => v.toLocaleString("pt-BR", { maximumFractionDigits: 0 }), n1 = v => v.toLocaleString("pt-BR", { minimumFractionDigits: v < 9.95 ? 1 : 0, maximumFractionDigits: v < 9.95 ? 1 : 0 });
const cor = l => "var(--lk-" + LK[l].id + ")", calmo = matchMedia("(prefers-reduced-motion:reduce)").matches;
const L = {};
const lugar = (id, x) => { const [nome, pais] = x.label.split(", "); L[id] = { id, nome, pais: x.kind === "area" ? nome.split(" (")[0] : pais || nome, lat: x.lat, lon: x.lon, area: x.kind === "area" }; };
for (const [id, x] of Object.entries(cfg.lugares)) lugar(id, x);
const PAIS = L[SP].pais, emCasa = id => L[id].pais === PAIS;
const REG = [["sul", "América do Sul"], ["norte", "América do Norte e Caribe"], ["europa", "Europa"], ["leste", "Ásia, África e Oceania"]].map(r => ({ id: r[0], nome: r[1] }));
const regiao = p => p.lat < 13 && p.lon < -34 && p.lon > -82 ? "sul" : p.lon < -52 ? "norte" : p.lat > 35 && p.lon < 45 ? "europa" : "leste";
let rotas = null, terra = null, aba = "", sel = "", so = -1, par = [0, 1], todos = false, falhou = "", anima = 0, quieto = false;
try { const g = JSON.parse(localStorage.getItem(CHAVE) || ""); if (Array.isArray(g) && g.length === 2 && g.every(x => x >= 0 && x < LK.length) && g[0] !== g[1]) par = g; } catch (e) { /* sem escolha guardada */ }

/* ---- os caminhos, do formato da API para {cidade: {link: {p, v}}} */
let lidas = null;
const dia = s => new Date(s * 1000).toLocaleDateString("en-CA", { timeZone: cfg.fuso });
function lerRotas() {
  const r = cfg.rotas();
  if (r === lidas) return;
  lidas = r; rotas = null;
  if (!r) return;
  for (const [id, x] of Object.entries(r.places)) if (!L[id]) lugar(id, x);
  rotas = { ligadas: r.enabled, rotas: {}, dias: {}, dia: "" };
  for (const l of r.links) {
    if (l.measured_at) rotas.dias[l.id] = dia(l.measured_at);
    for (const [c, x] of Object.entries(l.routes)) (rotas.rotas[c] = rotas.rotas[c] || {})[l.id] = { p: x.p, v: x.de };
  }
  rotas.dia = Object.values(rotas.dias).sort().pop() || "";
}

/* ---- numeros: em cada cidade vale o destino que responde mais rapido por aquele link */
const km = (a, b) => { const r = Math.PI / 180, h = Math.sin((b.lat - a.lat) * r / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin((b.lon - a.lon) * r / 2) ** 2; return 12742 * Math.asin(Math.sqrt(h)); };
function cidades() {
  const m = new Map();
  for (const d of cfg.leituras() || []) {
    const id = d.lugar;
    if (!id || !L[id]) continue;
    let c = m.get(id);
    if (!c) m.set(id, c = { id, dest: [], v: LK.map(() => null), quem: LK.map(() => "") });
    const minimo = L[id].area ? 0 : km(L[SP], L[id]) / 100;           // mais rapido que a luz na fibra: o destino responde de outro lugar
    const v = d.v.map(x => x !== null && x >= minimo ? x : null);
    c.dest.push({ n: d.n, v });
    v.forEach((x, l) => { if (x !== null && (c.v[l] === null || x < c.v[l])) { c.v[l] = x; c.quem[l] = d.n; } });
  }
  for (const [id, c] of m) {
    if (!c.v.some(x => x !== null)) { m.delete(id); continue; }
    c.melhor = Math.min(...c.v.filter(x => x !== null)); c.ganha = c.v.indexOf(c.melhor);
  }
  return m;
}
const volta = (c, l) => c.v[l] !== null && c.v[l] >= c.melhor + DESVIO;

/* ---- projecao Miller, com a longitude livre para passar da borda no Pacifico */
const rad = Math.PI / 180, mil = lat => 1.25 * Math.log(Math.tan(Math.PI / 4 + .4 * lat * rad));
function projeta(q) { const y0 = mil(q.n), e = 1000 / ((q.l - q.o) * rad); return { W: 1000, H: Math.round((y0 - mil(q.s)) * e), p: (lon, lat) => [(lon - q.o) * rad * e, (y0 - mil(lat)) * e] }; }
const MUNDO = projeta({ o: -130, l: 156, n: 66, s: -44 });
const poligonos = f => f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
function contorno(P, filtro) {
  let s = "";
  for (const f of terra.features) if (filtro(f)) for (const pol of poligonos(f)) for (const anel of pol) s += "M" + anel.map(c => P.p(c[0], Math.max(-58, Math.min(80, c[1]))).map(x => x.toFixed(1)).join(" ")).join("L") + "Z";
  return s;
}
/** O pais da origem e a vista dele: o pedaco de terra que contem a cidade (ou o mais perto, porque o contorno e simplificado e corta o litoral). */
let casa = null;
function acharCasa() {
  if (casa) return casa;
  const x = L[SP].lon, y = L[SP].lat;
  let melhor = null;
  for (const f of terra.features) for (const [anel] of poligonos(f)) {
    let dentro = false, perto = 1e9;
    for (let i = 0, j = anel.length - 1; i < anel.length; j = i++) {
      const a = anel[i], b = anel[j];
      if (a[1] > y !== b[1] > y && x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]) dentro = !dentro;
      perto = Math.min(perto, Math.hypot(a[0] - x, a[1] - y));
    }
    const d = dentro ? -1 : perto;
    if (!melhor || d < melhor.d) melhor = { d, f, anel };
  }
  const lon = melhor.anel.map(c => c[0]), lat = melhor.anel.map(c => c[1]), o = Math.min(...lon), l = Math.max(...lon), s = Math.min(...lat), n = Math.max(...lat), f = .02 * Math.max(l - o, n - s) + .3;
  return casa = { f: melhor.f, P: projeta({ o: o - f, l: l + f, n: Math.min(80, n + f), s: Math.max(-58, s - f) }) };
}

/* ---- por onde o traco passa entre duas cidades (mar, nao terra). So desenho: o que foi medido sao as cidades */
const COSTA = [[-42.5, -25], [-37.5, -18], [-33.6, -8], [-36.5, -2]], ATE_NORTE = [[-50, 9]], MED = [[12, 37.3], [25, 34]], SUEZ = [[32.4, 30], [38, 20], [43.4, 12.4]];
const INTERIOR = new Set(["paris", "frankfurt", "amsterda", "berlim", "milao", "kiev", "moscou", "viena", "varsovia", "munique", "praga", "hamburgo", "copenhague", "estocolmo", "helsinque", "dublin", "londres", "manchester", "barcelona", "marselha", "roma", "bruxelas", "zurique"]);
function meio(a, b) {
  const A = L[a], B = L[b], ra = regiao(A), rb = regiao(B), brasil = A.pais === "Brasil", sobe = COSTA.filter(p => p[1] > A.lat + 1);
  let m = [], bx = B.lon;
  if (brasil && rb === "norte") { m = [...sobe, ...ATE_NORTE]; if (B.lat > 38 && B.lon > -90) m.push([-62, 24], [-71, 35]); else m.push([-64, 20], [-74, 25]); }
  else if (brasil && rb === "europa") { m = [...sobe, [-29, 6], [-23, 20], [-15.5, 33]]; if (INTERIOR.has(b) && b !== "barcelona" && b !== "marselha") m.push([-13, 43]); }
  else if (a === "sao-paulo" && b === "fortaleza") m = COSTA.slice(0, 3);
  else if (brasil && (b === "luanda" || b === "lagos")) m = [...COSTA.slice(0, 3).filter(p => p[1] > A.lat + 1), [-14, -7]];
  else if (brasil && rb === "leste" && B.lon > 14) m = [[-10, -36], [19, -38], ...(B.lon > 60 ? [[62, -24]] : []), ...(b === "sydney" ? [[112, -38], [146, -41]] : B.lon > 105 ? [[95, 4], [105, 4]] : [])];
  else if (brasil && b === "buenos-aires") m = [[-46, -28], [-52, -35.5]];
  else if (a === "fortaleza" && b === "barranquilla") m = [[-45, 3], [-58, 11], [-68, 13.2]];
  else if (ra === "norte" && rb === "europa") { const s = ["bilbao", "madri", "lisboa", "porto", "marselha"].includes(b); m = [...(A.lat < 34 ? [[-74, 31]] : []), [-58, s ? 39 : 41.5], [-30, s ? 43 : 48.5], [-11, s ? 44 : 49.8]]; }
  else if (ra === "norte" && rb === "leste" && B.lon > 90) { bx = B.lon - 360; m = [...(A.lon > -110 ? [[-119, 35]] : []), [-150, b === "sydney" ? 12 : 43], [-185, b === "sydney" ? -14 : 44]]; if (B.lat < 30 && b !== "sydney") m.push([-222, 30], [-238, 20]); }
  else if (ra === "europa" && rb === "leste") {
    if (B.lon < 20 || ["joanesburgo", "cidade-do-cabo"].includes(b)) m = [[-11, 38], [-18, 28], [-19.5, 13], ...(b === "lagos" ? [[-9, 3.4]] : [[-6, 0], [6, -14], [13, -30]])];
    else m = [...(a === "marselha" || a === "roma" ? [] : [[-7, 36], [2, 38]]), ...MED, ...(b === "alexandria" ? [] : SUEZ), ...(b === "dubai" ? [[55, 15], [60, 23.5], [56.6, 26.4]] : b === "mascate" ? [[55, 15], [60, 21]] : b === "mombasa" ? [[52, 11], [48, 1]] : B.lon > 90 ? [[60, 12], [80, 5], [95, 6]] : b === "mumbai" ? [[60, 14]] : []), ...(B.lon > 105 ? [[105, 4]] : [])];
  }
  else if (b === "sydney" && A.lon > 90 && A.lon < 116) m = [[106, -8], [111, -24], [115, -37], [146, -41]];
  else if (ra === "leste" && rb === "leste" && A.lon > 90 && B.lon > 90) m = [[(A.lon + B.lon) / 2 + 3, (A.lat + B.lat) / 2 - 3]];
  return { m, bx };
}
function trecho(a, b) {
  const A = L[a], B = L[b];
  let { m, bx } = meio(a, b);
  if (!m.length) { const r = meio(b, a); if (r.m.length && r.bx === A.lon) m = r.m.reverse(); }   // o mesmo caminho, na outra direcao
  if (!m.length) { const dx = bx - A.lon, dy = B.lat - A.lat; m = [[A.lon + dx / 2 - dy * .08, A.lat + dy / 2 + dx * .08]]; }
  return [[A.lon, A.lat], ...m, [bx, B.lat]];
}
/* curva suave que passa por todos os pontos, deslocada para os links correrem lado a lado como cabos num feixe */
function curva(P, pts, desvio) {
  const q = pts.map(c => P.p(c[0], c[1])), s = [];
  for (let i = 0; i < q.length - 1; i++) {
    const a = q[Math.max(0, i - 1)], b = q[i], c = q[i + 1], d = q[Math.min(q.length - 1, i + 2)];
    for (let j = i ? 1 : 0; j <= 10; j++) { const t = j / 10, f = u => .5 * (2 * b[u] + (c[u] - a[u]) * t + (2 * a[u] - 5 * b[u] + 4 * c[u] - d[u]) * t * t + (3 * b[u] - a[u] - 3 * c[u] + d[u]) * t * t * t); s.push([f(0), f(1)]); }
  }
  if (!desvio) return s;
  const n = s.length;
  return s.map((p, i) => { const a = s[Math.max(0, i - 1)], b = s[Math.min(n - 1, i + 1)], dx = b[0] - a[0], dy = b[1] - a[1], m = Math.hypot(dx, dy) || 1, g = desvio * Math.min(1, Math.min(i, n - 1 - i) / 3); return [p[0] - dy / m * g, p[1] + dx / m * g]; });
}
const traco = s => "M" + s.map(p => p[0].toFixed(1) + " " + p[1].toFixed(1)).join("L");
const passos = p => p.map(x => { const [c, m] = x.split("|"); return { c, m: m || "" }; }).filter(x => L[x.c]);

/* ---- telas */
function abrir(qual) { if (qual === aba) return; aba = qual; sel = ""; so = -1; cancelAnimationFrame(anima); buscar(); tudo(); }
let indo = null;
function buscar() {
  if (terra || indo) return;
  falhou = "";
  indo = fetch(cfg.contorno, { signal: AbortSignal.timeout(30000) }).then(r => { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); }).then(t => { terra = t; })
    .catch(() => { falhou = "O desenho do mapa não chegou. Tentando de novo em instantes."; setTimeout(buscar, 15000); }).finally(() => { indo = null; tudo(); });
}
const dm = s => s.slice(8, 10) + "/" + s.slice(5, 7);
/* o link que nao mediu hoje aparece com a data dele */
const quando = () => {
  if (!rotas || !rotas.ligadas) return "A medição dos caminhos está desligada no noc.yaml.";
  if (!rotas.dia) return "Os caminhos ainda não foram medidos: isso acontece uma vez por dia.";
  const a = LK.filter(l => rotas.dias[l.id] && rotas.dias[l.id] !== rotas.dia).map(l => l.nome + " em " + dm(rotas.dias[l.id]));
  return "Caminhos medidos em " + dm(rotas.dia) + (a.length ? " (" + a.join(", ") + ")" : "") + ".";
};
const CHAVES = ["c", "so", "par", "todos", "corre"];
function tudo() {
  lerRotas();
  /* redesenhar troca os botoes: quem estava com o foco (teclado) continua no mesmo lugar */
  const f = raiz.contains(document.activeElement) && document.activeElement.dataset, q = f && CHAVES.find(k => f[k] !== undefined), alvo = q && f[q] ? "[data-" + q + '="' + f[q] + '"]' : "";
  if (!cfg.leituras() || !terra && !falhou) raiz.innerHTML = '<p class="mw0">' + (cfg.leituras() ? "Lendo a rede e o mapa." : cfg.semDados) + "</p>";
  else (aba === "mundo" ? mundo : pais)(cidades());
  if (alvo) { const x = [...raiz.querySelectorAll(alvo)].find(e => /^(BUTTON|SELECT)$/.test(e.tagName)); if (x) x.focus({ preventScroll: true }); }
}
const cab = x => '<div class="ml mh"><span>' + x + "</span>" + LK.map((l, i) => '<button type="button" data-so="' + i + '" aria-pressed="' + (so === i) + '" title="' + esc(l.nome) + '" style="--c:' + cor(i) + '">' + esc(l.nome) + "</button>").join("") + "</div>";
const linhaC = c => '<button type="button" class="ml' + (sel === c.id ? " on" : "") + '" data-c="' + c.id + '"><span>' + esc(L[c.id].nome) + (c.dest.length > 1 ? "<small>" + c.dest.length + "</small>" : "") + "</span>" +
  c.v.map((v, l) => '<b class="' + (v === null ? "nd" : LK.length < 2 ? "" : l === c.ganha ? "g" : volta(c, l) ? "x" : "") + '"' + (LK.length > 1 && l === c.ganha ? ' style="--c:' + cor(l) + '"' : "") + ">" + (v === null ? "-" : n0(v)) + "</b>").join("") + "</button>";

function mundo(m) {
  const P = MUNDO, fora = [...m.values()].filter(c => !emCasa(c.id)), por = {};
  REG.forEach(r => { por[r.id] = []; }); fora.forEach(c => por[regiao(L[c.id])].push(c));
  for (const r in por) por[r].sort((a, b) => a.melhor - b.melhor);
  const bl = r => { const x = por[r.id], comum = portas(x); return '<section class="mb"><h2>' + r.nome + "</h2>" + (x.length ? (comum ? "<p>Mais comum: " + esc(comum) + "</p>" : "") + cab("menor ping, em ms") + x.map(linhaC).join("") : "<p>Nenhum destino do noc.yaml fica aqui.</p>") + "</section>"; };
  const giro = LK.map((x, l) => fora.filter(c => volta(c, l)).length);
  const mapa = '<div class="mm">' + (terra ? '<svg id="mw" viewBox="0 0 ' + P.W + " " + P.H + '" role="img" aria-label="Mapa com o caminho de cada link até cada cidade. Os tempos estão nas listas ao lado e abaixo."></svg>' : '<p class="mw0">' + falhou + "</p>") + "</div>";
  const nota = '<p class="mn">O número é o destino mais rápido da cidade agora; o número pequeno ao lado do nome diz quantos destinos ela tem. ' + (LK.length > 1 ? "Em destaque, o link que chega primeiro. Sublinhado, quem leva " + DESVIO + " ms ou mais além dele: está dando volta (" + LK.map((l, i) => esc(l.nome) + ": " + giro[i]).join(", ") + "). " : "") +
    (rotas && rotas.dia ? "As cidades do caminho foram lidas no nome dos roteadores; o traço entre elas é ilustrativo." : "") + "</p>";
  raiz.innerHTML = '<div class="mg">' + mapa + REG.map((r, i) => '<div class="c' + (i + 1) + '">' + bl(r) + (i === 3 ? '<section class="mb" id="mcam"></section>' : "") + "</div>").join("") + "</div>" + nota;
  if (terra) desenhaMundo(m);
  caminhoDe(m);
}
/* a porta de saida: a primeira cidade fora do pais em que cada link aparece, no caminho mais comum da regiao */
function portas(x) {
  if (!rotas) return "";
  const g = new Map();
  LK.forEach(l => {
    const q = {};
    x.forEach(c => {
      const r = rotas.rotas[c.id] && rotas.rotas[c.id][l.id], s = r && passos(r.p).find((z, j) => j && !emCasa(z.c));
      if (!s || s.m === "?") return;
      const t = s.c === c.id ? "direto" : "por " + L[s.c].nome;
      q[t] = (q[t] || 0) + 1;
    });
    const o = Object.entries(q).sort((a, b) => b[1] - a[1])[0];
    if (o) g.set(o[0], [...(g.get(o[0]) || []), l.nome]);
  });
  return g.size ? [...g].map(([t, n]) => LK.length < 2 ? t : n.join(", ").replace(/, ([^,]*)$/, " e $1") + " " + t).join("; ") + "." : "";
}
function no(tag, at, pai) { const e = document.createElementNS(SVG, tag); for (const k in at) e.setAttribute(k, at[k]); pai.appendChild(e); return e; }
/** Escreve o nome ao lado do ponto na primeira posicao que nao bate em outro nome. */
function rotulo(s, caixas, P, x, y, w, h, tentativas, extra) {
  for (const [dx, dy, an] of tentativas) {
    const x0 = x + dx - (an === "end" ? w : an === "middle" ? w / 2 : 0), q = [x0, y + dy - h * .8, x0 + w, y + dy + h * .2];
    if (q[0] < 2 || q[2] > P.W - 2 || q[3] > P.H - 2 || caixas.some(b => q[0] < b[2] && q[2] > b[0] && q[1] < b[3] && q[3] > b[1])) continue;
    caixas.push(q);
    return no("text", Object.assign({ x: x + dx, y: y + dy, "text-anchor": an, "font-size": h }, extra), s);
  }
  return null;
}
function desenhaMundo(m) {
  const s = $("mw"), P = MUNDO, volta360 = 360 * 1000 / 286, usa = new Map(), vistos = new Set([SP]);
  no("path", { d: contorno(P, () => true), class: "terra" }, s);
  const g = no("g", {}, s);
  for (const [id, por] of Object.entries(rotas ? rotas.rotas : {})) {
    if (!m.has(id) || emCasa(id) || sel && id !== sel) continue;
    LK.forEach((l, i) => {
      if (so >= 0 && so !== i || !por[l.id]) return;
      const p = passos(por[l.id].p);
      if (!sel && p.some(x => x.m === "?")) return;
      p.forEach((x, j) => {
        vistos.add(x.c);
        if (!j) return;
        const c = p[j - 1].c + ">" + x.c, o = usa.get(c) || { a: p[j - 1].c, b: x.c, l: new Map() };
        if (!o.l.has(i) || x.m) o.l.set(i, x.m);
        usa.set(c, o);
      });
    });
  }
  for (const o of usa.values()) {
    const ls = [...o.l.keys()].sort((a, b) => a - b), pts = trecho(o.a, o.b);
    ls.forEach((l, j) => {
      const cur = curva(P, pts, (j - (ls.length - 1) / 2) * (sel ? 3 : 2.1)), at = { d: traco(cur), class: "cabo" + (o.l.get(l) ? " ded" : ""), style: "stroke:" + cor(l) };
      no("path", at, g);
      if (cur.some(p => p[0] < 0)) no("path", Object.assign({}, at, { transform: "translate(" + volta360 + " 0)" }), g);
    });
  }
  /* cidades: todas viram ponto; o nome entra se couber, primeiro as escolhidas e as que mais links atravessam */
  const peso = id => (id === sel ? 1e6 : 0) + (id === SP ? 1e5 : 0) + (sel && vistos.has(id) ? 1e4 : 0) + [...usa.values()].filter(o => o.a === id || o.b === id).reduce((a, o) => a + o.l.size, 0);
  const ids = [...new Set([...m.keys()].filter(i => !emCasa(i) && !L[i].area).concat([...vistos]))].sort((a, b) => peso(b) - peso(a)), caixas = [], escala = P.W / (s.clientWidth || 900), fz = 12.5 * Math.max(escala, .8);
  for (const id of ids) {
    const c = L[id], [x, y] = P.p(c.lon, c.lat), ap = sel && !vistos.has(id), forte = id === sel || id === SP;
    no("title", {}, no("circle", { cx: x, cy: y, r: (forte ? 4.4 : 2.8) * Math.max(.8, Math.min(1.6, escala)), class: "pt" + (ap ? " ap" : ""), "data-c": m.has(id) ? id : "" }, s)).textContent = c.nome;
    if (ap) continue;
    const t = rotulo(s, caixas, P, x, y, c.nome.length * fz * .5, fz, [[7, 4, "start"], [-7, 4, "end"], [0, -8, "middle"], [0, fz + 5, "middle"]], { class: forte ? "f" : "" });
    if (t) { t.textContent = c.nome; caixas.push([x - 4, y - 4, x + 4, y + 4]); }
  }
}
function caminhoDe(m) {
  const e = $("mcam");
  if (!sel || !m.has(sel)) {
    e.innerHTML = "<h2>O caminho até cada cidade</h2><p>" + (LK.length < 2 ? "Escolha uma cidade na lista ou no mapa para ver por onde o link passa até ela." : "Escolha uma cidade na lista ou no mapa: os links largam juntos de " + esc(L[SP].nome) + " e chegam no tempo real de cada um. Clique no nome de um link para ver só os caminhos dele.") + "</p><p>" + esc(quando()) + "</p>";
    return;
  }
  const c = m.get(sel), r = rotas && rotas.rotas[sel] || {}, o = LK.map((l, i) => i).sort((a, b) => (c.v[a] === null ? 1e9 : c.v[a]) - (c.v[b] === null ? 1e9 : c.v[b]));
  e.innerHTML = "<h2>Até " + esc(L[sel].nome) + "</h2>" + o.map(l => {
    const x = r[LK[l].id], p = x && passos(x.p);
    return '<div class="mr" style="--c:' + cor(l) + '"><i></i><b>' + esc(LK[l].nome) + "</b><span>" + (c.v[l] === null ? "sem resposta" : n1(c.v[l]) + " ms") + "</span><small>" +
      (p ? p.map((q, j) => (j ? (q.m === "?" ? " › caminho sem nome › " : " › ") : "") + esc(L[q.c].nome) + (q.m === "d" ? " (deduzido)" : "")).join("") : "caminho não medido") + (x && x.v ? " (medido em " + dm(x.v) + ")" : "") + "</small></div>";
  }).join("") + (terra && Object.keys(r).length && !calmo ? '<button type="button" class="ms" data-corre="1">' + (LK.length < 2 ? "Ver de novo" : "Largar de novo") + "</button>" : "") + "<p>" + esc(quando()) + "</p>";
  if (!quieto && terra) corrida(c, r);
}
/* a corrida: todos largam juntos, e a duracao de cada um e o ping dele */
function corrida(c, r) {
  cancelAnimationFrame(anima);
  const s = $("mw");
  s.querySelectorAll(".bola").forEach(x => x.remove());
  if (calmo) return;
  const P = MUNDO, larg = 360 * 1000 / 286;
  const v = LK.map((l, i) => {
    const x = r[l.id];
    if (!x || c.v[i] === null || so >= 0 && so !== i) return null;
    const p = passos(x.p);
    let q = [];
    for (let j = 1; j < p.length; j++) q = q.concat(curva(P, trecho(p[j - 1].c, p[j].c), 0));
    if (q.length < 2) return null;
    const d = [0];
    for (let j = 1; j < q.length; j++) d.push(d[j - 1] + Math.min(60, Math.hypot(q[j][0] - q[j - 1][0], q[j][1] - q[j - 1][1])));
    return { q, d, ms: c.v[i], e: no("circle", { r: 6, class: "bola", style: "fill:" + cor(i) }, s) };
  }).filter(Boolean);
  if (!v.length) return;
  const mx = Math.max(...v.map(x => x.ms));
  let t0 = 0;
  const passo = t => {
    if (!t0) t0 = t;
    const ms = (t - t0) / 2600 * mx;
    let vivo = false;
    for (const x of v) {
      const f = Math.min(1, ms / x.ms), a = f * x.d[x.d.length - 1];
      let j = 1;
      while (j < x.d.length - 1 && x.d[j] < a) j++;
      const u = x.d[j] - x.d[j - 1] || 1, w = Math.max(0, Math.min(1, (a - x.d[j - 1]) / u)), A = x.q[j - 1], B = x.q[j];
      let X = A[0] + (B[0] - A[0]) * (Math.abs(B[0] - A[0]) > 400 ? 0 : w);
      X = X < 0 ? X + larg : X;
      x.e.setAttribute("cx", X); x.e.setAttribute("cy", A[1] + (B[1] - A[1]) * w);
      if (f < 1) vivo = true;
    }
    if (vivo) anima = requestAnimationFrame(passo);
  };
  anima = requestAnimationFrame(passo);
}

/* ---- o pais de onde se mede */
function pais(m) {
  const N = cfg.leituras().filter(d => d.lugar && L[d.lugar] && emCasa(d.lugar)), placar = LK.map(() => 0);
  let empates = 0;
  N.forEach(d => {
    const b = d.v.filter(x => x !== null);
    if (b.length < 2) return;
    const k = Math.min(...b), q = d.v.map((x, l) => x !== null && x < k + EMPATE ? l : -1).filter(l => l >= 0);
    if (q.length > 1) empates++; else placar[q[0]]++;
  });
  const cabem = 12, [a, b] = par, mx = Math.max(1, ...placar);
  const rows = LK.length < 2 ? [] : N.filter(d => d.v[a] !== null && d.v[b] !== null).map(d => ({ n: d.n, a: d.v[a], b: d.v[b], d: d.v[b] - d.v[a] })).sort((x, y) => Math.abs(y.d) - Math.abs(x.d));
  const va = rows.filter(r => r.d >= EMPATE).length, vb = rows.filter(r => r.d <= -EMPATE).length;
  const lado = (q, i) => '<label style="--c:' + cor(q) + '"><select data-par="' + i + '" aria-label="Link do lado ' + (i ? "direito" : "esquerdo") + '">' + LK.map((l, j) => '<option value="' + j + '"' + (j === q ? " selected" : "") + (j === par[1 - i] ? " disabled" : "") + ">" + esc(l.nome) + "</option>").join("") + "</select></label>";
  const guerra = LK.length < 2 ? "" : '<section class="mb"><h2>Cabo de guerra</h2><p>A barra puxa para o link mais rápido. As maiores diferenças vêm primeiro.</p><div class="mv">' + lado(a, 0) + "<b>" + va + "</b><span>" + (rows.length - va - vb) + " empates</span><b>" + vb + "</b>" + lado(b, 1) + "</div>" +
    rows.slice(0, todos ? 999 : cabem).map(r => {
      const w = Math.min(100, Math.sqrt(Math.abs(r.d) / 120) * 100), g = r.d >= EMPATE ? a : r.d <= -EMPATE ? b : -1;
      return '<div class="mt"><span>' + esc(r.n) + "</span><b>" + n1(r.a) + '</b><i class="e"><u style="width:' + (g === a ? w : 0) + "%;background:" + cor(a) + '"></u></i><i><u style="width:' + (g === b ? w : 0) + "%;background:" + cor(b) + '"></u></i><b>' + n1(r.b) + "</b><small>" + (g < 0 ? "empate" : esc(LK[g].nome) + ": " + n1(Math.abs(r.d)) + " ms antes") + "</small></div>";
    }).join("") + (rows.length > cabem ? '<button type="button" class="ms" data-todos="1">' + (todos ? "Mostrar menos" : "Ver todos (" + rows.length + ")") + "</button>" : "") + "</section>";
  const C = terra && acharCasa();
  /* um link so: nao ha disputa, entao o lado do mapa mostra o tempo de cada destino, do mais perto ao mais longe */
  const meus = N.filter(d => d.v[0] !== null).sort((x, y) => x.v[0] - y.v[0]), teto = Math.max(1, ...meus.map(d => d.v[0]));
  const sozinho = LK.length > 1 ? "" : '<section class="mb"><h2>Do mais perto ao mais longe</h2><p>' + (N.length ? "Ping de agora de cada destino do país, em ms." : "Nenhum destino do noc.yaml fica neste país.") + "</p>" +
    meus.slice(0, todos ? 999 : cabem).map(d => '<div class="mp" style="--c:' + cor(0) + '"><span>' + esc(d.n) + '</span><i style="width:' + d.v[0] / teto * 100 + '%"></i><b>' + n1(d.v[0]) + "</b></div>").join("") +
    (meus.length > cabem ? '<button type="button" class="ms" data-todos="1">' + (todos ? "Mostrar menos" : "Ver todos (" + meus.length + ")") + "</button>" : "") + "</section>";
  raiz.innerHTML = '<div class="mg br"><div class="mm">' + (terra ? (LK.length > 1 ? "<p>A linha tem a cor do link mais rápido em cada cidade.</p>" : "") + '<svg id="mw" viewBox="0 0 ' + C.P.W + " " + C.P.H + '" role="img" aria-label="' + (LK.length > 1 ? "Mapa do país com o link mais rápido em cada cidade" : "Mapa do país com o tempo até cada cidade") + '"></svg>' : '<p class="mw0">' + falhou + "</p>") + '</div><div class="cb">' + (sozinho || '<section class="mb"><h2>Quem chega primeiro</h2><p>' +
    (N.length ? "Quantos dos " + N.length + " destinos do país cada link atende primeiro. " + empates + " empates, com diferença menor que " + EMPATE + " ms." : "Nenhum destino do noc.yaml fica neste país.") + "</p>" +
    LK.map((l, i) => [i, placar[i]]).sort((x, y) => y[1] - x[1]).map(([i, n]) => '<div class="mp" style="--c:' + cor(i) + '"><span>' + esc(LK[i].nome) + '</span><i style="width:' + n / mx * 100 + '%"></i><b>' + n + "</b></div>").join("") + "</section>" + guerra) + "</div></div>";
  if (!terra) return;
  const P = C.P, s = $("mw"), e = P.W / (s.clientWidth || 700), fz = 14 * Math.max(.8, Math.min(2.4, e)), caixas = [];
  no("path", { d: contorno(P, f => f !== C.f), class: "terra viz" }, s); no("path", { d: contorno(P, f => f === C.f), class: "terra" }, s);
  const cs = [...m.values()].filter(c => emCasa(c.id) && !L[c.id].area).sort((x, y) => (y.id === SP) - (x.id === SP) || y.dest.length - x.dest.length), o = P.p(L[SP].lon, L[SP].lat);
  cs.forEach(c => {
    if (c.id === SP) return;
    const p = P.p(L[c.id].lon, L[c.id].lat), dx = p[0] - o[0], dy = p[1] - o[1];
    no("title", {}, no("path", { d: "M" + o + "Q" + [(o[0] + p[0]) / 2 - dy * .14, (o[1] + p[1]) / 2 + dx * .14] + " " + p, class: "cabo gr", style: "stroke:" + cor(c.ganha) }, s)).textContent = L[c.id].nome;
  });
  cs.forEach(c => { const [x, y] = P.p(L[c.id].lon, L[c.id].lat); caixas.push([x - 5, y - 5, x + 5, y + 5]); });
  cs.forEach(c => {
    const p = L[c.id], [x, y] = P.p(p.lon, p.lat), v = n1(c.melhor) + " ms", h = fz;
    no("title", {}, no("circle", { cx: x, cy: y, r: 5 * Math.max(.8, Math.min(1.6, e)), class: "pb", style: "fill:" + cor(c.ganha) }, s)).textContent = p.nome + "\n" + c.v.map((z, l) => LK[l].nome + ": " + (z === null ? "sem resposta" : n1(z) + " ms")).join("\n");
    const t = rotulo(s, caixas, P, x, y, (p.nome.length + v.length + 1) * fz * .52, h, [[10, h * .35, "start"], [-10, h * .35, "end"], [8, -h * .6, "start"], [8, h * 1.2, "start"], [-8, -h * .6, "end"], [-8, h * 1.2, "end"], [0, -h * .8, "middle"], [0, h * 1.5, "middle"]], {});
    if (t) { t.textContent = p.nome + " "; no("tspan", { class: "f" }, t).textContent = v; }
  });
}

/* ---- maos */
/* o mapa pode ter ficado acima da tela: volta para ele quando mais da metade nao aparece */
const aVista = () => { const r = $("mw").getBoundingClientRect(); return Math.min(r.bottom, innerHeight) - Math.max(r.top, 0) >= Math.min(r.height, innerHeight) * .5; };
const escolhe = id => { sel = id !== sel ? id : ""; tudo(); if (sel && $("mw") && !aVista()) $("mw").scrollIntoView({ block: "center", behavior: calmo ? "auto" : "smooth" }); };
raiz.addEventListener("click", ev => {
  const b = ev.target.closest("[data-c],[data-so],[data-todos],[data-corre]");
  if (!b) return;
  const d = b.dataset;
  if (d.corre) { const c = cidades().get(sel); if (c && rotas) corrida(c, rotas.rotas[sel] || {}); }
  else if (d.todos) { todos = !todos; tudo(); }
  else if (d.so) { so = so === +d.so ? -1 : +d.so; tudo(); }
  else if (d.c) escolhe(d.c);
});
raiz.addEventListener("change", ev => {
  const i = ev.target.dataset.par;
  if (i === undefined) return;
  par[+i] = +ev.target.value;
  try { localStorage.setItem(CHAVE, JSON.stringify(par)); } catch (e) { /* modo privado */ }
  tudo();
});
/* o texto do mapa acompanha a largura: mudou, desenha de novo */
let lw = 0;
new ResizeObserver(() => { const w = raiz.clientWidth, antes = lw; if (!w || w === lw) return; lw = w; if (aba && antes) { quieto = true; tudo(); quieto = false; } }).observe(raiz);
/* leitura nova troca os numeros sem interromper quem esta mexendo */
const atualizar = () => { if (raiz.contains(document.activeElement) && document.activeElement.tagName === "SELECT") return; quieto = true; tudo(); quieto = false; };
return { abrir, atualizar, trecho, cidades, get estado() { return { aba, sel, so, par, falhou, pronto: !!terra }; } };
}
window.NOC_MAPA = { criar };
})();
