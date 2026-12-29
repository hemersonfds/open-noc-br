"""Deixa o Zabbix como o noc.yaml descreve: proxies, modelos, hosts, usuário de leitura do painel e, se pedido, o Telegram.

Pode rodar quantas vezes quiser: só cria o que falta e só altera o que está diferente. Link ou destino que saiu do noc.yaml é
desativado, não apagado: o histórico fica, e ele volta a funcionar se voltar ao arquivo.
"""
import argparse
import hashlib
import json
import os
import secrets
import sys
import tempfile
import time
from pathlib import Path

from . import config as C
from . import modulos
from .zabbix import ErroZabbix, Zabbix

MARCA = {"tag": "noc", "value": "automatico"}
LEITURA = ["host.get", "item.get", "history.get", "trend.get", "problem.get", "event.get", "trigger.get", "proxy.get", "maintenance.get"]
USUARIO, PAPEL, GRUPO_USUARIO = "noc-painel", "NOC - painel (só leitura)", "NOC - painel"


def _uuid(*partes):
    """O Zabbix exige um UUID v4 em cada peça importada; aqui ele sai do nome, para ser sempre o mesmo."""
    h = list(hashlib.md5("|".join(("open-noc-br",) + partes).encode(), usedforsecurity=False).hexdigest())
    h[12], h[16] = "4", "89ab"[int(h[16], 16) % 4]
    return "".join(h)


# ---------------------------------------------------------------- modelos
def _item(modelo, chave, nome, **resto):
    return dict({"uuid": _uuid(modelo, "item", chave), "name": nome, "key": chave}, **resto)     # guarda leituras por 31 dias e médias por hora por 1 ano, o padrão do Zabbix


def _gatilho(modelo, nome, expressao, gravidade, volta=None, depende=()):
    g = {"uuid": _uuid(modelo, "gatilho", nome), "expression": expressao, "name": nome, "priority": gravidade, "manual_close": "YES"}
    if volta:
        g.update(recovery_mode="RECOVERY_EXPRESSION", recovery_expression=volta)
    if depende:
        g["dependencies"] = [{"name": n, "expression": e, "recovery_expression": v} if v else {"name": n, "expression": e} for n, e, v in depende]
    return g


