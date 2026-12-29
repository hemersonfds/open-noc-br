"""Módulos opcionais, do lado do Zabbix: o que medir em cada um e quais hosts criar.

Quem conversa com os aparelhos da rede local é o próprio servidor do Zabbix: SNMP com o roteador, ping com os aparelhos, HTTP com o
Proxmox e o Home Assistant. Só o nobreak passa por um programa daqui (nobreak.py), porque o Zabbix não fala a língua do NUT.
"""
from . import config as C

# A tabela de interfaces é procurada pelo nome da placa, e não pelo número dela, que muda quando o roteador reinicia.
_IF = '%s["index","1.3.6.1.2.1.31.1.1.1.1","%s"]'
_PORTA = {"entrada": ("1.3.6.1.2.1.31.1.1.1.6", "entrada", "bps"), "saida": ("1.3.6.1.2.1.31.1.1.1.10", "saída", "bps"), "estado": ("1.3.6.1.2.1.2.2.1.8", "ligação", ""),
          "erros_entrada": ("1.3.6.1.2.1.2.2.1.14", "erros na entrada", ""), "erros_saida": ("1.3.6.1.2.1.2.2.1.20", "erros na saída", "")}

JS_CPU = r'''var soma = 0, n = 0;
value.split("\n").forEach(function (l) { var m = l.match(/ = (?:INTEGER|Gauge32): *(\d+)/); if (m) { soma += Number(m[1]); n++; } });
if (!n) throw "o roteador não informa o processador";
return (soma / n).toFixed(1);'''

# hrStorage: 2 tipo, 3 nome, 5 tamanho, 6 em uso. No Linux a memória "em uso" inclui o cache, que não falta a ninguém: ele é descontado.
JS_MEMORIA = r'''var t = {}, achada = null, folga = 0;
value.split("\n").forEach(function (l) {
  var m = l.match(/\.25\.2\.3\.1\.(\d+)\.(\d+) = [A-Za-z0-9]+: *"?([^"]*)"?\s*$/);
  if (m) { t[m[2]] = t[m[2]] || {}; t[m[2]][m[1]] = m[3]; }
});
for (var i in t) {
  var x = t[i], nome = String(x[3] || "");
  if (/^(memory buffers|cached memory)$/i.test(nome)) folga += Number(x[6]) || 0;
  else if (/\.25\.2\.1\.2$/.test(x[2] || "") && !/shared|virtual|swap|available/i.test(nome) && (!achada || Number(x[5]) > Number(achada[5]))) achada = x;
}
if (!achada || !(Number(achada[5]) > 0)) throw "o roteador não informa a memória";
return (Math.max(0, Number(achada[6]) - folga) / Number(achada[5]) * 100).toFixed(1);'''

JS_PROXMOX = r'''var r = [];
JSON.parse(value).data.forEach(function (x) {
  if (["node", "qemu", "lxc", "storage"].indexOf(x.type) < 0 || x.template) return;
  r.push({ tipo: x.type, nome: x.name || x.storage || x.node, no: x.node, estado: x.status, cpu: x.cpu === undefined ? null : Math.round(x.cpu * 1000) / 10,
    mem: x.mem || 0, mem_total: x.maxmem || 0, disco: x.disk || 0, disco_total: x.maxdisk || 0, ligado: x.uptime || 0, dividido: x.shared ? 1 : 0 });
});
if (!r.some(function (x) { return x.tipo === "node"; })) throw "o token não tem permissão para ver os servidores";
return JSON.stringify(r);'''
_MAIOR = r'''var m = null;
JSON.parse(value).forEach(function (x) { if (x.tipo === "%s" && x.%s > 0) { var p = x.%s / x.%s * 100; if (m === null || p > m) m = p; } });
if (m === null) throw "sem leitura";
return m.toFixed(1);'''
JS_P = {C.P_CPU: 'var m = 0;\nJSON.parse(value).forEach(function (x) { if (x.tipo === "node" && x.cpu > m) m = x.cpu; });\nreturn m;',
        C.P_MEMORIA: _MAIOR % ("node", "mem_total", "mem", "mem_total"), C.P_DISCO: _MAIOR % ("storage", "disco_total", "disco", "disco_total"),
        C.P_FORA: 'return JSON.parse(value).filter(function (x) { return x.tipo === "node" && x.estado !== "online"; }).length;'}


