"""Do Zabbix para o que o painel mostra. Cada função pública é uma rota da API e devolve só o que a tela usa.

Regra da casa: endereço de equipamento nunca sai daqui. Nome, estado e números, sim; IP, porta e mensagem crua do Zabbix, não.
"""
import json
import re
import threading
import time
from zoneinfo import ZoneInfo

from . import auditoria
from . import config as C
from . import contas
from .rede import Rede

IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
GRAVIDADE = ["Não classificada", "Informação", "Atenção", "Média", "Alta", "Desastre"]


class Guardado:
    """Guarda uma resposta por `validade` segundos. Uma consulta por vez; se o Zabbix falhar, vale a de antes por até `tolera` segundos.

    Passada a validade quem pede recebe a antiga na hora e a nova é buscada por trás, para a tela não esperar. Mas só até 3 vezes a
    validade: mais velha que isso, espera a nova. Com por_tras=False sempre espera: é o caso das leituras que alimentam outra resposta
    guardada, senão os atrasos se somariam e uma queda demoraria a aparecer."""

    def __init__(self, montar, validade, tolera=300, por_tras=True):
        self.montar, self.validade, self.tolera, self.folga = montar, validade, tolera, 3 * validade if por_tras else 0
        self.valor, self.em, self.trava = None, 0.0, threading.Lock()

    def _buscar(self):
        novo = self.montar()
        self.valor, self.em = novo, time.monotonic()

    def _por_tras(self):
        try:
            self._buscar()
        except Exception:  # noqa: BLE001  a resposta antiga segue valendo até `tolera`
            pass
        finally:
            self.trava.release()

    def pegar(self):
        """(valor, idade em segundos)"""
        idade = time.monotonic() - self.em if self.em else None
        if idade is not None and idade < self.validade:
            return self.valor, idade
        if idade is not None and idade < self.folga:
            if self.trava.acquire(blocking=False):
                threading.Thread(target=self._por_tras, daemon=True).start()
            return self.valor, idade
        with self.trava:
            if not self.em or time.monotonic() - self.em >= self.validade:
                try:
                    self._buscar()
                except Exception:  # noqa: BLE001
                    if not self.em or time.monotonic() - self.em >= self.tolera:
                        raise
            return self.valor, time.monotonic() - self.em


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _limpo(texto):
    return IPV4.sub("[endereço]", str(texto or ""))


