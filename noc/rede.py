"""Módulos opcionais, do lado do painel: tráfego e volume por link, roteador, aparelhos, Proxmox, nobreak e Home Assistant.

Vale a regra da casa: endereço, nome de placa e entidade não saem daqui, só o nome que a pessoa deu, o estado e os números.
"""
import json
from datetime import datetime

from . import config as C
from . import contas

VALE = 300                 # leitura mais velha que isso não diz nada sobre agora
HORA = 3600
ESTADO_NUT = {"OL": "Na tomada", "OB": "Na bateria", "LB": "Bateria no fim", "RB": "Pede bateria nova", "CHRG": "Carregando", "DISCHRG": "Descarregando", "BYPASS": "Em bypass",
              "CAL": "Calibrando", "OFF": "Desligado", "OVER": "Sobrecarregado", "TRIM": "Baixando a tensão", "BOOST": "Subindo a tensão", "FSD": "Desligando"}
RUINS, ATENCAO = {"LB", "OFF", "OVER", "FSD"}, {"OB", "RB", "BYPASS", "CAL"}


def bytes_por_hora(tendencia, historico, passo=60):
    """{hora: bytes} de um item em bits por segundo.

    tendencia: [(hora, média, leituras)]; historico: leituras das horas que ainda não viraram tendência. Hora com leitura pela metade
    conta só o tempo medido: o que passou com o NOC desligado não é inventado."""
    saida = {h: media / 8 * min(HORA, n * passo) for h, media, n in tendencia}
    abertas = {}
    for c, v in historico:
        abertas.setdefault(c // HORA * HORA, []).append(v)
    for h, vs in abertas.items():
        if h not in saida:
            saida[h] = sum(vs) / len(vs) / 8 * min(HORA, len(vs) * passo)
    return saida


class Rede:
    def __init__(self, leitor, guardado, limpo):
        self.L, self.cfg, self.limpo = leitor, leitor.cfg, limpo
        self.portas = self.cfg["roteador"]["portas"] if self.cfg["roteador"] else []
        self._volume = guardado(self._ler_volume, 300, HORA)
        self._erros = guardado(self._ler_erros, 300, HORA)
        self._sensores = guardado(self._ler_sensores, 300, HORA)

    def _n(self, host, chave, vale=VALE, vezes=1, casas=1):
        v = self.L.numero(host, chave, vale, vezes)
        return None if v is None else round(v, casas)

    def _ping(self, host):
        perda, ms = self._n(host, C.PERDA, self.L.vale), self._n(host, C.TEMPO, self.L.vale, 1000, 2)
        return {"estado": "sem_leitura" if perda is None else "fora" if perda >= 100 else "atencao" if perda > 0 else "ok", "ms": ms if perda is not None and perda < 100 and ms else None, "perda": perda}

    def _porta(self, p):
        e = self._n(C.HOST_ROTEADOR, C.porta(p, "estado"))
        return {"nome": p["nome"], "link": p["link"], "ligada": None if e is None else e == 1, "entrada_bps": self._n(C.HOST_ROTEADOR, C.porta(p, "entrada"), casas=0), "saida_bps": self._n(C.HOST_ROTEADOR, C.porta(p, "saida"), casas=0)}

    # ---------------------------------------------------------------- tráfego
    def _ler_volume(self):
        agora = self.L.agora()
        hoje = datetime.fromtimestamp(agora, self.L.fuso).replace(hour=0, minute=0, second=0, microsecond=0)
        mes = int(hoje.replace(day=1).timestamp())
        pares = [((p["link"], s), C.HOST_ROTEADOR, C.porta(p, s)) for p in self.portas if p["link"] for s in ("entrada", "saida")]
        t = self.L.tendencia(pares, mes)
        h = self.L.historico(pares, max(mes, int(agora) // HORA * HORA - HORA))
        saida = {}
        for r, _, _ in pares:
            por_hora = bytes_por_hora(t[r], h[r])
            saida[r] = {"mes": round(sum(por_hora.values())) if por_hora else None, "hoje": round(sum(v for c, v in por_hora.items() if c >= hoje.timestamp())) if por_hora else None, "desde": min(por_hora) if por_hora else None}
        return {"mes": mes, "itens": saida}

    def trafego(self):
        """Na porta de um link, o que entra no roteador é download."""
        dos_links = [p for p in self.portas if p["link"]]
        pares = [((p["link"], s), C.HOST_ROTEADOR, C.porta(p, s)) for p in dos_links for s in ("entrada", "saida")]
        h, volume = self.L.historico(pares, self.L.agora() - HORA), self._volume.pegar()[0]
        contratado = {l["id"]: l["contratado"] for l in self.cfg["links"]}
        links = []
        for p in dos_links:
            i, c = p["link"], contratado[p["link"]]
            lados = {nome: {"agora_bps": self._n(C.HOST_ROTEADOR, C.porta(p, s), casas=0), "hora": [[t, round(v)] for t, v in contas.reduzir(h[(i, s)], 90)],
                            "hoje": volume["itens"][(i, s)]["hoje"], "mes": volume["itens"][(i, s)]["mes"], "contratado_mbps": c[nome] if c else None} for nome, s in (("download", "entrada"), ("upload", "saida"))}
            desde = [volume["itens"][(i, s)]["desde"] for s in ("entrada", "saida") if volume["itens"][(i, s)]["desde"]]
            links.append(dict(lados, id=i, ligada=self._porta(p)["ligada"], desde=min(desde) if desde and min(desde) >= volume["mes"] + HORA else None))
        return {"generated_at": int(self.L.agora()), "mes": volume["mes"], "links": links}

    # ---------------------------------------------------------------- roteador e aparelhos
    def _ler_erros(self):
        pares = [((p["chave"], s), C.HOST_ROTEADOR, C.porta(p, s)) for p in self.portas for s in ("erros_entrada", "erros_saida")]
        h = self.L.historico(pares, self.L.agora() - 86400) if pares else {}
        return {p["chave"]: int(sum(v for s in ("erros_entrada", "erros_saida") for _, v in h[(p["chave"], s)])) if h[(p["chave"], "erros_entrada")] else None for p in self.portas}

    def _roteador(self):
        r, erros = self.cfg["roteador"], self._erros.pegar()[0]
        H = C.HOST_ROTEADOR
        return dict(self._ping(H), nome=r["nome"], cpu=self._n(H, C.R_CPU), memoria=self._n(H, C.R_MEMORIA), ligado_s=self._n(H, C.R_LIGADO, casas=0), conexoes=self._n(H, C.R_CONEXOES, casas=0),
                    conexoes_max=self._n(H, C.R_CONEXOES_MAX, 3 * HORA, casas=0), portas=[dict(self._porta(p), erros_24h=erros[p["chave"]]) for p in r["portas"]])

    def _aparelho(self, a):
        return dict(self._ping(C.host_do_aparelho(a)) if a["endereco"] else {"estado": "sem_ping", "ms": None, "perda": None}, id=a["id"], nome=a["nome"], tipo=a["tipo"], liga_em=a["liga_em"], por=a["por"], sem_fio=a["sem_fio"])

    # ---------------------------------------------------------------- servidor e energia
    def _proxmox(self):
        saida, vistos = {"nome": self.cfg["proxmox"]["nome"], "lido_em": None, "servidores": [], "maquinas": [], "discos": []}, set()
        i = self.L.itens(C.HOST_PROXMOX).get(C.P_TUDO)
        h = self.L.zbx.chamar("history.get", {"output": ["clock", "value"], "history": 4, "itemids": [i["itemid"]], "sortfield": "clock", "sortorder": "DESC", "limit": 1}) if i else []
        if not h or self.L.agora() - int(h[0]["clock"]) > 2 * VALE:
            saida["lido_em"] = int(h[0]["clock"]) if h else None
            return saida
        saida["lido_em"], saida["em_dia"] = int(h[0]["clock"]), True
        for x in json.loads(h[0]["value"]):
            x["nome"], x["no"] = self.limpo(x["nome"]), self.limpo(x["no"])
            if x["tipo"] == "node":
                saida["servidores"].append({"nome": x["nome"], "no_ar": x["estado"] == "online", "cpu": x["cpu"], "mem": x["mem"], "mem_total": x["mem_total"], "ligado_s": x["ligado"]})
            elif x["tipo"] == "storage":
                quem = x["nome"] if x["dividido"] else (x["no"], x["nome"])       # o disco dividido aparece uma vez por servidor
                if quem not in vistos and x["disco_total"]:
                    saida["discos"].append({"nome": x["nome"], "no": "" if x["dividido"] else x["no"], "usado": x["disco"], "total": x["disco_total"]})
                vistos.add(quem)
            else:
                saida["maquinas"].append({"nome": x["nome"], "no": x["no"], "tipo": "contêiner" if x["tipo"] == "lxc" else "máquina virtual", "ligada": x["estado"] == "running", "cpu": x["cpu"], "mem": x["mem"], "mem_total": x["mem_total"], "ligado_s": x["ligado"]})
        saida["servidores"].sort(key=lambda x: x["nome"])
        saida["maquinas"].sort(key=lambda x: (not x["ligada"], x["nome"].lower()))
        saida["discos"].sort(key=lambda x: -x["usado"] / x["total"])
        return saida

    def _nobreak(self):
        H, n = C.HOST_NOBREAK, self.cfg["nobreak"]
        estado, hora = self.L.valor(H, C.nut("estado"), VALE)
        siglas = (estado or "").split()
        nivel = "sem_leitura" if not siglas else "fora" if RUINS & set(siglas) else "atencao" if ATENCAO & set(siglas) else "ok"
        return dict({k: self._n(H, C.nut(k)) for k in C.NUT if k != "estado"}, nome=n["nome"], estado=nivel, estados=[ESTADO_NUT[s] for s in siglas if s in ESTADO_NUT], lido_em=hora)

    def _ler_sensores(self):
        pares = [(s["chave"], C.HOST_CASA, C.sensor(s)) for s in self.cfg["home_assistant"]["sensores"]]
        return {k: [[t, round(v, 2)] for t, v in contas.reduzir(p, 96)] for k, p in self.L.historico(pares, self.L.agora() - 86400).items()}

    def _casa(self):
        dia, saida = self._sensores.pegar()[0], []
        for s in self.cfg["home_assistant"]["sensores"]:
            v, hora = self.L.valor(C.HOST_CASA, C.sensor(s), VALE)
            saida.append({"nome": s["nome"], "unidade": s["unidade"], "valor": round(float(v), 2) if v is not None else None, "lido_em": hora, "dia": dia[s["chave"]]})
        return {"sensores": saida}

    def rede(self):
        c = self.cfg
        return {"generated_at": int(self.L.agora()), "roteador": self._roteador() if c["roteador"] else None, "aparelhos": [self._aparelho(a) for a in c["aparelhos"]], "proxmox": self._proxmox() if c["proxmox"] else None,
                "nobreak": self._nobreak() if c["nobreak"] else None, "casa": self._casa() if c["home_assistant"] else None}

    def saude(self, diz):
        """Cada módulo está entregando dados? Aparelho que não responde ao ping é alerta, não problema do NOC."""
        c = self.cfg
        olha = []
        if c["roteador"]:
            olha.append(("roteador", "Roteador por SNMP", C.HOST_ROTEADOR, C.R_LIGADO))
        if c["proxmox"]:
            olha.append(("proxmox", c["proxmox"]["nome"], C.HOST_PROXMOX, C.P_FORA))
        if c["nobreak"]:
            olha.append(("nobreak", c["nobreak"]["nome"], C.HOST_NOBREAK, C.nut("estado")))
        for i, rotulo, host, chave in olha:
            v, hora = self.L.valor(host, chave, 2 * VALE)
            diz(i, rotulo, "ok" if v is not None else "error" if hora else "unknown", "Entregando dados." if v is not None else "Parou de entregar dados." if hora else "Ainda não entregou nada. Veja docs/modulos.md.", hora)
        if c["home_assistant"]:
            ss = c["home_assistant"]["sensores"]
            lidos = [self.L.valor(C.HOST_CASA, C.sensor(s), 2 * VALE) for s in ss]
            bons, horas = sum(v is not None for v, _ in lidos), [h for _, h in lidos if h]
            diz("home-assistant", C.NOME_CASA, "ok" if bons == len(ss) else "warn" if bons else "error" if horas else "unknown", "%d de %d sensores com leitura." % (bons, len(ss)), max(horas) if horas else None)