def modelos(cfg):
    """Os modelos no formato de importação do Zabbix 7.0."""
    a, cada = cfg["alertas"], "%ds" % cfg["medicao"]["ping_a_cada"]
    n, janela = a["leituras"], "%ds" % max(300, 5 * cfg["medicao"]["ping_a_cada"])
    recente = "%ds" % max(180, 3 * cfg["medicao"]["ping_a_cada"])
    L, D, X = C.MODELO_LINK, C.MODELO_DESTINO, C.MODELO_CENTRAL

    itens = []
    for r in cfg["referencias"]:
        itens.append(_item(L, C.referencia(r), "Perda até a referência " + r, type="SIMPLE", delay=cada, value_type="FLOAT", units="%"))
        itens.append(_item(L, C.referencia(r, "icmppingsec"), "Resposta da referência " + r, type="SIMPLE", delay=cada, value_type="FLOAT", units="s"))

    def ultima(chave):
        # count() vale 0 quando não há leitura recente e a divisão falha: conta sobre leitura velha não vira resultado
        return "last(//%s)+0/count(//%s,%s)" % (chave, chave, recente)

    def menor(partes):
        return "min(%s)" % ",".join(partes) if len(partes) > 1 else partes[0]
    perda = menor([ultima(C.referencia(r)) for r in cfg["referencias"]])
    tempos = [C.referencia(r, "icmppingsec") for r in cfg["referencias"]]
    ping = menor(["(%s+9999*(last(//%s)=0))" % (ultima(k), k) for k in tempos])
    conta = {"type": "CALCULATED", "delay": cada}
    itens += [
        _item(L, C.LINK_PERDA, "Link: perda", params=perda, value_type="FLOAT", units="%", description="A menor perda entre as referências: um site de fora com problema não vira problema do link.", **conta),
        _item(L, C.LINK_PING, "Link: resposta", params=ping, value_type="FLOAT", units="s", preprocessing=[{"type": "IN_RANGE", "parameters": ["0", "1000"], "error_handler": "DISCARD_VALUE"}], **conta),
        _item(L, C.LINK_NO_AR, "Link: no ar", params="(%s)<100" % perda, **conta),
    ]
    rotulos = {"download_mbps": ("Velocidade: download", "Mbps"), "upload_mbps": ("Velocidade: upload", "Mbps"), "ping_ms": ("Velocidade: ping do teste", "!ms"), "jitter_ms": ("Velocidade: variação do ping", "!ms"),
               "dns_ms": ("Página: DNS", "!ms"), "tcp_ms": ("Página: conexão", "!ms"), "tls_ms": ("Página: criptografia", "!ms"), "server_wait_ms": ("Página: espera do servidor", "!ms"),
               "ttfb_ms": ("Página: primeiro byte", "!ms"), "total_ms": ("Página: completa", "!ms")}
    recebido = {"type": "TRAP", "allowed_hosts": "127.0.0.1"}
    for k, chave in list(C.VELOCIDADE.items()) + list(C.HTTP.items()):
        if k == "server_name":
            itens.append(_item(L, chave, "Velocidade: servidor do teste", value_type="CHAR", **dict(recebido, trends="0")))
        else:
            itens.append(_item(L, chave, rotulos[k][0], value_type="FLOAT", units=rotulos[k][1], **recebido))
    itens += [_item(L, C.VIVO, "Coletor: último sinal", units="unixtime", **dict(recebido, history="7d", trends="0")),
              _item(L, C.SAIDA, "Coletor: por onde o link sai (resumo, sem o endereço)", value_type="CHAR", **dict(recebido, trends="0")),
              _item(L, C.ROTAS, "Coletor: rotas do dia", value_type="TEXT", **dict(recebido, history="10d", trends="0"))]

    k = "/%s/%s" % (L, C.LINK_PERDA)
    fora = (C.LINK_FORA, "min(%s,#%d)=100" % (k, n), "max(%s,#%d)<100" % (k, n))
    gatilhos_link = [
        _gatilho(L, fora[0], fora[1], "DISASTER", fora[2]),
        _gatilho(L, "Perda de pacotes no link", "min(%s,%s)>=%s and count(%s,%s)>=3" % (k, janela, a["perda_pct"], k, janela), "AVERAGE", depende=[fora]),
        _gatilho(L, "Medição do link parou", "nodata(%s,10m)=1" % k, "HIGH"),
        _gatilho(L, "Coletor do link parou", "nodata(/%s/%s,15m)=1" % (L, C.VIVO), "AVERAGE"),
    ]
    p, t = "/%s/%s" % (D, C.PERDA), "/%s/%s" % (D, C.TEMPO)
    sem = (C.SEM_PING, "min(%s,#3)=100" % p, "max(%s,#2)<100" % p)
    gatilhos_destino = [
        _gatilho(D, sem[0], sem[1], "HIGH", sem[2]),
        # nome que não resolve não vira perda de 100%: o Zabbix simplesmente para de medir, e sem isto ninguém ficaria sabendo
        _gatilho(D, C.SEM_LEITURA, "nodata(%s,%s)=1" % (p, janela), "WARNING"),
        _gatilho(D, C.COM_PERDA, "min(%s,%s)>%s and count(%s,%s)>=3" % (p, janela, a["perda_pct"], p, janela), "WARNING", depende=[sem]),
        _gatilho(D, C.PING_ALTO, "avg(%s,%s)>%s and count(%s,%s)>=3" % (t, janela, a["ping_ms"] / 1000, t, janela), "WARNING", depende=[sem]),
    ]
    destino = [_item(D, C.PING, "Ping: responde", type="SIMPLE", delay=cada), _item(D, C.PERDA, "Ping: perda", type="SIMPLE", delay=cada, value_type="FLOAT", units="%"),
               _item(D, C.TEMPO, "Ping: resposta", type="SIMPLE", delay=cada, value_type="FLOAT", units="s")]
    # a central é o próprio NOC; hoje só a cópia de segurança escreve nela, direto no servidor
    da_copia = dict(recebido, allowed_hosts="copia")
    central = [_item(X, C.COPIA_ESTADO, "Cópia de segurança: resultado", value_type="CHAR", **dict(da_copia, trends="0")),
               _item(X, C.COPIA_HORA, "Cópia de segurança: última que deu certo", units="unixtime", **dict(da_copia, trends="0")),
               _item(X, C.COPIA_TAMANHO, "Cópia de segurança: tamanho", units="B", **da_copia)]
    gatilhos_central = [_gatilho(X, C.COPIA_FALHOU, "last(/%s/%s)<>\"ok\"" % (X, C.COPIA_ESTADO), "AVERAGE"),
                        _gatilho(X, C.COPIA_ATRASADA, "nodata(/%s/%s,27h)=1" % (X, C.COPIA_HORA), "WARNING")]
    grupo = "Templates/NOC"

    def modelo(nome, descricao, itens, gatilhos):
        # cada gatilho de um modelo com um item só mora dentro do item
        for g in gatilhos:
            dono = next(i for i in itens if any("/%s/%s%s" % (nome, i["key"], fim) in g["expression"] for fim in ",)"))
            dono.setdefault("triggers", []).append(g)
        return {"uuid": _uuid("modelo", nome), "template": nome, "name": nome, "description": descricao, "groups": [{"name": grupo}], "items": itens}
    aviso = "Criado pelo provisionamento a partir do noc.yaml. Mudança feita à mão aqui é desfeita na próxima vez que ele rodar."
    return {"zabbix_export": {"version": "7.0", "template_groups": [{"uuid": _uuid("grupo", grupo), "name": grupo}],
                              "templates": [modelo(L, aviso, itens, gatilhos_link), modelo(D, aviso, destino, gatilhos_destino), modelo(X, aviso, central, gatilhos_central)]
                              + [modelo(n, aviso, i, g) for n, i, g in modulos.modelos(cfg, _item, _gatilho)]}}