class Leitor:
    def __init__(self, cfg, zabbix, relogio=time.time):
        self.cfg, self.zbx, self.agora = cfg, zabbix, relogio
        self.fuso = ZoneInfo(cfg["fuso"])
        self.passo = cfg["medicao"]["ping_a_cada"]
        self.vale = max(5 * self.passo, 300)          # leitura de ping mais velha que isso não diz nada sobre agora
        cada = cfg["medicao"]["velocidade_a_cada"] * 60
        self.vale_teste = max(3 * cada, 3 * 3600)
        self._hosts = Guardado(self._ler_hosts, 60, por_tras=False)
        self._itens = Guardado(self._ler_itens, 15, 120, por_tras=False)
        self._normal = Guardado(self._ler_normal, 1800, 86400)
        self.modulos = Rede(self, Guardado, _limpo)

    # ---------------------------------------------------------------- leituras básicas
    def _ler_hosts(self):
        return self.zbx.chamar("host.get", {
            "output": ["hostid", "host", "name", "proxyid", "maintenance_status"], "monitored_hosts": True,
            "selectHostGroups": ["groupid", "name"], "selectInterfaces": ["type", "main", "available"]})

    def _ler_itens(self):
        nossos = {h["hostid"]: h["host"] for h in self.hosts() if h["host"].startswith("noc-")}
        saida = {}
        if nossos:
            for i in self.zbx.chamar("item.get", {"output": ["itemid", "hostid", "key_", "value_type", "lastvalue", "lastclock"], "hostids": list(nossos), "monitored": True}):
                saida.setdefault(nossos[i["hostid"]], {})[i["key_"]] = i
        return saida

    def hosts(self):
        return self._hosts.pegar()[0]

    def itens(self, host):
        return self._itens.pegar()[0].get(host, {})

    def valor(self, host, chave, vale):
        """(valor, hora) do item, com valor None quando a leitura é velha demais ou nunca houve."""
        i = self.itens(host).get(chave)
        hora = int(i["lastclock"]) if i else 0
        if not hora or self.agora() - hora > vale:
            return None, hora or None
        return i["lastvalue"], hora

    def numero(self, host, chave, vale, vezes=1):
        v = _num(self.valor(host, chave, vale)[0])
        return None if v is None else v * vezes

    def historico(self, pares, desde):
        """pares: [(rótulo, host, chave)] -> {rótulo: [(clock, valor)]}, em ordem de tempo."""
        por_tipo, dono, saida = {}, {}, {r: [] for r, _, _ in pares}
        for rotulo, host, chave in pares:
            i = self.itens(host).get(chave)
            if i:
                por_tipo.setdefault(int(i["value_type"]), []).append(i["itemid"])
                dono[i["itemid"]] = rotulo
        for tipo, ids in por_tipo.items():
            for h in self.zbx.chamar("history.get", {"output": ["itemid", "clock", "value"], "history": tipo, "itemids": ids, "time_from": int(desde), "sortfield": "clock", "sortorder": "ASC"}):
                saida[dono[h["itemid"]]].append((int(h["clock"]), float(h["value"])))
        return saida

    def tendencia(self, pares, desde):
        """Médias por hora, que o Zabbix guarda por muito mais tempo: {rótulo: [(hora, média, amostras)]}."""
        dono, saida = {}, {r: [] for r, _, _ in pares}
        for rotulo, host, chave in pares:
            i = self.itens(host).get(chave)
            if i:
                dono[i["itemid"]] = rotulo
        if dono:
            for t in self.zbx.chamar("trend.get", {"output": ["itemid", "clock", "num", "value_avg"], "itemids": list(dono), "time_from": int(desde)}):
                saida[dono[t["itemid"]]].append((int(t["clock"]), float(t["value_avg"]), int(t["num"])))
        for v in saida.values():
            v.sort()
        return saida

    def _ler_normal(self):
        """Ping de costume de cada link: mediana das médias por hora dos últimos 7 dias; nas primeiras horas de uso, das leituras que houver."""
        pares = [(l["id"], C.host_do_link(l), C.LINK_PING) for l in self.cfg["links"]]
        t = self.tendencia(pares, self.agora() - 7 * 86400)
        faltam = [p for p in pares if len(t[p[0]]) < 6]
        h = self.historico(faltam, self.agora() - 6 * 3600) if faltam else {}
        return {i: contas.mediana([x[1] for x in (h[i] if i in h else t[i])]) for i, _, _ in pares}

    # ---------------------------------------------------------------- links
    def _velocidade(self, l):
        host = C.host_do_link(l)
        v = {k: self.numero(host, chave, self.vale_teste) for k, chave in C.VELOCIDADE.items() if k != "server_name"}
        v["server_name"], _ = self.valor(host, C.VELOCIDADE["server_name"], self.vale_teste)
        _, v["timestamp"] = self.valor(host, C.VELOCIDADE["download_mbps"], self.vale_teste)
        return v

    def links(self):
        normal, saida = self._normal.pegar()[0], []
        for l in self.cfg["links"]:
            host = C.host_do_link(l)
            perda = self.numero(host, C.LINK_PERDA, self.vale)
            ping = self.numero(host, C.LINK_PING, self.vale, 1000)
            no_ar = None if perda is None else perda < 100
            c = l["contratado"]
            n = normal.get(l["id"])
            v = self._velocidade(l)
            julga = l["avaliar_velocidade"] and not contas.servidor_longe(v)
            nota = contas.saude(no_ar, ping, perda, n * 1000 if n else None, v if julga else None, c)
            saida.append({"id": l["id"], "label": l["nome"], "contract": {"download_mbps": c["download"], "upload_mbps": c["upload"], "ignore_bandwidth_score": not julga} if c else {},
                          "status": {"online": no_ar, "label": "SEM LEITURA" if no_ar is None else "ONLINE" if no_ar else "FORA DO AR"},
                          "rtt": round(ping, 2) if ping is not None and no_ar else None, "loss": perda, "health": nota})
        ruins = sum(1 for x in saida if x["status"]["online"] and x["health"]["level"] in ("warning", "critical"))
        return {"summary": {"degraded_links": ruins}, "links": saida}

    def links_historico(self, horas):
        pares = []
        for l in self.cfg["links"]:
            pares += [((l["id"], "rtt"), C.host_do_link(l), C.LINK_PING), ((l["id"], "loss"), C.host_do_link(l), C.LINK_PERDA)]
        h = self.historico(pares, self.agora() - horas * 3600)

        def serie(i, campo):
            if campo == "rtt":
                return [{"clock": c, "value": round(v * 1000, 2)} for c, v in contas.reduzir(h[(i, campo)], 1000, contas.media_das_respostas)]
            return [{"clock": c, "value": v} for c, v in contas.reduzir(h[(i, campo)], 1000, max)]
        return {"hours": horas, "links": [{"id": l["id"], "label": l["nome"], "rtt": serie(l["id"], "rtt"), "loss": serie(l["id"], "loss")} for l in self.cfg["links"]]}

    def velocidade(self):
        return {"links": [dict(self._velocidade(l), id=l["id"], label=l["nome"]) for l in self.cfg["links"]]}

    def velocidade_historico(self, horas):
        campos = {"download": "download_mbps", "upload": "upload_mbps", "ping": "ping_ms"}
        pares = [((l["id"], c), C.host_do_link(l), C.VELOCIDADE[k]) for l in self.cfg["links"] for c, k in campos.items()]
        h = self.historico(pares, self.agora() - horas * 3600)
        return {"hours": horas, "links": [dict({c: [{"clock": t, "value": v} for t, v in h[(l["id"], c)]] for c in campos}, id=l["id"], label=l["nome"]) for l in self.cfg["links"]]}

    def navegacao(self):
        """Tempo até o primeiro byte de uma página, e de que ele é feito."""
        saida = []
        for l in self.cfg["links"]:
            v = {k: self.numero(C.host_do_link(l), chave, self.vale) for k, chave in C.HTTP.items()}
            t = v["ttfb_ms"]
            saida.append({"id": l["id"], "label": l["nome"], "ttfb_ms": t, "quality": "" if t is None else "ótimo" if t < 150 else "bom" if t < 400 else "lento", "breakdown": v})
        return {"links": saida}

    def link_detalhe(self, i):
        l = next((x for x in self.cfg["links"] if x["id"] == i), None)
        if not l:
            return None
        host, agora = C.host_do_link(l), self.agora()

        def medida(rotulo, unidade, chave, vale, vezes=1):
            item = self.itens(host).get(chave)
            hora = int(item["lastclock"]) if item else 0
            valor = item["lastvalue"] if hora else None
            if hora and item["value_type"] in ("0", "3"):
                valor = round(float(valor) * vezes, 3)
            return {"label": rotulo, "unit": unidade, "value": valor, "state": "missing" if not hora else "fresh" if agora - hora <= vale else "stale", "collected_at": hora or None}
        v, t = self.vale, self.vale_teste
        return {"generated_at": int(agora), "snapshot_state": "fresh", "link": {"id": i, "label": l["nome"],
                "gateway": {"metrics": {"rtt": medida("Resposta", "ms", C.LINK_PING, v, 1000), "loss": medida("Perda", "%", C.LINK_PERDA, v)}},
                "speedtest": {"metrics": {"download": medida("Download", "Mbps", C.VELOCIDADE["download_mbps"], t), "upload": medida("Upload", "Mbps", C.VELOCIDADE["upload_mbps"], t),
                                          "ping": medida("Ping do teste", "ms", C.VELOCIDADE["ping_ms"], t), "jitter": medida("Variação do ping", "ms", C.VELOCIDADE["jitter_ms"], t),
                                          "server": medida("Servidor", "", C.VELOCIDADE["server_name"], t)}},
                "http": {"target": "Página de teste do Google", "metrics": {"dns": medida("DNS", "ms", C.HTTP["dns_ms"], v), "tcp": medida("Conexão", "ms", C.HTTP["tcp_ms"], v),
                         "tls": medida("Criptografia", "ms", C.HTTP["tls_ms"], v), "wait": medida("Espera do servidor", "ms", C.HTTP["server_wait_ms"], v),
                         "ttfb": medida("Primeiro byte", "ms", C.HTTP["ttfb_ms"], v), "total": medida("Página completa", "ms", C.HTTP["total_ms"], v)}}}}

    def placar(self):
        agora = self.agora()
        campos = {"no_ar": C.LINK_NO_AR, "perda": C.LINK_PERDA, "ping": C.LINK_PING}
        pares = [((l["id"], n), C.host_do_link(l), k) for l in self.cfg["links"] for n, k in campos.items()]
        t = self.tendencia(pares, agora - 90 * 86400)
        # a hora em andamento ainda não virou tendência no Zabbix: sai das leituras
        desde = int(agora) // 3600 * 3600 - 3600
        h = self.historico(pares, desde)
        for r, pontos in h.items():
            tem, horas = {x[0] for x in t[r]}, {}
            for c, v in pontos:
                horas.setdefault(c // 3600 * 3600, []).append(v)
            t[r] += [(hora, sum(vs) / len(vs), len(vs)) for hora, vs in horas.items() if hora not in tem]
        horas = {}
        for l in self.cfg["links"]:
            i = l["id"]
            horas[i] = contas.horas_do_link(t[(i, "no_ar")], [x[:2] for x in t[(i, "perda")]], [(c, v * 1000) for c, v, _ in t[(i, "ping")]])
        return dict(contas.placar([(l["id"], l["nome"]) for l in self.cfg["links"]], horas, self.fuso, agora), timezone=self.cfg["fuso"])

    # ---------------------------------------------------------------- auditoria
    def _pausas(self, l):
        """Manutenções de uma vez só marcadas no Zabbix para o link: [(início, fim)]."""
        saida = []
        for m in self.zbx.chamar("maintenance.get", {"output": ["maintenanceid", "active_since", "active_till"], "selectTimeperiods": "extend", "selectHosts": ["host"], "selectHostGroups": ["name"]}):
            meu = any(h["host"] == C.host_do_link(l) for h in m.get("hosts", [])) or any(g["name"] in (C.GRUPO, C.grupo_do_link(l)) for g in m.get("hostgroups", []))
            for p in m.get("timeperiods", []) if meu else []:
                if p["timeperiod_type"] == "0":
                    a = max(int(p["start_date"]), int(m["active_since"]))
                    b = min(int(p["start_date"]) + int(p["period"]), int(m["active_till"]))
                    if b > a:
                        saida.append((a, b))
        return sorted(saida)

    def auditoria(self):
        agora, saida = int(self.agora()), []
        chaves = {"download": C.VELOCIDADE["download_mbps"], "upload": C.VELOCIDADE["upload_mbps"], "jitter": C.VELOCIDADE["jitter_ms"], "ping_teste": C.VELOCIDADE["ping_ms"],
                  "ping": C.LINK_PING, "perda": C.LINK_PERDA, "no_ar": C.LINK_NO_AR}
        for l in self.cfg["links"]:           # um link por consulta: são milhares de leituras e o Zabbix tem limite de memória
            s = self.historico([(k, C.host_do_link(l), chave) for k, chave in chaves.items()], agora - max(auditoria.JANELAS.values()) * 3600)
            s["ping"] = [(c, v * 1000) for c, v in s["ping"]]
            saida.append(auditoria.link(l, s, self._pausas(l), self.fuso, agora, self.passo))
        return {"generated_at": agora, "fuso": self.cfg["fuso"], "horario": auditoria.HORARIO, "metas": auditoria.METAS, "links": saida}

    # ---------------------------------------------------------------- ping dos destinos
    @staticmethod
    def _alcance(d):
        return "international" if d["lugar"] and not C.LUGARES[d["lugar"]].get("area") and not C.LUGARES[d["lugar"]]["nome"].endswith("Brasil") else "national"

    def ping(self):
        links = []
        for l in self.cfg["links"]:
            rotas = []
            for d in self.cfg["destinos"]:
                host = C.host_do_destino(l, d)
                perda, tempo = self.numero(host, C.PERDA, self.vale), self.numero(host, C.TEMPO, self.vale, 1000)
                rotas.append({"name": d["nome"], "raw_name": C.nome_do_destino(l, d), "scope": self._alcance(d), "available": None if perda is None else perda < 100,
                              "latency_ms": round(tempo, 2) if tempo else None, "loss": perda})
            links.append({"id": l["id"], "label": l["nome"], "group": C.grupo_do_link(l), "routes_count": len(rotas), "routes": rotas})
        return {"links": links}

    def ping_historico(self, horas):
        """Formato compacto: t = primeiro horário e depois as diferenças; v = ms; l = perda; lt = horários da perda quando são outros."""
        pares = [((l["id"], d["chave"], n), C.host_do_destino(l, d), k) for l in self.cfg["links"] for d in self.cfg["destinos"] for n, k in (("ms", C.TEMPO), ("perda", C.PERDA))]
        h = self.historico(pares, self.agora() - horas * 3600)

        def tempos(pontos):
            return [c - (pontos[n - 1][0] if n else 0) for n, (c, _) in enumerate(pontos)]
        links = []
        for l in self.cfg["links"]:
            rotas = []
            for d in self.cfg["destinos"]:
                ms, perda = h[(l["id"], d["chave"], "ms")], h[(l["id"], d["chave"], "perda")]
                # o Zabbix grava 0 quando ninguém respondeu: aqui vira "sem resposta", não "resposta em 0 ms"
                r = {"name": d["nome"], "raw_name": C.nome_do_destino(l, d), "scope": self._alcance(d), "t": tempos(ms), "v": [round(v * 1000, 2) if v > 0 else None for _, v in ms], "l": [v for _, v in perda]}
                if [c for c, _ in perda] != [c for c, _ in ms]:
                    r["lt"] = tempos(perda)
                rotas.append(r)
            links.append({"id": l["id"], "label": l["nome"], "routes": rotas})
        return {"hours": horas, "formato": "compacto-1", "links": links}

    # ---------------------------------------------------------------- rotas
    def rotas(self):
        saida, usados = [], {self.cfg["origem"]}
        for l in self.cfg["links"]:
            i, valores = self.itens(C.host_do_link(l)).get(C.ROTAS), []
            if i:
                for h in self.zbx.chamar("history.get", {"output": ["clock", "value"], "history": 4, "itemids": [i["itemid"]], "sortfield": "clock", "sortorder": "DESC", "limit": 8}):
                    try:
                        rotas = {k: v for k, v in json.loads(h["value"]).items() if k in C.LUGARES and all(x.split("|")[0] in C.LUGARES for x in v["p"])}
                        valores.append((int(h["clock"]), rotas))
                    except (ValueError, KeyError, TypeError, AttributeError):
                        continue
            clock, rotas = contas.ultimo_dia_de_rota(valores, self.fuso, self.agora())
            for k, v in rotas.items():
                usados |= {k} | {x.split("|")[0] for x in v["p"]}
            saida.append({"id": l["id"], "label": l["nome"], "measured_at": clock, "routes": rotas})
        return {"enabled": bool(self.cfg["medicao"]["rotas_as"]), "origin": self.cfg["origem"], "links": saida, "places": {k: {"label": C.LUGARES[k]["nome"], "lat": C.LUGARES[k]["lat"], "lon": C.LUGARES[k]["lon"]} for k in sorted(usados)}}

    # ---------------------------------------------------------------- alertas e equipamentos
    def _problemas(self, hosts):
        achados = self.zbx.chamar("problem.get", {"output": ["eventid", "objectid", "clock", "name", "severity", "acknowledged", "suppressed", "opdata"], "source": 0, "object": 0, "sortfield": ["eventid"], "sortorder": "DESC", "limit": 5000})
        if not achados:
            return []
        gatilhos = {t["triggerid"]: t["hosts"] for t in self.zbx.chamar("trigger.get", {"output": ["triggerid"], "triggerids": sorted({p["objectid"] for p in achados}), "monitored": True, "skipDependent": True, "selectHosts": ["hostid", "name"]})}
        return [{"eventid": p["eventid"], "clock": int(p["clock"]), "name": _limpo(p["name"]), "severity": int(p["severity"]), "severity_label": GRAVIDADE[int(p["severity"])], "acknowledged": p["acknowledged"] == "1",
                 "suppressed": p["suppressed"] == "1", "opdata": _limpo(p.get("opdata")), "hosts": [{"hostid": h["hostid"], "name": h["name"]} for h in gatilhos[p["objectid"]]]}
                for p in achados if p["objectid"] in gatilhos]

    def _resolvidos(self):
        agora = int(self.agora())
        abertos = self.zbx.chamar("event.get", {"output": ["eventid", "clock", "name", "severity", "r_eventid"], "source": 0, "object": 0, "value": 1, "time_from": agora - 7 * 86400, "selectHosts": ["hostid", "name"], "sortfield": ["eventid"], "sortorder": "DESC", "limit": 2000})
        fechados = {e["r_eventid"]: e for e in abertos if e["r_eventid"] != "0"}
        fins = self.zbx.chamar("event.get", {"output": ["eventid", "clock"], "eventids": list(fechados)}) if fechados else []
        lista = []
        for f in fins:
            e, fim = fechados[f["eventid"]], int(f["clock"])
            if fim >= agora - 86400 and e["hosts"]:
                lista.append({"eventid": e["eventid"], "name": _limpo(e["name"]), "severity": int(e["severity"]), "clock": int(e["clock"]), "resolved_at": fim, "duration": fim - int(e["clock"]), "hosts": e["hosts"]})
        lista.sort(key=lambda x: -x["resolved_at"])
        return {"window": 86400, "total": len(lista), "truncated": len(abertos) == 2000, "available": True, "stale": False, "items": lista[:100]}

    def visao(self):
        agora, hosts = int(self.agora()), self.hosts()
        problemas = self._problemas(hosts)
        sem_ping = {h["hostid"] for p in problemas if p["name"] in (C.SEM_PING, C.LINK_FORA, C.APARELHO_FORA) for h in p["hosts"]}
        lista, nao_respondem = [], 0
        for h in hosts:
            nosso, disp = h["host"].startswith("noc-"), [i["available"] for i in h.get("interfaces", [])]
            # nos nossos quem diz é o ping: roteador com o SNMP errado não está fora do ar
            estado = "unavailable" if h["hostid"] in sem_ping or ("2" in disp and not nosso) else "available" if "1" in disp or nosso else "unknown"
            nao_respondem += estado == "unavailable"
            lista.append({"hostid": h["hostid"], "name": h["name"], "proxyid": h.get("proxyid", "0"), "state": estado, "maintenance": h["maintenance_status"] == "1", "groups": h.get("hostgroups", []), "interfaces": []})
        proxies = []
        for p in self.zbx.chamar("proxy.get", {"output": ["proxyid", "name", "lastaccess", "operating_mode"]}):
            visto = int(p["lastaccess"] or 0)
            proxies.append({"proxyid": p["proxyid"], "name": self._nome_do_proxy(p["name"]), "lastaccess": visto, "age": agora - visto if visto else None, "online": bool(visto) and agora - visto <= 180, "operating_mode": p["operating_mode"]})
        manutencoes = [{"maintenanceid": m["maintenanceid"], "name": _limpo(m["name"]), "active_since": int(m["active_since"]), "active_till": int(m["active_till"]), "hosts": [{"hostid": h["hostid"], "name": h["name"]} for h in m.get("hosts", [])], "groups": m.get("hostgroups", [])}
                       for m in self.zbx.chamar("maintenance.get", {"output": ["maintenanceid", "name", "active_since", "active_till"], "selectHosts": ["hostid", "name"], "selectHostGroups": ["groupid", "name"]})
                       if int(m["active_since"]) <= agora <= int(m["active_till"])]
        gravidade = {str(n): sum(1 for p in problemas if p["severity"] == n) for n in range(6)}
        return {"generated_at": agora, "errors": [], "hosts": lista, "maintenances": manutencoes, "problems": problemas, "proxies": sorted(proxies, key=lambda p: p["name"]), "resolved": self._resolvidos(),
                "summary": {"problems": len(problemas), "hosts": len(lista), "hosts_unavailable": nao_respondem, "maintenances": len(manutencoes), "proxies": len(proxies), "severity": gravidade}}

    def _nome_do_proxy(self, nome):
        return next(("Medidor " + l["nome"] for l in self.cfg["links"] if C.proxy_do(l) == nome), nome)

    # ---------------------------------------------------------------- saúde do próprio NOC
    def saude(self):
        agora, checks = int(self.agora()), []

        def diz(i, rotulo, estado, texto, hora=None):
            checks.append({"id": i, "label": rotulo, "state": estado, "detail": texto, "checked_at": hora or agora})
        diz("api", "API do painel", "ok", "Serviço em execução.")
        try:
            versao = self.zbx.chamar("apiinfo.version")
            diz("zabbix", "Zabbix", "ok", "Responde, versão %s." % versao)
        except Exception:  # noqa: BLE001
            diz("zabbix", "Zabbix", "error", "O Zabbix não respondeu a esta consulta.")
            return {"generated_at": agora, "snapshot_state": "fresh", "checks": checks}
        if C.falta_aplicar():
            diz("config", "Configuração", "warn", "O noc.yaml mudou e a mudança ainda não vale por inteiro; reiniciar os contêineres não basta. Rode docker compose run --rm preparar e depois docker compose up -d --build.")
        if self.cfg["medicao"]["falta_aceite"]:
            diz("velocidade", "Teste de velocidade", "unknown", "Desligado: falta decidir sobre os termos da Ookla no noc.yaml. Veja docs/velocidade.md.")
        if self.cfg["copia"]["ligada"]:
            estado, _ = self.valor(C.HOST_CENTRAL, C.COPIA_ESTADO, 30 * 86400)
            boa, hora = self.valor(C.HOST_CENTRAL, C.COPIA_HORA, 27 * 3600)
            if estado and estado != "ok":
                diz("copia", "Cópia de segurança", "error", "A última tentativa falhou. O motivo está em docker compose logs copia.", hora)
            else:
                diz("copia", "Cópia de segurança", "ok" if boa else "warn" if hora else "unknown", "Feita e conferida nas últimas 27 horas." if boa else "A última que deu certo tem mais de 27 horas." if hora else "A primeira ainda não aconteceu.", hora)
        self.modulos.saude(diz)
        saidas = {}
        for l in self.cfg["links"]:
            host, nome = C.host_do_link(l), l["nome"]
            v, hora = self.valor(host, C.LINK_PERDA, self.vale)
            diz("ping-" + l["id"], "Ping: " + nome, "ok" if v is not None else "error" if hora else "unknown", "Medição em dia." if v is not None else "A medição parou." if hora else "Nenhuma medição chegou ainda.", hora)
            v, hora = self.valor(host, C.VIVO, 600)
            diz("coletor-" + l["id"], "Coletor: " + nome, "ok" if v is not None else "error" if hora else "unknown", "Entregando dados." if v is not None else "Parou de entregar dados." if hora else "Ainda não entregou nada.", hora)
            if self.cfg["medicao"]["velocidade_a_cada"]:
                v, hora = self.valor(host, C.VELOCIDADE["download_mbps"], self.vale_teste)
                diz("velocidade-" + l["id"], "Velocidade: " + nome, "ok" if v is not None else "warn" if hora else "unknown", "Testes em dia." if v is not None else "Nenhum teste recente." if hora else "Nenhum teste terminou ainda.", hora)
            if self.cfg["medicao"]["rotas_as"]:
                v, hora = self.valor(host, C.ROTAS, 36 * 3600)
                diz("rotas-" + l["id"], "Rotas: " + nome, "ok" if v is not None else "warn" if hora else "unknown", "Medidas nas últimas 36 horas." if v is not None else "Sem medição há mais de 36 horas; o painel mostra a última." if hora else "A primeira medição ainda não aconteceu.", hora)
            v, _ = self.valor(host, C.SAIDA, 6 * 3600)
            if v:
                saidas.setdefault(v, []).append(nome)
        if len(self.cfg["links"]) > 1:
            iguais = [ns for ns in saidas.values() if len(ns) > 1]
            conhecidas = sum(map(len, saidas.values()))
            if iguais:
                diz("saida", "Cada link sai por si", "warn", "Saem para a internet pelo mesmo endereço: " + "; ".join(" e ".join(ns) for ns in iguais) + ". Enquanto for assim, esses links estão medindo a mesma coisa. Veja docs/saida-por-link.md.")
            else:
                diz("saida", "Cada link sai por si", "ok" if conhecidas == len(self.cfg["links"]) else "unknown", "Cada link sai por um endereço diferente." if conhecidas == len(self.cfg["links"]) else "Ainda não sei por onde sai cada link.")
        return {"generated_at": agora, "snapshot_state": "fresh", "checks": checks}

    # ---------------------------------------------------------------- o que a página precisa saber antes de desenhar
    def para_a_pagina(self, demo):
        grupos = {}
        for d in self.cfg["destinos"]:
            if d["grupo"]:
                grupos.setdefault(d["grupo"], []).append(d["nome"])
        usados = {d["lugar"] for d in self.cfg["destinos"] if d["lugar"]} | {self.cfg["origem"]}
        m = self.cfg["medicao"]
        return {"nome": self.cfg["nome"], "fuso": self.cfg["fuso"], "origem": self.cfg["origem"], "demo": demo, "links": [{"id": l["id"], "nome": l["nome"], "cor": l["cor"]} for l in self.cfg["links"]],
                "servicos": [{"id": C.chave(g), "label": g, "items": nomes} for g, nomes in grupos.items()],
                "lugares": {k: {"label": C.LUGARES[k]["nome"], "lat": C.LUGARES[k]["lat"], "lon": C.LUGARES[k]["lon"], "kind": "area" if C.LUGARES[k].get("area") else "city"} for k in sorted(usados)},
                "destinos": {d["nome"]: d["lugar"] for d in self.cfg["destinos"] if d["lugar"]},
                "velocidade": {"cada_min": m["velocidade_a_cada"], "programa": {"librespeed": "LibreSpeed", "ookla": "Speedtest da Ookla"}[m["programa_velocidade"]]}, "rotas": m["rotas_as"],
                "modulos": {"trafego": any(p["link"] for p in self.modulos.portas), "rede": C.mostra_rede(self.cfg), "sinais": bool(self.cfg["sinais"]), "clima": bool(self.cfg["clima"]), "testar": self.cfg["looking_glass"]["na_tela"]}}