def _passo(tipo, *parametros, **resto):
    return dict({"type": tipo, "parameters": list(parametros)}, **resto)


def _pings(m, cada, item):
    return [item(m, C.PING, "Ping: responde", type="SIMPLE", delay=cada), item(m, C.PERDA, "Ping: perda", type="SIMPLE", delay=cada, value_type="FLOAT", units="%"),
            item(m, C.TEMPO, "Ping: resposta", type="SIMPLE", delay=cada, value_type="FLOAT", units="s")]


def _fora(m):
    k = "/%s/%s" % (m, C.PERDA)
    return C.APARELHO_FORA, "min(%s,#{$LEITURAS})=100" % k, "max(%s,#2)<100" % k


def modelos(cfg, item, gatilho):
    """[(nome do modelo, itens, gatilhos)] só dos módulos que estão no noc.yaml."""
    saida, cada = [], "%ds" % cfg["medicao"]["ping_a_cada"]
    if cfg["roteador"]:
        m = C.MODELO_ROTEADOR
        snmp = {"type": "SNMP_AGENT", "delay": "60s"}
        fora = _fora(m)
        itens = _pings(m, cada, item) + [
            item(m, C.R_LIGADO, "Roteador: ligado há", snmp_oid="1.3.6.1.2.1.1.3.0", units="uptime", preprocessing=[_passo("MULTIPLIER", "0.01")], **snmp),
            item(m, C.R_CPU, "Roteador: processador", snmp_oid="walk[1.3.6.1.2.1.25.3.3.1.2]", value_type="FLOAT", units="%", preprocessing=[_passo("JAVASCRIPT", JS_CPU)], **snmp),
            item(m, C.R_MEMORIA, "Roteador: memória em uso", snmp_oid="walk[%s]" % ",".join("1.3.6.1.2.1.25.2.3.1.%d" % n for n in (2, 3, 5, 6)), value_type="FLOAT", units="%",
                 preprocessing=[_passo("JAVASCRIPT", JS_MEMORIA)], **snmp),
            item(m, C.R_CONEXOES, "Roteador: conexões abertas (só pfSense e OPNsense)", snmp_oid="1.3.6.1.4.1.12325.1.200.1.3.1.0", **snmp),
            item(m, C.R_CONEXOES_MAX, "Roteador: limite de conexões (só pfSense e OPNsense)", snmp_oid="1.3.6.1.4.1.12325.1.200.1.5.1.0", **dict(snmp, delay="1h"))]
        gatilhos = [gatilho(m, fora[0], fora[1], "HIGH", fora[2]),
                    gatilho(m, "Roteador não responde por SNMP", "nodata(/%s/%s,10m)=1" % (m, C.R_LIGADO), "WARNING", depende=[fora]),
                    gatilho(m, "Processador do roteador no limite", "avg(/%s/%s,15m)>90" % (m, C.R_CPU), "WARNING")]
        for p in cfg["roteador"]["portas"]:
            for medida, (oid, texto, unidade) in _PORTA.items():
                conta = {"entrada": [_passo("CHANGE_PER_SECOND", ""), _passo("MULTIPLIER", "8")], "saida": [_passo("CHANGE_PER_SECOND", ""), _passo("MULTIPLIER", "8")], "estado": []}.get(medida, [_passo("SIMPLE_CHANGE", "")])
                mais = {"preprocessing": conta} if conta else {}
                itens.append(item(m, C.porta(p, medida), "Porta %s: %s" % (p["nome"], texto), snmp_oid=_IF % (oid, p["placa"]), units=unidade, value_type="FLOAT" if unidade else "UNSIGNED", **mais, **snmp))
            gatilhos.append(gatilho(m, "Porta do roteador sem ligação: " + p["nome"], "min(/%s/%s,#3)>1" % (m, C.porta(p, "estado")), "AVERAGE"))
        saida.append((m, itens, gatilhos))
    if any(a["endereco"] for a in cfg["aparelhos"]):
        m = C.MODELO_APARELHO
        k, fora, janela = "/%s/%s" % (m, C.PERDA), _fora(m), "%ds" % max(300, 5 * cfg["medicao"]["ping_a_cada"])
        saida.append((m, _pings(m, cada, item), [
            gatilho(m, fora[0], fora[1], "AVERAGE", fora[2]),
            gatilho(m, "Aparelho com perda de pacotes", "min(%s,%s)>%s and count(%s,%s)>=3" % (k, janela, cfg["alertas"]["perda_pct"], k, janela), "WARNING", depende=[fora]),
            gatilho(m, "Aparelho sem leitura de ping", "nodata(%s,10m)=1" % k, "WARNING")]))
    if cfg["proxmox"]:
        m = C.MODELO_PROXMOX
        partes = {C.P_CPU: ("Proxmox: processador do servidor mais ocupado", "%"), C.P_MEMORIA: ("Proxmox: memória do servidor mais ocupado", "%"),
                  C.P_DISCO: ("Proxmox: armazenamento mais cheio", "%"), C.P_FORA: ("Proxmox: servidores fora do ar", "")}
        itens = [item(m, C.P_TUDO, "Proxmox: resumo", type="HTTP_AGENT", delay="60s", history="2d", trends="0", value_type="TEXT", url="https://{$PVE}/api2/json/cluster/resources", timeout="15s",
                      headers=[{"name": "Authorization", "value": "PVEAPIToken={$PVE_TOKEN}"}], preprocessing=[_passo("JAVASCRIPT", JS_PROXMOX)])]
        itens += [item(m, k, nome, type="DEPENDENT", master_item={"key": C.P_TUDO}, value_type="FLOAT", units=u, preprocessing=[_passo("JAVASCRIPT", JS_P[k])]) for k, (nome, u) in partes.items()]
        saida.append((m, itens, [
            gatilho(m, "Proxmox sem resposta", "nodata(/%s/%s,10m)=1" % (m, C.P_TUDO), "AVERAGE"),
            gatilho(m, "Servidor do Proxmox fora do ar", "min(/%s/%s,#2)>0" % (m, C.P_FORA), "HIGH"),
            gatilho(m, "Memória do Proxmox no limite", "min(/%s/%s,15m)>95" % (m, C.P_MEMORIA), "WARNING"),
            gatilho(m, "Armazenamento do Proxmox quase cheio", "min(/%s/%s,#3)>90" % (m, C.P_DISCO), "WARNING")]))
    if cfg["nobreak"]:
        m = C.MODELO_NOBREAK
        nomes = {"bateria": ("carga da bateria", "%"), "autonomia": ("autonomia", "s"), "carga": ("carga ligada nele", "%"), "entrada": ("tensão de entrada", "V"), "saida": ("tensão de saída", "V"), "potencia": ("potência", "W")}
        recebe = {"type": "TRAP", "allowed_hosts": "nobreak"}
        itens = [item(m, C.nut("estado"), "Nobreak: estado", value_type="CHAR", **dict(recebe, trends="0"))]
        itens += [item(m, C.nut(k), "Nobreak: " + nome, value_type="FLOAT", units=u, **recebe) for k, (nome, u) in nomes.items()]
        e = "/%s/%s" % (m, C.nut("estado"))
        diz = 'find(%s,,"regexp","(^| )%%s( |$)")=1' % e
        saida.append((m, itens, [
            gatilho(m, "Nobreak sem leitura", "nodata(%s,10m)=1" % e, "AVERAGE"), gatilho(m, "Faltou energia: nobreak na bateria", diz % "OB", "HIGH"),
            gatilho(m, "Bateria do nobreak no fim", diz % "LB", "DISASTER"), gatilho(m, "O nobreak pede bateria nova", diz % "RB", "WARNING")]))
    if cfg["home_assistant"]:
        m = C.MODELO_CASA
        # sensor sem valor ("unavailable") não vira zero: a leitura é descartada e o painel mostra que ela envelheceu
        limpa = [_passo("JSONPATH", "$.state"), _passo("MATCHES_REGEX", r"^-?[0-9]+(\.[0-9]+)?([eE][-+]?[0-9]+)?$", error_handler="DISCARD_VALUE")]
        saida.append((m, [item(m, C.sensor(s), s["nome"], type="HTTP_AGENT", delay="60s", value_type="FLOAT", units="!" + s["unidade"] if s["unidade"] else "", url="{$HA}/api/states/" + s["entidade"], timeout="15s",
                               headers=[{"name": "Authorization", "value": "Bearer {$HA_TOKEN}"}], preprocessing=limpa) for s in cfg["home_assistant"]["sensores"]], []))
    return saida


