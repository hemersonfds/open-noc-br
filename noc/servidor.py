"""Serve o painel e a API, numa porta só. Rota que não está na tabela não existe: uma função nova nasce fechada até alguém pôr aqui.

Uso: python -m noc.servidor [--demo]
"""
import argparse
import gzip
import hashlib
import json
import os
import re
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import config, consultas
from .leitura import IPV4, Guardado, Leitor
from .zabbix import ErroZabbix, Zabbix

PAGINA = Path(__file__).resolve().parent.parent / "painel"
TIPOS = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".txt": "text/plain; charset=utf-8"}
SEGURANCA = {
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}


class Aplicacao:
    def __init__(self, cfg, zabbix, demo=False):
        self.leitor, self.demo = Leitor(cfg, zabbix), demo
        self.testes = None
        if cfg["looking_glass"]["na_tela"]:
            from .demo import ConsultasDemo
            self.testes = ConsultasDemo(cfg) if demo else consultas.Cliente("painel")
        L = self.leitor
        por_horas = lambda f, opcoes, s: {h: Guardado(lambda h=h: f(h), s) for h in opcoes}  # noqa: E731
        self.rotas = {
            "/api/visao": Guardado(L.visao, 15), "/api/links": Guardado(L.links, 15), "/api/velocidade": Guardado(L.velocidade, 60), "/api/navegacao": Guardado(L.navegacao, 30),
            "/api/placar": Guardado(L.placar, 300, 3600), "/api/ping": Guardado(L.ping, 20), "/api/rotas": Guardado(L.rotas, 60, 3600), "/api/saude": Guardado(L.saude, 20), "/api/auditoria": Guardado(L.auditoria, 300, 3600),
            "/api/links/historico": por_horas(L.links_historico, (1, 6, 24, 168), 60), "/api/velocidade/historico": por_horas(L.velocidade_historico, (24, 168, 720), 300),
            "/api/ping/historico": por_horas(L.ping_historico, (1, 6), 60),
        }
        if any(p["link"] for p in L.modulos.portas):
            self.rotas["/api/trafego"] = Guardado(L.modulos.trafego, 20)
        if config.mostra_rede(cfg):
            self.rotas["/api/rede"] = Guardado(L.modulos.rede, 20)
        if cfg["sinais"] or cfg["clima"]:
            self.rotas["/api/sinais"] = Guardado(L.modulos.sinais, 20)
        self.detalhes = {l["id"]: Guardado(lambda i=l["id"]: L.link_detalhe(i), 10) for l in cfg["links"]}
        self.arquivos, versao = {}, hashlib.sha256()
        for p in sorted(PAGINA.rglob("*")):
            if p.is_file() and p.suffix in TIPOS:
                self.arquivos["/" + p.relative_to(PAGINA).as_posix()] = dados = p.read_bytes()
                versao.update(dados)
        pagina = json.dumps(L.para_a_pagina(demo), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
        self.arquivos["/config.js"] = ("window.NOC_CONFIG=" + pagina + ";").encode()
        versao.update(self.arquivos["/config.js"])
        self.versao = versao.hexdigest()[:10]
        for nome in self.arquivos:
            if nome.endswith(".html"):
                self.arquivos[nome] = self.arquivos[nome].replace(b"{{V}}", self.versao.encode())
        self.zip = {}

    def testar(self, pedido=None, consulta=""):
        """Looking glass. A única coisa que o painel aceita pedir, e só com looking_glass, na_tela: true."""
        try:
            if pedido is not None:
                return 200, {"id": self.testes.pedir(str(pedido.get("tipo")), str(pedido.get("alvo") or "")[:300])}
            return 200, self.testes.resultado((parse_qs(consulta).get("id") or [""])[0][:40])
        except consultas.ErroConsulta as e:
            return 400, {"erro": str(e)}

    def api(self, caminho, consulta):
        """(status, corpo, idade)"""
        if caminho == "/api/testar" and self.testes:
            return *self.testar(consulta=consulta), 0
        if caminho.startswith("/api/link/"):
            guardado = self.detalhes.get(unquote(caminho[len("/api/link/"):]))
        else:
            guardado = self.rotas.get(caminho)
            if isinstance(guardado, dict):
                horas = (parse_qs(consulta).get("horas") or [""])[0]
                if not horas.isascii() or not horas.isdigit() or int(horas) not in guardado:
                    return 400, {"erro": "horas: use uma de " + ", ".join(map(str, guardado))}, 0
                guardado = guardado[int(horas)]
        if guardado is None:
            return 404, {"erro": "não existe"}, 0
        try:
            valor, idade = guardado.pegar()
            return 200, valor, idade
        except ErroZabbix as e:
            print("api %s: %s" % (caminho, IPV4.sub("[endereço]", str(e))), file=sys.stderr, flush=True)
            return 503, {"erro": "Zabbix indisponível agora"}, 0


class Pedido(BaseHTTPRequestHandler):
    app = None
    protocol_version, timeout, server_version, sys_version = "HTTP/1.1", 20, "noc", ""

    def log_message(self, *_):
        pass

    def _enviar(self, status, corpo, tipo, extra=None, pronto=None):
        cab = dict(SEGURANCA, **{"Content-Type": tipo, "Vary": "Accept-Encoding"}, **(extra or {}))
        if len(corpo) > 1000 and "gzip" in self.headers.get("Accept-Encoding", "") and not tipo.startswith("image/png"):
            corpo = pronto(corpo) if pronto else gzip.compress(corpo, 5)
            cab["Content-Encoding"] = "gzip"
        self.send_response(status)
        for k, v in cab.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corpo)

    def do_GET(self):
        u = urlsplit(self.path)
        try:
            if u.path.startswith("/api/"):
                status, valor, idade = self.app.api(u.path, u.query)
                self._enviar(status, json.dumps(valor, ensure_ascii=False, separators=(",", ":")).encode(), "application/json", {"Cache-Control": "no-store", "X-Idade-S": str(int(idade))})
                return
            nome = "/index.html" if u.path == "/" else u.path
            dados = self.app.arquivos.get(nome)
            if dados is None:
                self._enviar(404, b"nao existe", "text/plain; charset=utf-8", {"Cache-Control": "no-store"})
                return
            # so guarda para sempre o que foi pedido com a versao desta pagina
            fixo = not nome.endswith(".html") and u.query == "v=" + self.app.versao

            def pronto(corpo):
                if nome not in self.app.zip:
                    self.app.zip[nome] = gzip.compress(corpo, 9)
                return self.app.zip[nome]
            self._enviar(200, dados, TIPOS[Path(nome).suffix], {"Cache-Control": "public, max-age=31536000, immutable" if fixo else "no-cache"}, pronto)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except Exception as e:  # noqa: BLE001  um pedido ruim não derruba o servidor nem mostra detalhe para fora
            print("erro em %s: %s: %s" % (u.path, type(e).__name__, IPV4.sub("[endereço]", str(e))), file=sys.stderr, flush=True)
            self.close_connection = True
            try:
                self._enviar(500, b'{"erro":"falha interna"}', "application/json", {"Cache-Control": "no-store"})
            except OSError:
                pass

    do_HEAD = do_GET

    def do_POST(self):
        """Só existe para o looking glass. O cabeçalho próprio impede que outro site, aberto no mesmo navegador, mande testes por aqui."""
        self.close_connection = True
        n = self.headers.get("Content-Length", "")
        status, valor = 404, {"erro": "não existe"}
        try:
            if urlsplit(self.path).path == "/api/testar" and self.app.testes:
                status, valor = 400, {"erro": "pedido inválido"}
                if self.headers.get("X-NOC") == "testar" and n.isascii() and n.isdigit() and int(n) <= 1000:
                    d = json.loads(self.rfile.read(int(n)))
                    if isinstance(d, dict):
                        status, valor = self.app.testar(d)
        except ValueError:
            pass
        except OSError:
            return
        try:
            self._enviar(status, json.dumps(valor, ensure_ascii=False).encode(), "application/json", {"Cache-Control": "no-store", "Connection": "close"})
        except OSError:
            pass


