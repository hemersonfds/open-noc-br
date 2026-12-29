"""Um Zabbix de mentira para a demonstração. Responde aos mesmos métodos que o painel usa, com números INVENTADOS.

Fica abaixo da API de propósito: a demonstração passa pelo mesmo código que lê o Zabbix de verdade.
Os valores saem de uma conta sobre o relógio, então a história é sempre a mesma para o mesmo instante e não precisa ser guardada.
"""
import hashlib
import json
import math
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import config as C
from .consultas import ErroConsulta, TIPOS, alvo

HORA, DIA = 3600, 86400


def _sorte(*partes):
    """Número de 0 a 1, sempre o mesmo para as mesmas partes."""
    return int.from_bytes(hashlib.blake2b(repr(partes).encode(), digest_size=6).digest(), "big") / 2 ** 48


class ZabbixDemo:
    def __init__(self, cfg, relogio=time.time):
        self.cfg, self.agora = cfg, relogio
        self.passo = cfg["medicao"]["ping_a_cada"]
        self.nascido = relogio() - 95 * DIA
        self.links = cfg["links"]
        self._hosts, self._itens, self._de = [], {}, {}
        self._montar()

    # ---------------------------------------------------------------- o que existe
    def _host(self, host, nome, grupos, link):
        hid = str(10000 + len(self._hosts))
        self._hosts.append({"hostid": hid, "host": host, "name": nome, "proxyid": str(500 + link), "maintenance_status": "0", "hostgroups": [{"groupid": str(20 + n), "name": g} for n, g in grupos], "interfaces": []})
        return hid

    def _item(self, hid, chave, tipo, conta):
        i = str(40000 + len(self._itens))
        self._itens[i] = {"itemid": i, "hostid": hid, "key_": chave, "value_type": str(tipo), "conta": conta}

    def _montar(self):
        for n, l in enumerate(self.links):
            h = self._host(C.host_do_link(l), C.nome_do_link(l), [(n + 1, C.grupo_do_link(l))], n)
            self._item(h, C.LINK_PERDA, 0, lambda t, n=n: self.perda(n, t))
            self._item(h, C.LINK_PING, 0, lambda t, n=n: self.ping(n, t))
            self._item(h, C.LINK_NO_AR, 3, lambda t, n=n: 0 if self.fora(n, t) else 1)
            for k, chave in C.VELOCIDADE.items():
                self._item(h, chave, 1 if k == "server_name" else 0, lambda t, n=n, k=k: self.velocidade(n, k, t))
            for k, chave in C.HTTP.items():
                self._item(h, chave, 0, lambda t, n=n, k=k: self.http(n, k, t))
            self._item(h, C.VIVO, 3, lambda t: int(t))
            self._item(h, C.SAIDA, 1, lambda t, n=n: "demo-%d" % n)
            self._item(h, C.ROTAS, 4, lambda t, n=n: json.dumps(self.rotas(n, t)))
            for m, d in enumerate(self.cfg["destinos"]):
                h = self._host(C.host_do_destino(l, d), C.nome_do_destino(l, d), [(n + 1, C.grupo_do_link(l))], n)
                self._item(h, C.PERDA, 0, lambda t, n=n, m=m: self.perda_destino(n, m, t))
                self._item(h, C.TEMPO, 0, lambda t, n=n, m=m: self.tempo_destino(n, m, t))
        h = self._host(C.HOST_CENTRAL, C.NOME_CENTRAL, [(0, C.GRUPO)], -500)     # sem proxy: 0
        self._item(h, C.COPIA_ESTADO, 1, lambda t: "ok")
        self._item(h, C.COPIA_HORA, 3, lambda t: int(t))
        self._item(h, C.COPIA_TAMANHO, 3, lambda t: 41_000_000 + int(t) // DIA % 7 * 300_000)
        self._modulos()
        self._por_nome = {h["host"]: h for h in self._hosts}

    def _modulos(self):
        c, g = self.cfg, [(len(self.links) + 1, C.GRUPO_REDE)]
        onda = lambda t, meio, vai, *quem: round(meio + vai * math.sin(t / 7000 + 9 * _sorte(*quem)) + vai * 0.5 * (_sorte("onda", quem, int(t) // 60) - 0.5), 2)  # noqa: E731

        def ping(h, quem, ms):
            self._item(h, C.PERDA, 0, lambda t: 100 if self.aparelho_fora(quem, t) else 33.333 if _sorte("pa", quem, int(t) // 60) < 0.002 else 0)
            self._item(h, C.TEMPO, 0, lambda t: 0 if self.aparelho_fora(quem, t) else round(ms * (0.8 + 0.5 * _sorte("ta", quem, int(t) // 60)) / 1000, 6))
        if c["roteador"]:
            h = self._host(C.HOST_ROTEADOR, c["roteador"]["nome"], g, -500)
            ping(h, "roteador", 0.6)
            for chave, conta in ((C.R_CPU, lambda t: onda(t, 17, 6, "cpu")), (C.R_MEMORIA, lambda t: onda(t, 38, 2, "mem")), (C.R_LIGADO, lambda t: 41 * DIA + int(t) % (30 * DIA)),
                                 (C.R_CONEXOES, lambda t: int(onda(t, 5200, 1400, "con"))), (C.R_CONEXOES_MAX, lambda t: 200000)):
                self._item(h, chave, 0, conta)
            for n, p in enumerate(c["roteador"]["portas"]):
                for s in ("entrada", "saida"):
                    self._item(h, C.porta(p, s), 0, lambda t, p=p, s=s: self.trafego(p, s, t))
                self._item(h, C.porta(p, "estado"), 3, lambda t: 1)
                self._item(h, C.porta(p, "erros_entrada"), 3, lambda t, n=n: 3 if n == 1 and _sorte("erro", int(t) // 60) < 0.01 else 0)
                self._item(h, C.porta(p, "erros_saida"), 3, lambda t: 0)
        for a in c["aparelhos"]:
            if a["endereco"]:
                ping(self._host(C.host_do_aparelho(a), a["nome"], g, -500), a["id"], 3.5 if a["sem_fio"] else 0.7)
        if c["proxmox"]:
            h = self._host(C.HOST_PROXMOX, c["proxmox"]["nome"], g, -500)
            self._item(h, C.P_TUDO, 4, lambda t: json.dumps(self.proxmox(onda, t), ensure_ascii=False))
            self._item(h, C.P_FORA, 0, lambda t: 0)
        if c["nobreak"]:
            h = self._host(C.HOST_NOBREAK, c["nobreak"]["nome"], g, -500)
            for k, tipo, conta in (("estado", 1, lambda t: "OL CHRG"), ("bateria", 0, lambda t: 97), ("autonomia", 0, lambda t: 2280 + int(60 * onda(t, 0, 2, "aut"))), ("carga", 0, lambda t: onda(t, 31, 3, "ups")),
                                   ("entrada", 0, lambda t: onda(t, 222, 3, "volt")), ("saida", 0, lambda t: 220.0), ("potencia", 0, lambda t: onda(t, 280, 25, "ups"))):
                self._item(h, C.nut(k), tipo, conta)
        if c["home_assistant"]:
            h = self._host(C.HOST_CASA, C.NOME_CASA, g, -500)
            meio = {"W": (190, 45), "°C": (24.5, 1.6), "%": (52, 6), "V": (221, 3)}
            for s in c["home_assistant"]["sensores"]:
                self._item(h, C.sensor(s), 0, lambda t, s=s: onda(t, *meio.get(s["unidade"], (10, 2)), "casa", s["chave"]))
        if c["adguard"]:
            h = self._host(C.HOST_ADGUARD, c["adguard"]["nome"], g, -500)
            for k, conta in ((C.A_CONSULTAS, lambda t: int(onda(t, 48000, 2500, "dns"))), (C.A_BLOQUEADAS, lambda t: int(onda(t, 48000, 2500, "dns") * 0.137)), (C.A_TEMPO, lambda t: onda(t, 14, 3, "dnst")), (C.A_PROTECAO, lambda t: 1)):
                self._item(h, k, 0, conta)
        if c["clima"]:
            h = self._host(C.HOST_CLIMA, "Clima", g, -500)
            self._item(h, C.T_TUDO, 4, lambda t: json.dumps(self.clima(t)))
            self._item(h, C.T_TEMPERATURA, 0, lambda t: self.clima(t)["temperatura"])
        g = [(len(self.links) + 2, C.GRUPO_SINAIS)]
        meio = {"fibra": {"rx": (-19.4, 0.3), "tx": (2.3, 0.1)}, "cabo": {"rx": (3.1, 0.6), "snr": (38.2, 0.5), "tx": (44.5, 0.8), "canais": (24, 0), "canais_tx": (4, 0), "erros": (4, 3)},
                "movel": {"rsrp_4g": (-99, 4), "rsrq_4g": (-11, 1.2), "sinr_4g": (9, 3), "rsrp": (-92, 4), "rsrq": (-10.5, 1), "sinr": (14, 3), "temperatura": (46, 2)}, "satelite": {"ping": (31, 5), "perda": (0.2, 0.2), "obstrucao": (0.3, 0.1)}}
        diz = {"banda": "n3", "banda_4g": "B3+B7", "estado": C.CONECTADA, "avisos": C.SEM_AVISO}
        for s in c["sinais"]:
            h = self._host(C.host_do_sinal(s), "Sinal - " + s["nome"], g, -500)
            self._item(h, C.SITUACAO, 1, lambda t: "ok")
            tem = s.get("medidas") or {**C.MEDIDAS[s["tipo"]], **C.TEXTOS[s["tipo"]]}
            for k in tem:
                if k in diz:
                    self._item(h, C.medida(k), 1, lambda t, k=k: diz[k])
                elif k in meio[s["tipo"]]:
                    self._item(h, C.medida(k), 0, lambda t, k=k, s=s: abs(int(onda(t, *meio[s["tipo"]][k], s["link"], k))) if k in ("canais", "canais_tx", "erros") else onda(t, *meio[s["tipo"]][k], s["link"], k))

    def clima(self, t):
        """Um dia de sol com pancada no fim da tarde, sempre igual, na hora do fuso escolhido."""
        local = datetime.fromtimestamp(t, ZoneInfo(self.cfg["fuso"]))
        zero = local.replace(hour=0, minute=0, second=0, microsecond=0)
        graus = lambda h: round(22.5 + 5.5 * math.sin((h - 9) / 24 * 2 * math.pi), 1)  # noqa: E731
        chove = lambda h: {17: 2.4, 18: 5.1, 19: 1.2}.get(int(h) % 24, 0)  # noqa: E731
        h = local.hour + local.minute / 60
        return {"temperatura": graus(h), "sensacao": round(graus(h) + 0.8, 1), "umidade": int(88 - 3.2 * (graus(h) - 17)), "chuva": round(chove(h) / 4, 1), "vento": 9.0, "rajada": 21.0, "codigo": 81 if chove(h) else 2, "dia": int(6 <= h < 18),
                "minima": 17.0, "maxima": 28.0, "chuva_do_dia": 8.7, "horas": [[(zero + timedelta(hours=n)).strftime("%Y-%m-%dT%H:00"), graus(n % 24), chove(n)] for n in range(48)]}

    def aparelho_fora(self, quem, t):
        """Só um aparelho falha, por 40 minutos a cada 6 horas: o último da lista que tem ping."""
        com_ping = [a["id"] for a in self.cfg["aparelhos"] if a["endereco"]]
        return bool(com_ping) and quem == com_ping[-1] and t % (6 * HORA) < 2400

    def trafego(self, p, s, t):
        """Bits por segundo. A porta sem link leva a soma dos links, com a direção trocada: o que entra da internet sai para a casa."""
        if not p["link"]:
            outro = "saida" if s == "entrada" else "entrada"
            return sum(self.trafego(x, outro, t) or 0 for x in self.cfg["roteador"]["portas"] if x["link"])
        n = next(i for i, l in enumerate(self.links) if l["id"] == p["link"])
        if self.fora(n, t):
            return 0
        c = self.links[n]["contratado"] or {"download": 180, "upload": 22}
        dia = 0.35 + 0.65 * max(0, math.sin((t % DIA) / DIA * 2 * math.pi - 2.1 + 0.4 * n))
        uso = (0.16, 0.07, 0.1, 0.015)[n % 4] * dia * (0.4 + 1.5 * _sorte("tr", n, s, int(t) // 60) ** 2)
        return int(c["download" if s == "entrada" else "upload"] * 1e6 * uso * (1 if s == "entrada" else 0.7))

    @staticmethod
    def proxmox(onda, t):
        G, saida = 2 ** 30, []
        for no, mem, cpu in (("servidor-1", 64, 22), ("servidor-2", 32, 11)):
            saida.append({"tipo": "node", "nome": no, "no": no, "estado": "online", "cpu": onda(t, cpu, 5, no), "mem": int(mem * G * onda(t, 0.58, 0.02, no, "m")), "mem_total": mem * G, "disco": 0, "disco_total": 0, "ligado": 63 * DIA + int(t) % DIA, "dividido": 0})
        for no, tipo, nome, liga, mem, uso in (("servidor-1", "qemu", "arquivos", 1, 8, 0.6), ("servidor-1", "qemu", "sistema-da-loja", 1, 16, 0.7), ("servidor-1", "lxc", "site", 1, 2, 0.35), ("servidor-2", "lxc", "impressao", 1, 1, 0.4),
                                               ("servidor-2", "qemu", "copias", 1, 4, 0.5), ("servidor-2", "qemu", "testes", 0, 4, 0)):
            saida.append({"tipo": tipo, "nome": nome, "no": no, "estado": "running" if liga else "stopped", "cpu": onda(t, 6, 3, nome) if liga else 0, "mem": int(mem * G * uso), "mem_total": mem * G, "disco": 0, "disco_total": 0,
                          "ligado": 20 * DIA + int(t) % DIA if liga else 0, "dividido": 0})
        for no, nome, uso, total, dividido in (("servidor-1", "local", 0.31, 200, 0), ("servidor-2", "local", 0.24, 200, 0), ("servidor-1", "dados", 0.67, 1800, 1), ("servidor-2", "dados", 0.67, 1800, 1), ("servidor-2", "copias", 0.83, 4000, 0)):
            saida.append({"tipo": "storage", "nome": nome, "no": no, "estado": "available", "cpu": None, "mem": 0, "mem_total": 0, "disco": int(total * G * uso), "disco_total": total * G, "ligado": 0, "dividido": dividido})
        return saida

    # ---------------------------------------------------------------- como cada coisa se comporta
    def base(self, n):
        """Ping de costume, em segundos: cada link tem o seu."""
        return (0.009, 0.016, 0.021, 0.042, 0.03)[n % 5] + 0.002 * (n // 5)

    def fora(self, n, t):
        """O segundo link cai 25 minutos num dia sim, outro não; os demais, poucos minutos de vez em quando."""
        dia, seg = divmod(t, DIA)
        if n % 5 == 1 and dia % 2 == 0:
            ini = 6 * HORA + _sorte("queda", n, dia) * 14 * HORA
            return ini <= seg < ini + 1500
        if _sorte("curta", n, dia) < 0.12:
            ini = _sorte("hora", n, dia) * 23 * HORA
            return ini <= seg < ini + 300
        return False

    def perda(self, n, t):
        if self.fora(n, t):
            return 100
        ruim = 0.04 if n % 5 == 4 else 0.003
        return 33.333 if _sorte("perda", n, int(t) // self.passo) < ruim else 0

    def ping(self, n, t):
        if self.fora(n, t):
            return None
        onda = 1 + 0.12 * math.sin(t / 9000 + n) + 0.25 * (_sorte("ping", n, int(t) // self.passo) - 0.4)
        return round(self.base(n) * onda, 6)

    def velocidade(self, n, campo, t):
        if self.fora(n, t):
            return None
        c = self.links[n]["contratado"] or {"download": 180, "upload": 22}
        pico = 1 - 0.18 * max(0, math.sin((t % DIA) / DIA * 2 * math.pi - 0.6)) * (n % 3)
        s = _sorte("vel", n, campo, int(t) // HORA)
        if campo == "server_name":
            return "Servidor de demonstração"
        if campo == "ping_ms":
            return round(self.base(n) * 1000 * (1.05 + 0.3 * s), 1)
        if campo == "jitter_ms":
            return round(0.2 + 2 * s * (1 + n % 5), 1)
        return round(c["download" if campo == "download_mbps" else "upload"] * pico * (0.9 + 0.09 * s), 1)

    def http(self, n, campo, t):
        if self.fora(n, t):
            return None
        ms, s = self.base(n) * 1000, 0.9 + 0.3 * _sorte("http", n, campo, int(t) // 60)
        partes = {"dns_ms": 1.5, "tcp_ms": ms, "tls_ms": 2.1 * ms + 8, "server_wait_ms": 1.2 * ms + 4}
        if campo in partes:
            return round(partes[campo] * s, 2)
        return round((sum(partes.values()) + (1 if campo == "total_ms" else 0)) * s, 2)

    @staticmethod
    def _entre(x, y):
        """Distância em km entre dois lugares do catálogo."""
        o, l = C.LUGARES[x], C.LUGARES[y]
        a, b = math.radians(o["lat"]), math.radians(l["lat"])
        c = math.sin(a) * math.sin(b) + math.cos(a) * math.cos(b) * math.cos(math.radians(o["lon"] - l["lon"]))
        return 6371 * math.acos(max(-1, min(1, c)))

    def _km(self, d):
        sem_cidade = not d["lugar"] or C.LUGARES[d["lugar"]].get("area")
        return 60 if sem_cidade else self._entre(self.cfg["origem"], d["lugar"])

    def problema_destino(self, n, m, t):
        """'fora', 'lento' ou ''. Um destino caído em um link só e outro lento em outro, para a tela ter o que mostrar."""
        total, seg = len(self.cfg["destinos"]), int(t)
        if n == min(1, len(self.links) - 1) and m == (seg // (4 * HORA) * 7 + 2) % total and seg % (4 * HORA) > 1500:
            return "fora"
        if n == len(self.links) - 1 and m == (seg // (3 * HORA) * 5 + 3) % total and seg % (3 * HORA) > 1.2 * HORA:
            return "lento"
        return ""

    def perda_destino(self, n, m, t):
        if self.fora(n, t) or self.problema_destino(n, m, t) == "fora":
            return 100
        return 33.333 if _sorte("pd", n, m, int(t) // self.passo) < 0.002 else 0

    def tempo_destino(self, n, m, t):
        if self.perda_destino(n, m, t) == 100:
            return 0
        volta = self.base(n) + self._km(self.cfg["destinos"][m]) * (1.35 + (0.35 if self._km(self.cfg["destinos"][m]) > 3000 else 1.9) * _sorte("rota", n, m)) / 100000
        if self.problema_destino(n, m, t) == "lento":
            volta = volta * 2.2 + 0.06
        return round(volta * (0.98 + 0.08 * _sorte("td", n, m, int(t) // self.passo)), 6)

    def rotas(self, n, t):
        saida, o = {}, self.cfg["origem"]
        meios = [x for x in ("miami", "nova-york", "lisboa", "londres", "singapura") if x != o]
        for m, d in enumerate(self.cfg["destinos"]):
            if not d["rota"]:
                continue
            longe = self._km(d) > 5000
            perto = sorted(meios, key=lambda x: self._entre(o, x) + self._entre(x, d["lugar"]))[:2]
            p = [o] + ([perto[(n + m) % 2]] if longe else []) + [d["lugar"]]
            p = [x for k, x in enumerate(p) if x not in p[:k]]
            if longe and (n + m) % 4 == 0:
                p[-1] += "|?"
            saida[d["lugar"]] = {"p": p, "ms": round(self.tempo_destino(n, m, t) * 1000) or round(self._km(d) / 70), "d": d["nome"]}
        return saida

    # ---------------------------------------------------------------- séries
    def _instantes(self, item, de, ate):
        chave = item["key_"]
        if chave in C.VELOCIDADE.values():
            passo = max(1, self.cfg["medicao"]["velocidade_a_cada"]) * 60
            desvio = 7 * 60 * (int(item["hostid"]) % 5)
        elif chave.startswith(("noc.sinal", "noc.clima")):
            passo, desvio = 300 if chave.startswith("noc.sinal") else 900, int(item["itemid"]) % 60
        elif chave.startswith(("noc.roteador", "noc.proxmox", "noc.nobreak", "noc.sensor", "noc.adguard")):
            passo, desvio = 60, int(item["itemid"]) % 60
        elif chave == C.ROTAS or item["hostid"] == self._por_nome[C.HOST_CENTRAL]["hostid"]:
            passo, desvio = DIA, 8 * HORA
        else:
            passo, desvio = self.passo, int(item["itemid"]) % self.passo
        t = (int(max(de, self.nascido)) - desvio) // passo * passo + desvio
        while t <= ate:
            if t >= de:
                yield t
            t += passo

    def _valores(self, item, de, ate):
        for t in self._instantes(item, de, ate):
            v = item["conta"](t)
            if v is not None:
                yield t, v

    def _ultimo(self, item):
        agora = self.agora()
        for janela in (300, 3 * HORA, 30 * HORA):
            v = list(self._valores(item, agora - janela, agora))
            if v:
                return v[-1]
        return 0, ""

    # ---------------------------------------------------------------- os métodos da API
    def chamar(self, metodo, params=None):
        return getattr(self, "_" + metodo.replace(".", "_"))(params or {})

    def _apiinfo_version(self, _):
        return "7.0 de demonstração"

    def _host_get(self, _):
        return self._hosts

    def _item_get(self, p):
        quero, saida = set(p["hostids"]), []
        for i in self._itens.values():
            if i["hostid"] in quero:
                c, v = self._ultimo(i)
                saida.append({"itemid": i["itemid"], "hostid": i["hostid"], "key_": i["key_"], "value_type": i["value_type"], "lastvalue": str(v), "lastclock": str(c)})
        return saida

    def _history_get(self, p):
        agora, saida = self.agora(), []
        de = p.get("time_from", agora - 8 * DIA)
        for i in p["itemids"]:
            saida += [{"itemid": i, "clock": str(t), "value": str(v)} for t, v in self._valores(self._itens[i], de, agora)]
        saida.sort(key=lambda x: int(x["clock"]), reverse=p.get("sortorder") == "DESC")
        return saida[:p["limit"]] if "limit" in p else saida

    def _trend_get(self, p):
        """Médias por hora, tiradas de 6 instantes de cada hora: basta para a demonstração e abre rápido."""
        fim, saida = int(self.agora()) // HORA * HORA, []
        for i in p["itemids"]:
            conta, hora = self._itens[i]["conta"], int(max(p["time_from"], self.nascido)) // HORA * HORA
            while hora < fim:
                vs = [v for v in (conta(hora + 300 + 600 * k) for k in range(6)) if v is not None]
                if vs:
                    saida.append({"itemid": i, "clock": str(hora), "num": str(HORA // self.passo), "value_avg": str(sum(vs) / len(vs))})
                hora += HORA
        return saida

    def _eventos(self, desde):
        """Alertas tirados do comportamento de cada um: [(inicio, fim ou None, gatilho, nome, gravidade, host)]."""
        agora = int(self.agora())
        def varre(ident, host, nome, gravidade, ruim, passo=300):
            ini, t = None, int(desde) // passo * passo
            while t <= agora:
                r = ruim(t)
                if r and ini is None:
                    ini = t
                elif not r and ini is not None:
                    yield ini, t, ident, nome, gravidade, host
                    ini = None
                t += passo
            if ini is not None:
                yield ini, None, ident, nome, gravidade, host
        for n, l in enumerate(self.links):
            yield from varre("L%d" % n, self._por_nome[C.host_do_link(l)], C.LINK_FORA, 5, lambda t, n=n: self.fora(n, t))
            for m, d in enumerate(self.cfg["destinos"]):
                h = self._por_nome[C.host_do_destino(l, d)]
                for tipo, nome, g in (("fora", C.SEM_PING, 4), ("lento", C.PING_ALTO, 2)):
                    if n in (min(1, len(self.links) - 1), len(self.links) - 1):
                        yield from varre("%s%d.%d" % (tipo[0], n, m), h, nome, g, lambda t, n=n, m=m, tipo=tipo: self.problema_destino(n, m, t) == tipo)

        com_ping = [a for a in self.cfg["aparelhos"] if a["endereco"]]
        for a in com_ping[-1:]:
            yield from varre("A" + a["id"], self._por_nome[C.host_do_aparelho(a)], C.APARELHO_FORA, 3, lambda t: self.aparelho_fora(a["id"], t))

    @staticmethod
    def _eid(ini, ident):
        return str(int(ini) * 1000 + int(_sorte(ident) * 999))

    def _problem_get(self, _):
        return [{"eventid": self._eid(a, i), "objectid": i, "clock": str(a), "name": nome, "severity": str(g), "acknowledged": "0", "suppressed": "0", "opdata": ""} for a, b, i, nome, g, h in self._eventos(self.agora() - 8 * HORA) if b is None]

    def _trigger_get(self, p):
        abertos = {i: h for _, b, i, _, _, h in self._eventos(self.agora() - 8 * HORA) if b is None}
        return [{"triggerid": i, "hosts": [{"hostid": abertos[i]["hostid"], "name": abertos[i]["name"]}]} for i in p["triggerids"] if i in abertos]

    def _event_get(self, p):
        fechados = [e for e in self._eventos(self.agora() - 30 * HORA) if e[1]]
        if "eventids" in p:
            quero = set(p["eventids"])
            return [{"eventid": e, "clock": str(b)} for a, b, i, _, _, _ in fechados for e in [self._eid(b, i + "fim")] if e in quero]
        return [{"eventid": self._eid(a, i), "clock": str(a), "name": nome, "severity": str(g), "r_eventid": self._eid(b, i + "fim"), "hosts": [{"hostid": h["hostid"], "name": h["name"]}]} for a, b, i, nome, g, h in fechados]

    def _proxy_get(self, _):
        return [{"proxyid": str(500 + n), "name": C.proxy_do(l), "lastaccess": str(int(self.agora()) - 2 - n), "operating_mode": "0"} for n, l in enumerate(self.links)]

    def _maintenance_get(self, _):
        a = int(self.agora()) // DIA * DIA
        h = self._hosts[0]
        return [{"maintenanceid": "1", "name": "Troca de cabo (exemplo)", "active_since": str(a - DIA), "active_till": str(a + DIA), "hosts": [{"hostid": h["hostid"], "host": h["host"], "name": h["name"]}], "hostgroups": [],
                 "timeperiods": [{"timeperiod_type": "0", "start_date": str(a - 6 * HORA), "period": "1800"}]}]


class ConsultasDemo:
    """O looking glass da demonstração: não testa nada, inventa o resultado a partir do que foi escrito."""

    def __init__(self, cfg, relogio=time.time):
        self.cfg, self.agora, self.pedidos = cfg, relogio, {}

    def pedir(self, tipo, endereco, links=None):
        if tipo not in TIPOS:
            raise ErroConsulta("pedido inválido")
        i = str(len(self.pedidos) % 200)         # guarda só os últimos
        self.pedidos[i] = (tipo, alvo(endereco), self.agora())
        return i

    def resultado(self, i):
        if i not in self.pedidos:
            raise ErroConsulta("esse teste não existe mais")
        tipo, quem, desde = self.pedidos[i]
        links = [self._link(tipo, quem, n, l["id"]) if self.agora() - desde > 1.5 + n else {"id": l["id"], "estado": "medindo"} for n, l in enumerate(self.cfg["links"])]
        return {"tipo": tipo, "pronto": all(l["estado"] == "pronto" for l in links), "links": links}

    @staticmethod
    def _link(tipo, quem, n, link):
        ms = round(4 + 130 * _sorte("lg", quem) ** 2 + (0, 5, 9, 34)[n % 4] + 4 * _sorte("lg", quem, n), 1)
        if tipo == "ping":
            return {"id": link, "estado": "pronto", "perda": 0, "min": round(ms * 0.94, 1), "media": ms, "max": round(ms * 1.13, 1)}
        nomes = ["", "borda-%d.provedor.example" % (n + 1), "", "nucleo-%d.transito.example" % (n + 3), "troca.example", quem if not quem[0].isdigit() else ""]
        saltos = [{"n": 1, "situacao": "interno", "ms": 0.6, "perda": 0}]
        for k, nome in enumerate(nomes[1:], 2):
            saltos.append({"n": k, "nome": nome, "ms": round(ms * k / 6, 1), "perda": 0} if nome or k == 6 else {"n": k, "situacao": "mudo"})
        saltos[-1]["destino"] = True
        return {"id": link, "estado": "pronto", "chegou": True, "media": ms, "saltos": saltos}