def mudou(comparacao):
    """O Zabbix lista também peças idênticas como "updated"; só conta o que entra, sai ou fica diferente."""
    if isinstance(comparacao, list):
        return any(map(mudou, comparacao))
    if not isinstance(comparacao, dict):
        return False
    if comparacao.get("added") or comparacao.get("removed") or comparacao.get("before") != comparacao.get("after"):
        return True
    return any(mudou(v) for k, v in comparacao.items() if k not in ("before", "after"))


# ---------------------------------------------------------------- quem compara e altera
class Provisionador:
    def __init__(self, cfg, zbx, segredos=None):
        self.cfg, self.z, self.segredos, self.feito = cfg, zbx, segredos or {}, []

    def diz(self, texto):
        self.feito.append(texto)
        print("  " + texto, flush=True)

    def um(self, metodo, filtro, campos="extend", **mais):
        r = self.z.chamar(metodo, dict({"output": campos, "filter": filtro}, **mais))
        return r[0] if r else None

    def grupo(self, nome):
        g = self.um("hostgroup.get", {"name": nome}, ["groupid"])
        if g:
            return g["groupid"]
        self.diz("grupo criado: " + nome)
        return self.z.chamar("hostgroup.create", {"name": nome})["groupids"][0]

    def modelos(self):
        pacote = modelos(self.cfg)
        texto = json.dumps(pacote, ensure_ascii=False)
        regra = {"createMissing": True, "updateExisting": True}
        regras = {"template_groups": regra, "templates": regra, "items": dict(regra, deleteMissing=True), "triggers": dict(regra, deleteMissing=True)}
        if mudou(self.z.chamar("configuration.importcompare", {"format": "json", "rules": regras, "source": texto})):
            self.z.chamar("configuration.import", {"format": "json", "rules": regras, "source": texto})
            self.diz("modelos do NOC importados")
        return {m["host"]: m["templateid"] for m in self.z.chamar("template.get", {"output": ["templateid", "host"], "filter": {"host": [m["template"] for m in pacote["zabbix_export"]["templates"]]}})}

    def proxy(self, link):
        p = self.um("proxy.get", {"name": C.proxy_do(link)}, ["proxyid"])
        if p:
            return p["proxyid"]
        self.diz("proxy criado: " + C.proxy_do(link))
        return self.z.chamar("proxy.create", {"name": C.proxy_do(link), "operating_mode": 0})["proxyids"][0]

    def hosts(self):
        z, cfg, modelo = self.z, self.cfg, self.modelos()
        existem = {h["host"]: h for h in z.chamar("host.get", {"output": ["hostid", "host", "name", "status", "monitored_by", "proxyid"], "tags": [dict(MARCA, operator=1)],
                                                               "selectHostGroups": ["groupid"], "selectParentTemplates": ["templateid"], "selectInterfaces": ["interfaceid", "type", "useip", "ip", "dns"]})}
        # dois links podem trocar de nome entre si: o nome visível é único, então primeiro sai quem vai mudar
        quero, criados, mudados = {}, 0, 0
        geral = self.grupo(C.GRUPO)
        if cfg["copia"]["ligada"]:
            quero[C.HOST_CENTRAL] = (C.NOME_CENTRAL, geral, "0", modelo[C.MODELO_CENTRAL], None)
        for l in cfg["links"]:
            grupo, proxy = self.grupo(C.grupo_do_link(l)), self.proxy(l)
            quero[C.host_do_link(l)] = (C.nome_do_link(l), grupo, proxy, modelo[C.MODELO_LINK], None)
            for d in cfg["destinos"]:
                quero[C.host_do_destino(l, d)] = (C.nome_do_destino(l, d), grupo, proxy, modelo[C.MODELO_DESTINO], d["endereco"])
        macros, snmp, sem_segredo = {}, set(), {}
        for m, s in modulos.faltam_segredos(cfg, self.segredos):
            sem_segredo.setdefault(m, []).append(s)
        dono = {"roteador": C.HOST_ROTEADOR, "proxmox": C.HOST_PROXMOX, "home_assistant": C.HOST_CASA, "adguard": C.HOST_ADGUARD}
        usados = {x[0] for x in quero.values()}
        for host, m in modulos.hosts(cfg, self.segredos).items():
            nome = m["nome"]               # o Zabbix não aceita dois nomes iguais, e o servidor "Proxmox" pode estar também no mapa
            while nome in usados:
                nome += " (rede local)"
            usados.add(nome)
            quero[host] = (nome, self.grupo(m.get("grupo", C.GRUPO_REDE)), "0", modelo[m["modelo"]], m.get("endereco"))
            macros[host] = m.get("macros", [])
            if m.get("snmp"):
                snmp.add(host)
        for m, s in sem_segredo.items():
            print("  aviso: o módulo %s está no noc.yaml, mas falta %s no .env; por enquanto ele não mede" % (m, " e ".join(s)), flush=True)
            if m != "roteador":            # o roteador ainda tem o ping
                del quero[dono[m]]
        for host, h in existem.items():
            if host in quero and h["name"] != quero[host][0]:
                z.chamar("host.update", {"hostid": h["hostid"], "name": "trocando " + host})
        novos = []
        for host, (nome, grupo, proxy, mod, endereco) in quero.items():
            certo = {"name": nome, "groups": [{"groupid": grupo}], "monitored_by": int(proxy != "0"), "status": 0}
            if proxy != "0":
                certo["proxyid"] = proxy
            i = None
            if endereco:
                ip = endereco.replace(".", "").isdigit()
                i = {"useip": int(ip), "ip": endereco if ip else "", "dns": "" if ip else endereco}
            h = existem.get(host)
            if not h:
                porta = {"type": 2, "port": "161", "details": {"version": 2, "bulk": 1, "community": "{$SNMP_COMMUNITY}"}} if host in snmp else {"type": 1, "port": "10050"}
                novos.append(dict(certo, host=host, tags=[MARCA], templates=[{"templateid": mod}], interfaces=[dict(i, main=1, **porta)] if i else [], macros=macros.get(host, [])))
                continue
            if macros.get(host):           # o Zabbix não devolve segredo, então não há como comparar: grava sempre
                z.chamar("host.update", {"hostid": h["hostid"], "macros": macros[host]})
            igual = (h["name"] == nome and h["status"] == "0" and h["monitored_by"] == str(certo["monitored_by"]) and h["proxyid"] == proxy
                     and [g["groupid"] for g in h["hostgroups"]] == [grupo] and [m["templateid"] for m in h["parentTemplates"]] == [mod])
            if not igual:
                z.chamar("host.update", dict(certo, hostid=h["hostid"], templates=[{"templateid": mod}]))
            atual = h["interfaces"][0] if h["interfaces"] else None
            troca = bool(i and atual and (str(i["useip"]), i["ip"], i["dns"]) != (atual["useip"], atual["ip"], atual["dns"]))
            if troca:
                z.chamar("hostinterface.update", dict(i, interfaceid=atual["interfaceid"]))
            mudados += not igual or troca
        for n in range(0, len(novos), 50):
            z.chamar("host.create", novos[n:n + 50])
            criados += len(novos[n:n + 50])
        sobra = [h for host, h in existem.items() if host not in quero and h["status"] == "0"]
        if sobra:
            z.chamar("host.massupdate", {"hosts": [{"hostid": h["hostid"]} for h in sobra], "status": 1})
        for texto, n in (("host(s) criado(s)", criados), ("host(s) ajustado(s)", mudados), ("host(s) que saíram da lista: desativado(s), com o histórico guardado", len(sobra))):
            if n:
                self.diz("%d %s" % (n, texto))

    def proxies_que_sairam(self):
        nossos = {C.proxy_do(l) for l in self.cfg["links"]}
        for p in self.z.chamar("proxy.get", {"output": ["proxyid", "name"], "search": {"name": "noc-proxy-"}, "startSearch": True, "selectHosts": ["hostid"]}):
            if p["name"] in nossos:
                continue
            if p["hosts"]:
                self.z.chamar("host.massupdate", {"hosts": [{"hostid": h["hostid"]} for h in p["hosts"]], "monitored_by": 0, "status": 1})
            self.z.chamar("proxy.delete", [p["proxyid"]])
            self.diz("proxy de link que saiu do noc.yaml: " + p["name"])

    def dependencias(self):
        """Com o link fora, os destinos dele também somem. Sem isto seria um alerta por destino; assim é um só, o do link."""
        z, gs = self.z, {}
        for t in z.chamar("trigger.get", {"output": ["triggerid", "description"], "selectHosts": ["host"], "selectDependencies": ["triggerid"], "filter": {"description": [C.LINK_FORA, C.SEM_PING, C.SEM_LEITURA, C.APARELHO_FORA]}, "templated": False}):
            gs[(t["hosts"][0]["host"], t["description"])] = t
        faltam = []
        for l in self.cfg["links"]:
            pai = gs.get((C.host_do_link(l), C.LINK_FORA))
            for d in self.cfg["destinos"]:
                for f in (gs.get((C.host_do_destino(l, d), nome)) for nome in (C.SEM_PING, C.SEM_LEITURA)):
                    if not pai or not f or pai["triggerid"] in [x["triggerid"] for x in f["dependencies"]]:
                        continue
                    faltam.append({"triggerid": f["triggerid"], "dependencies": [{"triggerid": x["triggerid"]} for x in f["dependencies"]] + [{"triggerid": pai["triggerid"]}]})
        for n in range(0, len(faltam), 100):
            z.chamar("trigger.update", faltam[n:n + 100])
        if faltam:
            self.diz("%d alerta(s) de destino passam a esperar o alerta do link" % len(faltam))
        # com o switch fora, um alerta só: o dele
        mudam = []
        for a in self.cfg["aparelhos"]:
            f, pai = gs.get((C.host_do_aparelho(a), C.APARELHO_FORA)), gs.get((next(iter(modulos.acima_dele(self.cfg, a)), None), C.APARELHO_FORA))
            quero = [pai["triggerid"]] if pai else []
            if f and [x["triggerid"] for x in f["dependencies"]] != quero:
                mudam.append({"triggerid": f["triggerid"], "dependencies": [{"triggerid": x} for x in quero]})
        if mudam:
            # primeiro solta, depois amarra: trocar dois aparelhos de lugar passaria por uma volta, que o Zabbix recusa
            z.chamar("trigger.update", [dict(x, dependencies=[]) for x in mudam])
            z.chamar("trigger.update", mudam)
            self.diz("%d alerta(s) de aparelho passam a esperar o alerta de quem está acima" % len(mudam))

    def leitor(self, arquivo):
        """Usuário que só sabe ler. O token dele vai para um volume que só o painel e este programa enxergam."""
        z = self.z
        regras = {"ui.default_access": 0, "modules.default_access": 0, "actions.default_access": 0, "api.access": 1, "api.mode": 1, "api": LEITURA}
        papel = self.um("role.get", {"name": PAPEL}, ["roleid"], selectRules=["api"])
        if not papel:
            papel = {"roleid": z.chamar("role.create", {"name": PAPEL, "type": 3, "rules": regras})["roleids"][0]}
        elif sorted(papel["rules"]["api"]) != sorted(LEITURA):
            z.chamar("role.update", {"roleid": papel["roleid"], "rules": regras})
        grupo = self.um("usergroup.get", {"name": GRUPO_USUARIO}, ["usrgrpid"])
        gid = grupo["usrgrpid"] if grupo else z.chamar("usergroup.create", {"name": GRUPO_USUARIO, "gui_access": 3})["usrgrpids"][0]
        u = self.um("user.get", {"username": USUARIO}, ["userid"])
        if u:
            uid = u["userid"]
        else:
            uid = z.chamar("user.create", {"username": USUARIO, "passwd": secrets.token_urlsafe(32), "roleid": papel["roleid"], "usrgrps": [{"usrgrpid": gid}]})["userids"][0]
            self.diz("usuário de leitura do painel criado")
        try:
            Zabbix(z.url, arquivo.read_text(encoding="ascii").strip()).chamar("host.get", {"countOutput": True})
            return
        except (OSError, ErroZabbix):
            pass
        t = self.um("token.get", {"name": USUARIO, "userid": uid}, ["tokenid"])
        tid = t["tokenid"] if t else z.chamar("token.create", {"name": USUARIO, "userid": uid})["tokenids"][0]
        novo = arquivo.with_name("token.novo")
        novo.write_text(z.chamar("token.generate", [tid])[0]["token"], encoding="ascii")
        novo.chmod(0o444)     # o volume só é montado neste programa e no painel, que roda como outro usuário
        novo.replace(arquivo)
        self.diz("chave de leitura do painel gerada")

    def fuso(self):
        """Sem isto a hora nos avisos e na tela do Zabbix sai no fuso do contêiner, que é UTC."""
        if self.z.chamar("settings.get", {"output": ["default_timezone"]})["default_timezone"] != self.cfg["fuso"]:
            self.z.chamar("settings.update", {"default_timezone": self.cfg["fuso"]})
            self.diz("fuso do Zabbix: " + self.cfg["fuso"])

    def telegram(self, token, chat):
        z, nome = self.z, "NOC - Telegram"
        acao = self.um("action.get", {"name": nome}, ["actionid", "status"])
        if not self.cfg["telegram"]["ligado"]:
            if acao and acao["status"] == "0":
                z.chamar("action.update", {"actionid": acao["actionid"], "status": 1})
                self.diz("avisos do Telegram desligados")
            return
        if not token or not chat:
            raise ErroZabbix("telegram ligado no noc.yaml, mas faltam TELEGRAM_TOKEN e TELEGRAM_CHAT no .env")
        m = self.um("mediatype.get", {"name": "Telegram"}, ["mediatypeid", "status", "parameters"])
        if not m:
            raise ErroZabbix("este Zabbix não tem o tipo de mídia Telegram")
        novos = [dict(p, value=token) if p["name"] in ("api_token", "Token") else p for p in m["parameters"]]
        if m["status"] != "0" or novos != m["parameters"]:
            z.chamar("mediatype.update", {"mediatypeid": m["mediatypeid"], "status": 0, "parameters": novos})
            self.diz("Telegram configurado")
        admin = self.um("user.get", {"username": "Admin"}, ["userid"], selectMedias=["mediatypeid", "sendto", "active", "severity", "period"])
        midias = [x for x in admin["medias"] if x["mediatypeid"] != m["mediatypeid"]]
        minha = [x for x in admin["medias"] if x["mediatypeid"] == m["mediatypeid"]]
        if [x["sendto"] for x in minha] not in ([chat], [[chat]]):
            z.chamar("user.update", {"userid": admin["userid"], "medias": midias + [{"mediatypeid": m["mediatypeid"], "sendto": chat, "active": 0, "severity": 63, "period": "1-7,00:00-24:00"}]})
            self.diz("destino dos avisos do Telegram gravado")
        filtro = {"evaltype": 0, "conditions": [{"conditiontype": 4, "operator": 5, "value": str(self.cfg["telegram"]["gravidade_minima"])}]}
        manda = [{"operationtype": 0, "opmessage_usr": [{"userid": admin["userid"]}], "opmessage": {
            "default_msg": 0, "mediatypeid": m["mediatypeid"], "subject": "Problema: {EVENT.NAME}", "message": "Onde: {HOST.NAME}\nDesde: {EVENT.TIME} de {EVENT.DATE}"}}]
        volta = [{"operationtype": 11, "opmessage": {"default_msg": 0, "subject": "Resolvido: {EVENT.NAME}", "message": "Onde: {HOST.NAME}\nDurou: {EVENT.DURATION}"}}]
        if not acao:
            z.chamar("action.create", {"name": nome, "eventsource": 0, "esc_period": "1h", "filter": filtro, "operations": manda, "recovery_operations": volta, "pause_suppressed": 1})
            self.diz("regra de aviso do Telegram criada")
        else:
            z.chamar("action.update", {"actionid": acao["actionid"], "status": 0, "filter": filtro, "operations": manda, "recovery_operations": volta})


