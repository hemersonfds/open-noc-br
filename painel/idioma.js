/* idioma do painel: portugues (padrao) ou ingles, escolhido pelo botao e guardado no navegador.
   Em portugues nao faz nada alem do botao. Em ingles carrega o dicionario (idioma-en.js) e traduz o que aparece na tela, venha do
   painel ou pronto do servidor: textos, dicas, titulo da aba e textos dos graficos (o ECharts desenha em canvas).
   O dicionario e por modelo: cada numero vira {0}, {1}... e volta no formato ingles (4,2 -> 4.2; 1.077 -> 1,077).
   Nomes de links e destinos ficam como estao no noc.yaml. Para achar o que falta: NOC_IDIOMA.faltam no console. */
(function () {
  "use strict";
  var KEY = "noc-idioma";
  var lang = "pt";
  try { if (localStorage.getItem(KEY) === "en") lang = "en"; } catch (e) {}
  var I = window.NOC_IDIOMA = { lang: lang, dict: {}, rules: [], faltam: new Set() };

  I.trocar = function () {
    try { localStorage.setItem(KEY, lang === "en" ? "pt" : "en"); } catch (e) {}
    location.reload();
  };

  /* ---------- numeros: so os soltos (nao em "IPv6", "5G", "host2") */
  var NUM = /(?<![\p{L}\d.,])\d+(?:[.,]\d+)*(?![\p{L}\d])/gu;
  function numEn(t) {
    if (t.indexOf(",") >= 0) return t.replace(/\./g, "\u0001").replace(/,/g, ".").replace(/\u0001/g, ",");   /* 1.234,5 -> 1,234.5 */
    var p = t.split(".");
    if (p.length > 1 && p.slice(1).every(function (g) { return g.length === 3; }) && p[0].length <= 3) return p.join(",");   /* 1.234 -> 1,234 */
    return t;   /* 12.34 (ja vem com ponto do servidor) fica */
  }
  I.numEn = numEn;
  function modelo(s) {
    var nums = [], i = 0;
    var k = s.replace(NUM, function (m) { nums.push(m); return "{" + (i++) + "}"; });
    return { k: k, nums: nums };
  }
  function preenche(en, nums) {
    return en.replace(/\{(\d+)\}/g, function (m, n) { n = +n; return n < nums.length ? numEn(nums[n]) : m; });
  }
  var PT_HINT = /[ãõçáéíóúâêôà]|\b(de|do|da|dos|das|em|na|sem|com|para|pela|pelo|agora|fora|horas|dias|está|são|mais|menos)\b/i;

  function trCore(s) {
    if (nomeProprio(s)) return s;
    var m = modelo(s), en = I.dict[m.k];
    if (en !== undefined) return preenche(en, m.nums);
    /* pontuacao no fim: "Frase." tenta "Frase", "sem ping ·" tenta "sem ping" */
    var fim = s.match(/^(.*?\S)(\s*[.:,·…]+)$/);
    if (fim) {
      var sem = trCore(fim[1]);
      if (sem !== fim[1]) return sem + fim[2];
    }
    /* marcador na frente: "· 10:00 Fibra: ..." */
    var ini = s.match(/^([·•–-]\s+)(.+)$/);
    if (ini) { var r0 = trCore(ini[2]); if (r0 !== ini[2]) return ini[1] + r0; }
    /* paragrafo: frase por frase, antes das regras (uma regra com (.+) engoliria o paragrafo inteiro) */
    var fr = partes(s, ". ");
    if (fr) return fr;
    for (var r = 0; r < I.rules.length; r++) {
      var re = I.rules[r][0], fn = I.rules[r][1];
      var hit = s.match(re);
      if (hit) { var out = fn.apply(null, hit.map(function (x) { return x === undefined ? "" : x; })); if (out != null) return out.replace(NUM, numEn); }
    }
    /* partes compostas: "Fibra · No ar", "Reserva: normal", "Atenção · há 3 h" */
    var seps = ["; ", " · ", ": ", " — ", ", "];
    for (var j = 0; j < seps.length; j++) {
      var c = partes(s, seps[j]);
      if (c) return c;
    }
    return s;
  }
  /* corta em `sep` e traduz cada parte; se alguma mudou, as que nao mudaram ganham so os numeros em ingles */
  function partes(s, sep) {
    if (s.indexOf(sep) <= 0) return null;
    var ps = s.split(sep), mudou = false;
    var tr = ps.map(function (p) { var t = p ? trCore(p) : p; if (t !== p) mudou = true; return t; });
    if (!mudou) return null;
    return tr.map(function (t, i) { return t === ps[i] ? t.replace(NUM, numEn) : t; }).join(sep);
  }
  var cache = new Map();
  var nomes = null;   /* links e destinos: "Radio" pode ser o nome de um link */
  function nomeProprio(s) {
    var c = window.NOC_CONFIG;
    if (!nomes && c) nomes = new Set((c.links || []).map(function (l) { return l.nome; }).concat(Object.keys(c.destinos || {}), c.nome || []));
    return nomes !== null && nomes.has(s);
  }
  function tr(s) {
    if (lang !== "en" || typeof s !== "string" || !/[\p{L}\d]/u.test(s)) return s;
    var lead = s.match(/^\s*/)[0], trail = s.match(/\s*$/)[0];
    var core = s.slice(lead.length, s.length - trail.length).replace(/\s+/g, " ");
    if (!core) return s;
    var out = cache.get(core);
    if (out === undefined) {
      out = trCore(core);
      if (out === core && PT_HINT.test(core)) I.faltam.add(core);
      /* sem traducao (numero solto, "4,2 ms", nome com numero): ao menos os numeros no formato ingles */
      if (out === core) out = core.replace(NUM, numEn);
      if (cache.size > 20000) cache.clear();
      cache.set(core, out);
      if (out !== core) cache.set(out, out);   /* o texto ja traduzido, visto de novo pelo observador, fica como esta */
    }
    return out === core ? s : lead + out + trail;
  }
  I.t = tr;

  if (lang !== "en") { ligaBotao(); return; }

  document.documentElement.lang = "en";
  /* o dicionario vem num arquivo a parte para quem fica em portugues nao baixa-lo */
  var me = document.currentScript, base = me && me.src ? me.src.replace(/idioma\.js(\?.*)?$/, "") : "/";
  var v = me && me.src && me.src.indexOf("?") > 0 ? me.src.slice(me.src.indexOf("?")) : "";
  document.write('<script src="' + base + "idioma-en.js" + v + '"><\/script>');

  /* ---------- DOM */
  var ATTRS = ["title", "aria-label", "placeholder", "alt", "data-l"];   /* data-l: rotulo que o CSS escreve nas tabelas do celular */
  var PULA = { SCRIPT: 1, STYLE: 1, NOSCRIPT: 1, TEXTAREA: 1, CODE: 1 };
  var linhas = function (s) { return s.indexOf("\n") < 0 ? tr(s) : s.split("\n").map(tr).join("\n"); };   /* dica de varias linhas: uma a uma */
  function noTexto(n) {
    var p = n.parentNode;
    if (!p || PULA[p.nodeName] || (p.closest && p.closest("[data-sem-traducao]"))) return;
    var v0 = n.nodeValue, v1 = p.nodeName === "title" ? linhas(v0) : tr(v0);   /* "title" minusculo: dica do SVG */
    if (v1 !== v0) n.nodeValue = v1;
  }
  function noAttr(el, a) {
    var v0 = el.getAttribute(a);
    if (v0 == null) return;
    var v1 = linhas(v0);
    if (v1 !== v0) el.setAttribute(a, v1);
  }
  function varre(raiz) {
    if (!raiz) return;
    if (raiz.nodeType === 3) { noTexto(raiz); return; }
    if (raiz.nodeType !== 1 && raiz.nodeType !== 9 && raiz.nodeType !== 11) return;
    if (raiz.nodeType === 1) {
      if (PULA[raiz.nodeName]) return;
      ATTRS.forEach(function (a) { noAttr(raiz, a); });
    }
    var w = document.createTreeWalker(raiz, NodeFilter.SHOW_TEXT), n;
    while ((n = w.nextNode())) noTexto(n);
    if (raiz.querySelectorAll) raiz.querySelectorAll("[title],[aria-label],[placeholder],[alt],[data-l]").forEach(function (el) { ATTRS.forEach(function (a) { noAttr(el, a); }); });
  }
  I.varre = varre;
  function titulo() { var t0 = document.title, t1 = tr(t0); if (t1 !== t0) document.title = t1; }

  var obs = new MutationObserver(function (lista) {
    for (var i = 0; i < lista.length; i++) {
      var m = lista[i];
      if (m.type === "childList") { for (var j = 0; j < m.addedNodes.length; j++) varre(m.addedNodes[j]); if (m.target.nodeName === "TITLE") titulo(); }
      else if (m.type === "characterData") { noTexto(m.target); if (m.target.parentNode && m.target.parentNode.nodeName === "TITLE") titulo(); }
      else if (m.type === "attributes") noAttr(m.target, m.attributeName);
    }
  });
  function comeca() {
    varre(document.body); titulo();
    obs.observe(document.documentElement, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", comeca); else comeca();

  /* ---------- graficos: ECharts desenha eixos, legendas e titulos em canvas; a dica (tooltip) e HTML e o observador ja pega */
  var NAO = { type: 1, id: 1, color: 1, backgroundColor: 1, borderColor: 1, shadowColor: 1, fontFamily: 1, fontWeight: 1, symbol: 1, trigger: 1, orient: 1,
    position: 1, coordinateSystem: 1, sampling: 1, layout: 1, stack: 1, stackStrategy: 1, easing: 1, animationEasing: 1, renderer: 1, map: 1, extraCssText: 1, triggerOn: 1 };
  /* Cada objeto visitado uma vez so (opcoes do ECharts reaproveitam objetos: sem isso a varredura explode e trava a pagina),
     no maximo 4000 nos por chamada, e series de dados grandes ficam de fora. */
  function emOpcoes(o0) {
    var vistos = new WeakSet(), conta = 0;
    function anda(o, d) {
      if (o == null || d > 8 || conta > 4000) return o;
      if (typeof o === "string") { conta++; return tr(o); }
      if (typeof o !== "object") return o;
      if (vistos.has(o)) return o;
      vistos.add(o); conta++;
      if (Array.isArray(o)) {
        if (o.length > 64 && typeof o[0] !== "string") return o;   /* serie de dados */
        for (var i = 0; i < o.length; i++) o[i] = anda(o[i], d + 1);
        return o;
      }
      if (Object.getPrototypeOf(o) !== Object.prototype && Object.getPrototypeOf(o) !== null) return o;   /* so objetos simples */
      for (var k in o) {
        if (!Object.prototype.hasOwnProperty.call(o, k) || NAO[k]) continue;
        var v = o[k];
        if (k === "formatter" && typeof v === "function") {
          if (!v.__idioma) o[k] = (function (f) { var g = function () { var r = f.apply(this, arguments); return typeof r === "string" && r.indexOf("<") < 0 ? tr(r) : r; }; g.__idioma = 1; return g; })(v);
        } else if (v && (typeof v === "object" || typeof v === "string")) o[k] = anda(v, d + 1);
      }
      return o;
    }
    return anda(o0, 0);
  }
  function ligaEcharts() {
    var E = window.echarts;
    if (!E || E.__idioma) return !!E;
    var init0 = E.init;
    E.init = function (el, tema, op) {
      var c = init0.call(E, el, tema, Object.assign({ locale: "EN" }, op || {}));
      var set0 = c.setOption;
      c.setOption = function (o) { if (o && typeof o === "object") { try { emOpcoes(o); } catch (e) {} } return set0.apply(c, arguments); };
      return c;
    };
    E.__idioma = 1;
    return true;
  }
  if (!ligaEcharts()) {
    /* echarts.min.js e carregado depois deste arquivo: liga assim que ele existir */
    var tenta = setInterval(function () { if (ligaEcharts()) clearInterval(tenta); }, 5);
    document.addEventListener("DOMContentLoaded", function () { ligaEcharts(); clearInterval(tenta); });
  }

  ligaBotao();

  /* ---------- botao: mostra o idioma para o qual ele muda */
  function ligaBotao() {
    function prepara() {
      document.querySelectorAll("[data-idioma-nome]").forEach(function (b) { b.textContent = lang === "en" ? "Português" : "English"; });
      document.querySelectorAll("[data-idioma-sigla]").forEach(function (b) { b.textContent = lang === "en" ? "PT" : "EN"; });
    }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", prepara); else prepara();
  }
})();
