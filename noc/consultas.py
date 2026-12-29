"""Looking glass: ping e rota de um endereço qualquer, medidos por cada link, a pedido.

Aqui fica só a fila. Quem pede (o bot e, se ligado, o painel) deixa o pedido; o coletor de cada link vem buscar, mede pela internet dele e
devolve. Assim nenhum coletor precisa abrir porta. Os três se identificam com a mesma chave, sorteada na instalação.

Uso: python -m noc.consultas
"""
import hmac
import ipaddress
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

from . import config as C

ENDERECO = os.environ.get("NOC_CONSULTAS", "http://consultas:8080")
TIPOS = ("ping", "rota")
POR_MINUTO = {"painel": 6, "bot": 12}          # separados: quem abre o painel não consegue travar o bot
VALE, GUARDA, ESPERA = 90, 600, 25             # segundos: até medir; até esquecer o resultado; de cada ida do coletor à fila
RESERVADOS = re.compile(r"(^|\.)(localhost|local|lan|internal|intranet|home|corp|arpa)$")


class ErroConsulta(Exception):
    """A mensagem vai para quem pediu."""


def publico(ip):
    """Só endereço da internet. Rede interna fica de fora: senão qualquer um usaria isto para vasculhar a rede por dentro."""
    try:
        e = ipaddress.IPv4Address(ip)
    except ValueError:
        return False
    return e.is_global and not e.is_multicast


def alvo(texto):
    """O endereço, conferido. O nome ainda é conferido de novo no coletor, depois de virar IP."""
    v = str(texto or "").strip().lower()
    v = re.sub(r"^https?://", "", v).split("/")[0].rstrip(".")          # colar o endereço da página também vale
    if re.fullmatch(r"[\d.]+", v):
        if not publico(v):
            raise ErroConsulta("só vale endereço da internet, em IPv4")
        return v
    if not re.fullmatch(r"(?=.{4,253}$)([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]", v) or RESERVADOS.search(v):
        raise ErroConsulta("não entendi o endereço: escreva como 1.1.1.1 ou www.example.com")
    return v


def sem_endereco(nome):
    """Nome de roteador para mostrar na tela. Muitos levam o IP dentro (187-0-2-1.exemplo.net): esses não saem."""
    return "" if re.search(r"\d{1,3}([.-]\d{1,3}){2,}|\d{9,}|(?:[0-9a-f]{2}[.-]?){6}", nome or "", re.I) else nome or ""


class Fila:
    def __init__(self, links, relogio=time.time):
        self.links, self.agora = [l["id"] for l in links], relogio
        self.pedidos, self.vindas = {}, {k: deque() for k in POR_MINUTO}
        self.mudou = threading.Condition()

    def _limpar(self):
        agora = self.agora()
        for i in [i for i, p in self.pedidos.items() if agora - p["hora"] > GUARDA]:
            del self.pedidos[i]
        for p in self.pedidos.values():
            if agora - p["hora"] > VALE:
                for l, r in p["links"].items():
                    if r["estado"] in ("esperando", "medindo"):
                        p["links"][l] = {"estado": "erro", "erro": "o coletor deste link não respondeu a tempo"}

    def pedir(self, tipo, endereco, links, de):
        if tipo not in TIPOS or de not in POR_MINUTO:
            raise ErroConsulta("pedido inválido")
        endereco, links = alvo(endereco), list(dict.fromkeys(links or self.links))
        if not all(l in self.links for l in links):
            raise ErroConsulta("não conheço esse link")
        with self.mudou:
            self._limpar()
            agora, v = self.agora(), self.vindas[de]
            while v and agora - v[0] >= 60:
                v.popleft()
            if len(v) >= POR_MINUTO[de]:
                raise ErroConsulta("muitos pedidos seguidos; espere um minuto")
            v.append(agora)
            i = secrets.token_urlsafe(12)
            self.pedidos[i] = {"tipo": tipo, "alvo": endereco, "de": de, "hora": agora, "links": {l: {"estado": "esperando"} for l in links}}
            self.mudou.notify_all()
            return i

    def proximo(self, link, espera=ESPERA):
        """O coletor fica pendurado aqui até haver trabalho para ele."""
        fim = time.monotonic() + espera
        with self.mudou:
            while True:
                self._limpar()
                for i, p in self.pedidos.items():
                    if p["links"].get(link, {}).get("estado") == "esperando":
                        p["links"][link] = {"estado": "medindo"}
                        return {"id": i, "tipo": p["tipo"], "alvo": p["alvo"]}
                falta = fim - time.monotonic()
                if falta <= 0:
                    return None
                self.mudou.wait(falta)

    def entregar(self, i, link, resultado):
        with self.mudou:
            p = self.pedidos.get(i)
            if p and p["links"].get(link, {}).get("estado") == "medindo":          # atrasado ou repetido não troca o que já foi dito
                p["links"][link] = resultado

    def resultado(self, i, de):
        with self.mudou:
            self._limpar()
            p = self.pedidos.get(i)
            if not p or p["de"] != de:
                return None
            links = [dict(r, id=l) for l, r in p["links"].items()]
        if de == "painel":                   # a regra da casa: a tela não recebe endereço IP
            for r in links:
                r["saltos"] = [{k: sem_endereco(v) if k == "nome" else v for k, v in s.items() if k != "ip"} for s in r.get("saltos", [])]
        return {"tipo": p["tipo"], "pronto": all(r["estado"] in ("pronto", "erro") for r in links), "links": links}