def entrar(url, senha, prazo=900):
    """Espera o Zabbix ficar pronto (na primeira vez ele cria o banco) e entra. Na primeira vez troca a senha de fábrica."""
    z, fim, avisou = Zabbix(url), time.monotonic() + prazo, False
    while True:
        try:
            z.chamar("apiinfo.version")
            break
        except ErroZabbix:
            if time.monotonic() > fim:
                raise
            if not avisou:
                print("esperando o Zabbix terminar de subir...", flush=True)
                avisou = True
            time.sleep(5)
    while True:
        try:
            z.token = z.chamar("user.login", {"username": "Admin", "password": senha})
            return z, False
        except ErroZabbix as e:
            erro = str(e)
        try:
            z.token = z.chamar("user.login", {"username": "Admin", "password": "zabbix"})
            break
        except ErroZabbix as e:
            if "ncorrect" in str(e) or time.monotonic() > fim:
                raise ErroZabbix("o Zabbix não aceitou a senha do .env nem a de fábrica (%s). Se você trocou a senha do Admin na tela, ponha a nova em ZABBIX_ADMIN_SENHA" % erro) from None
            time.sleep(5)            # a tela responde antes de o banco estar pronto
    eu = z.chamar("user.get", {"output": ["userid"], "filter": {"username": "Admin"}})[0]
    z.chamar("user.update", {"userid": eu["userid"], "current_passwd": "zabbix", "passwd": senha})
    z.token = z.chamar("user.login", {"username": "Admin", "password": senha})
    print("  senha de fábrica do Zabbix trocada pela do .env", flush=True)
    return z, True