class Servidor(ThreadingHTTPServer):
    daemon_threads, request_queue_size = True, 64


def esperar_token(caminho):
    avisou = False
    while True:
        try:
            t = caminho.read_text(encoding="ascii").strip()
            if re.fullmatch(r"[0-9a-f]{64}", t):
                return t
        except OSError:
            pass
        if not avisou:
            print("esperando o Zabbix ser preparado (na primeira vez leva alguns minutos)...", flush=True)
            avisou = True
        time.sleep(3)


def acompanhar_o_bot(zabbix, pausa=5):
    """O bot mudou os destinos: monta o painel de novo com a lista nova, sem derrubar quem está com ele aberto."""
    marca = config.do_bot()[1]
    while True:
        time.sleep(pausa)
        nova = config.do_bot()[1]
        if nova != marca:
            marca = nova
            try:
                Pedido.app = Aplicacao(config.ler(), zabbix)
                print("lista de destinos atualizada pelo bot", flush=True)
            except Exception as e:  # noqa: BLE001  com a lista ruim, segue a que estava
                print("não consegui usar a lista do bot (%s)" % type(e).__name__, file=sys.stderr, flush=True)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--demo", action="store_true", help="dados inventados, sem Zabbix")
    a.add_argument("--porta", type=int, default=int(os.environ.get("NOC_PORTA_INTERNA", "8080")))
    a.add_argument("--endereco", default="0.0.0.0")
    o = a.parse_args()
    try:
        cfg = config.ler()
    except config.ErroConfig as e:
        sys.exit("Configuração: %s" % e)
    if o.demo:
        from .demo import ZabbixDemo
        zabbix = ZabbixDemo(cfg)
    else:
        zabbix = Zabbix(os.environ.get("ZABBIX_API", "http://zabbix-web:8080/api_jsonrpc.php"), esperar_token(Path(os.environ.get("NOC_TOKEN", "/segredos/token"))))
    Pedido.app = Aplicacao(cfg, zabbix, o.demo)
    if cfg["telegram"]["comandos"] and not o.demo:
        threading.Thread(target=acompanhar_o_bot, args=(zabbix,), daemon=True).start()
    s = Servidor((o.endereco, o.porta), Pedido)
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=s.shutdown).start())
    print("painel no ar na porta %d%s: %d link(s), %d destino(s)" % (o.porta, " (DEMONSTRAÇÃO, dados inventados)" if o.demo else "", len(cfg["links"]), len(cfg["destinos"])), flush=True)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