def hosts(cfg, segredos):
    """{host: o que ele precisa ter}. Sem o segredo no .env o host não é criado: um módulo pela metade não atrapalha os outros."""
    saida = {}
    leituras = lambda a: {"macro": "{$LEITURAS}", "value": str(2 + len(acima_dele(cfg, a)))}  # noqa: E731
    segredo = lambda macro, m: {"macro": macro, "value": segredos.get(C.SEGREDOS[m]) or "", "type": 1}  # noqa: E731
    r, p, n, h = cfg["roteador"], cfg["proxmox"], cfg["nobreak"], cfg["home_assistant"]
    if r:
        saida[C.HOST_ROTEADOR] = {"nome": r["nome"], "modelo": C.MODELO_ROTEADOR, "endereco": r["endereco"], "snmp": True, "macros": [{"macro": "{$LEITURAS}", "value": "2"}, segredo("{$SNMP_COMMUNITY}", "roteador")]}
    for a in cfg["aparelhos"]:
        if a["endereco"]:
            saida[C.host_do_aparelho(a)] = {"nome": a["nome"], "modelo": C.MODELO_APARELHO, "endereco": a["endereco"], "macros": [leituras(a)]}
    if p:
        saida[C.HOST_PROXMOX] = {"nome": p["nome"], "modelo": C.MODELO_PROXMOX, "macros": [{"macro": "{$PVE}", "value": "%s:%d" % (p["endereco"], p["porta"])}, segredo("{$PVE_TOKEN}", "proxmox")]}
    if n:
        saida[C.HOST_NOBREAK] = {"nome": n["nome"], "modelo": C.MODELO_NOBREAK}
    if h:
        saida[C.HOST_CASA] = {"nome": C.NOME_CASA, "modelo": C.MODELO_CASA, "macros": [{"macro": "{$HA}", "value": h["endereco"]}, segredo("{$HA_TOKEN}", "home_assistant")]}
    return saida


def faltam_segredos(cfg, segredos):
    return [(m, s) for m, s in C.SEGREDOS.items() if cfg[m] and not segredos.get(s)]


def acima_dele(cfg, a):
    """Os hosts de quem ele depende para responder, do mais perto ao mais longe. Só conta quem também tem ping; link de internet não.

    Cada um acima vale uma leitura a mais antes de o alerta abrir: assim o do switch chega antes, e segura os de quem está atrás dele."""
    por_id = {x["id"]: x for x in cfg["aparelhos"]}
    saida, acima = [], a["liga_em"]
    while acima in por_id:
        if por_id[acima]["endereco"]:
            saida.append(C.host_do_aparelho(por_id[acima]))
        acima = por_id[acima]["liga_em"]
    return saida + ([C.HOST_ROTEADOR] if acima == "roteador" else [])