def um_por_vez():
    """O provisionar e o aplicador podem subir juntos: o segundo espera o primeiro. Vale até o programa soltar ou terminar."""
    try:
        import fcntl
        f = open(Path(os.environ.get("NOC_TOKEN", "/segredos/token")).with_name("trava"), "w")
        fcntl.flock(f, fcntl.LOCK_EX)
        return f
    except (ImportError, OSError):
        return None


def provisionar():
    trava = um_por_vez()
    try:
        cfg = C.ler()
        z, primeira = entrar(os.environ.get("ZABBIX_API", "http://zabbix-web:8080/api_jsonrpc.php"), os.environ["ZABBIX_ADMIN_SENHA"])
        try:
            versao = Zabbix(z.url).chamar("apiinfo.version")
            if not versao.startswith("7.0."):
                raise ErroZabbix("este projeto foi feito para o Zabbix 7.0 e encontrou o %s" % versao)
            p = Provisionador(cfg, z, {s: os.environ.get(s, "").strip() for nomes in C.SEGREDOS.values() for s in nomes})
            if primeira:
                # o host que vem de fábrica procura um agente que não existe aqui e ficaria em alerta para sempre
                h = p.um("host.get", {"host": "Zabbix server"}, ["hostid"])
                if h:
                    z.chamar("host.update", {"hostid": h["hostid"], "status": 1})
            p.hosts()
            p.proxies_que_sairam()
            p.fuso()
            p.dependencias()
            p.telegram(os.environ.get("TELEGRAM_TOKEN", ""), os.environ.get("TELEGRAM_CHAT", ""))
            p.leitor(Path(os.environ.get("NOC_TOKEN", "/segredos/token")))
        finally:
            z.chamar("user.logout", [])
        print("Zabbix pronto: %d link(s), %d destino(s)%s" % (len(cfg["links"]), len(cfg["destinos"]), "" if p.feito else "; nada mudou"), flush=True)
    except C.ErroConfig as e:
        return "Configuração: %s" % e
    except ErroZabbix as e:
        return "Zabbix: %s" % e
    finally:
        if trava:
            trava.close()
    return ""