# ---------------------------------------------------------------- pela rede interna do Docker
class Pedido(BaseHTTPRequestHandler):
    fila, chave = None, ""
    protocol_version, timeout, server_version, sys_version = "HTTP/1.1", 40, "noc", ""

    def log_message(self, *_):
        pass

    def _diz(self, status, valor):
        corpo = json.dumps(valor, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _entra(self):
        if hmac.compare_digest(self.headers.get("X-Chave", "").encode(), self.chave.encode()):
            return True
        self.close_connection = True
        self._diz(403, {"erro": "sem permissão"})
        return False

    def do_GET(self):
        if not self._entra():
            return
        u = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/proximo" and q.get("link") in self.fila.links:
            self._diz(200, self.fila.proximo(q["link"]))
        elif u.path == "/resultado":
            r = self.fila.resultado(q.get("id", ""), q.get("de", ""))
            self._diz(200 if r else 404, r or {"erro": "esse teste não existe mais"})
        else:
            self._diz(404, {"erro": "não existe"})

    def do_POST(self):
        if not self._entra():
            return
        n = self.headers.get("Content-Length", "")
        if not n.isdigit() or int(n) > 60_000:
            self.close_connection = True
            self._diz(400, {"erro": "pedido inválido"})
            return
        try:
            d = json.loads(self.rfile.read(int(n)))
            if self.path == "/pedir":
                self._diz(200, {"id": self.fila.pedir(d["tipo"], d["alvo"], d.get("links"), d["de"])})
            elif self.path == "/entregar":
                self.fila.entregar(d["id"], d["link"], d["resultado"])
                self._diz(200, {})
            else:
                self._diz(404, {"erro": "não existe"})
        except ErroConsulta as e:
            self._diz(429 if "espere" in str(e) else 400, {"erro": str(e)})
        except (ValueError, KeyError, TypeError):
            self._diz(400, {"erro": "pedido inválido"})


class Cliente:
    """O outro lado: usado pelo bot, pelo painel e pelo coletor."""

    def __init__(self, de, chave=None, endereco=ENDERECO):
        self.de, self.chave, self.endereco = de, chave or os.environ.get("NOC_CHAVE_CONSULTAS", ""), endereco

    def _pede(self, caminho, dados=None, prazo=10):
        try:
            with urllib.request.urlopen(urllib.request.Request(self.endereco + caminho, None if dados is None else json.dumps(dados).encode(), {"X-Chave": self.chave}), timeout=prazo) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            try:
                motivo = json.load(e)["erro"]
            except (ValueError, KeyError, TypeError):
                motivo = "pedido recusado"
            raise ErroConsulta(motivo) from None
        except (OSError, ValueError):
            raise ErroConsulta("o serviço de testes não respondeu") from None

    def pedir(self, tipo, endereco, links=None):
        return self._pede("/pedir", {"tipo": tipo, "alvo": endereco, "links": links, "de": self.de})["id"]

    def resultado(self, i):
        return self._pede("/resultado?" + urlencode({"id": i, "de": self.de}))

    def proximo(self, link):
        return self._pede("/proximo?" + urlencode({"link": link}), prazo=ESPERA + 15)

    def entregar(self, i, link, resultado):
        self._pede("/entregar", {"id": i, "link": link, "resultado": resultado})


class Servidor(ThreadingHTTPServer):
    daemon_threads = True


def main():
    try:
        cfg = C.ler()
    except C.ErroConfig as e:
        sys.exit("Configuração: %s" % e)
    Pedido.fila, Pedido.chave = Fila(cfg["links"]), os.environ.get("NOC_CHAVE_CONSULTAS", "")
    if len(Pedido.chave) < 20:
        sys.exit("falta NOC_CHAVE_CONSULTAS no .env: rode docker compose run --rm preparar")
    print("fila de testes no ar", flush=True)
    Servidor(("0.0.0.0", 8080), Pedido).serve_forever()


if __name__ == "__main__":
    main()