def vigiar(pasta, pausa=2):
    """O "aplicador": quando o bot muda a lista de destinos, põe a mudança no Zabbix e deixa o resultado ao lado, para o bot contar."""
    estado, espera = pasta / "aplicado.json", 0
    try:
        ultimo = json.loads(estado.read_text(encoding="utf-8"))
        feita = "" if ultimo["erro"] else ultimo["marca"]
    except (OSError, ValueError, KeyError, TypeError):
        feita = hashlib.sha256(b"").hexdigest()[:12]          # o bot ainda não mudou nada
    print("aplicador no ar", flush=True)
    while True:
        marca = C.do_bot()[1]
        if marca != feita and time.monotonic() >= espera:
            erro = provisionar()
            f, novo = tempfile.mkstemp(dir=pasta)
            with os.fdopen(f, "w", encoding="utf-8") as f:
                json.dump({"marca": marca, "erro": "o Zabbix não aceitou" if erro else ""}, f)
            os.chmod(novo, 0o644)
            os.replace(novo, estado)
            if erro:
                print(erro, flush=True)
                espera = time.monotonic() + 60         # tenta de novo daqui a um minuto
            else:
                feita = marca
        time.sleep(pausa)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--vigiar", action="store_true", help="fica no ar e aplica o que o bot mudar")
    if a.parse_args().vigiar:
        return vigiar(Path(os.environ["NOC_DESTINOS"]).parent)
    erro = provisionar()
    if erro:
        sys.exit(erro)


if __name__ == "__main__":
    main()
