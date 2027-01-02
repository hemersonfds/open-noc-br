"""O que o Zabbix não mede sozinho: velocidade, tempo até o primeiro byte, por onde o link sai, as rotas e os testes pedidos na hora.

Roda um por link, dentro da mesma rede do proxy daquele link: tudo o que ele faz sai pela mesma internet.
Entrega os números ao proxy pelo endereço local; não abre porta e não conhece senha de nada.
Uso: python -m noc.coletor ID_DO_LINK [--uma-vez vivo|navegacao|saida|velocidade|rotas]
"""
import argparse
import hashlib
import hmac
import http.client
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import config as C
from . import medir, rotas
from .consultas import Cliente, ErroConsulta
from .zabbix import ErroZabbix, enviar

PAGINA = ("www.google.com", "/generate_204")
TLS = ssl.create_default_context()


def abrir(host, caminho, prazo=15):
    """Abre uma página por IPv4 e devolve ({parte: ms}, corpo)."""
    t0 = time.perf_counter()
    ip = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
    t1 = time.perf_counter()
    s = socket.create_connection((ip, 443), timeout=prazo)
    try:
        t2 = time.perf_counter()
        s = TLS.wrap_socket(s, server_hostname=host)
        t3 = time.perf_counter()
        s.sendall(("GET %s HTTP/1.1\r\nHost: %s\r\nUser-Agent: noc-coletor\r\nConnection: close\r\n\r\n" % (caminho, host)).encode())
        r = http.client.HTTPResponse(s)
        r.begin()
        t4 = time.perf_counter()
        corpo = r.read(20000)
        t5 = time.perf_counter()
    finally:
        s.close()
    if r.status >= 400:
        raise OSError("HTTP %d" % r.status)
    ms = lambda a, b: round((b - a) * 1000, 2)  # noqa: E731
    return {"dns_ms": ms(t0, t1), "tcp_ms": ms(t1, t2), "tls_ms": ms(t2, t3), "server_wait_ms": ms(t3, t4), "ttfb_ms": ms(t0, t4), "total_ms": ms(t0, t5)}, corpo


def vivo(cfg):
    return {C.VIVO: int(time.time())}


def navegacao(cfg):
    partes, _ = abrir(*PAGINA)
    return {C.HTTP[k]: v for k, v in partes.items()}


def saida(cfg):
    """Um resumo do endereço público, só para saber se dois links saem pelo mesmo lugar. O endereço não é guardado nem enviado."""
    _, corpo = abrir("one.one.one.one", "/cdn-cgi/trace")
    ip = next(x[3:] for x in corpo.decode().splitlines() if x.startswith("ip="))
    return {C.SAIDA: hmac.new(os.environ["NOC_SAL"].encode(), ip.encode(), hashlib.sha256).hexdigest()[:16]}


def _rodar(comando, prazo=180):
    # o programa da Ookla grava a licença aceita na pasta de casa; aqui ela é só memória do contêiner
    r = subprocess.run(comando, capture_output=True, text=True, timeout=prazo, env={"HOME": "/tmp", "PATH": os.environ.get("PATH", "")})
    if r.returncode:
        raise OSError("%s terminou com erro %d: %s" % (comando[0], r.returncode, rotas.IPV4.sub("[endereço]", (r.stderr or r.stdout).strip()[-200:])))
    return json.loads(r.stdout.strip().splitlines()[-1])


def ler_librespeed(d):
    d = d[0] if isinstance(d, list) else d
    return {"download_mbps": d["download"], "upload_mbps": d["upload"], "ping_ms": d["ping"], "jitter_ms": d["jitter"], "server_name": (d.get("server") or {}).get("name") or None}


def ler_ookla(d):
    # a Ookla informa bytes por segundo
    return {"download_mbps": round(d["download"]["bandwidth"] * 8 / 1e6, 2), "upload_mbps": round(d["upload"]["bandwidth"] * 8 / 1e6, 2), "ping_ms": d["ping"]["latency"], "jitter_ms": d["ping"]["jitter"],
            "server_name": "%s, %s" % (d["server"]["name"], d["server"]["location"])}


def velocidade(cfg):
    if cfg["medicao"]["programa_velocidade"] == "ookla":
        if not shutil.which("speedtest"):
            raise OSError("esta imagem foi construída sem o programa da Ookla: rode preparar e depois docker compose up -d --build")
        # quem aceitou os termos foi a pessoa, no noc.yaml; sem isso este ponto nunca é alcançado
        v = ler_ookla(_rodar(["speedtest", "--accept-license", "--accept-gdpr", "--format=json", "--progress=no"]))
    else:
        # 10 conexões em vez de 3: os servidores públicos costumam estar longe e poucas conexões não enchem o link
        comando, proprio = ["librespeed-cli", "--json", "--concurrent", "10", "--telemetry-level", "disabled"], cfg["medicao"]["servidor_velocidade"]
        if proprio:
            with open("/tmp/servidor.json", "w", encoding="utf-8") as f:
                json.dump([{"id": 1, "name": "Servidor próprio", "server": proprio.rstrip("/") + "/", "dlURL": "backend/garbage.php", "ulURL": "backend/empty.php", "pingURL": "backend/empty.php", "getIpURL": "backend/getIP.php"}], f)
            comando += ["--local-json", "/tmp/servidor.json", "--server", "1"]
        if not proprio.startswith("http://"):
            comando.append("--secure")
        v = ler_librespeed(_rodar(comando))
    if not v["download_mbps"] or not v["upload_mbps"]:
        raise OSError("teste sem resultado")
    return {C.VELOCIDADE[k]: x for k, x in v.items()}


def medir_rotas(cfg):
    valor = rotas.medir(C.ler())             # lido na hora: o bot pode ter tirado um destino
    if valor is None:
        raise OSError("poucas respostas: nada enviado")
    return {C.ROTAS: valor}


TAREFAS = {"vivo": vivo, "navegacao": navegacao, "saida": saida, "velocidade": velocidade, "rotas": medir_rotas}


class Coletor:
    def __init__(self, cfg, link):
        self.cfg, self.link, self.sem_proxy = cfg, link, 0
        self.pesado = threading.Lock()       # velocidade e rotas nunca ao mesmo tempo: uma estragaria a outra

    def fazer(self, nome):
        try:
            valores = TAREFAS[nome](self.cfg)
        except Exception as e:  # noqa: BLE001  uma medição que falha não derruba as outras
            print("%s: %s" % (nome, rotas.IPV4.sub("[endereço]", str(e) or type(e).__name__)), flush=True)
            return False
        try:
            aceitos = enviar(C.host_do_link(self.link), valores)
        except (OSError, ErroZabbix, ValueError) as e:
            self.sem_proxy += 1
            print("%s: o proxy não recebeu (%s)" % (nome, type(e).__name__), flush=True)
            return False
        self.sem_proxy = 0
        if aceitos < sum(v is not None for v in valores.values()):
            print("%s: o proxy ainda não conhece os itens deste link; tento de novo na próxima vez" % nome, flush=True)
            return False
        if nome in ("velocidade", "rotas"):
            print("%s: entregue" % nome, flush=True)
        return True

    def repetir(self, nome, cada, primeira):
        time.sleep(primeira)
        while True:
            t = time.monotonic()
            self.fazer(nome)
            time.sleep(max(1, cada - (time.monotonic() - t)))

    def proxima_velocidade(self, agora, cada, vez):
        """Cada link testa num minuto diferente: num mesmo equipamento, dois testes juntos disputariam a máquina e a rede interna."""
        atual = agora - agora % cada + vez
        return atual if atual > agora else atual + cada

    def testes_de_velocidade(self):
        cada, n = self.cfg["medicao"]["velocidade_a_cada"] * 60, len(self.cfg["links"])
        i = [l["id"] for l in self.cfg["links"]].index(self.link["id"])
        time.sleep(90 + 75 * i)              # o primeiro sai logo depois de instalar, um link de cada vez
        while True:
            with self.pesado:
                ok = self.fazer("velocidade")
            espera = self.proxima_velocidade(time.time(), cada, cada * i // n) - time.time()
            time.sleep(espera if ok else min(espera, 900))      # insistir demais faz o servidor de testes recusar por excesso

    def medidas_de_rota(self):
        i = [l["id"] for l in self.cfg["links"]].index(self.link["id"])
        fuso = ZoneInfo(self.cfg["fuso"])
        h, m = map(int, self.cfg["medicao"]["rotas_as"].split(":"))
        time.sleep(200 + 75 * i)
        while True:
            with self.pesado:
                ok = self.fazer("rotas")
            agora = datetime.now(fuso)
            alvo = agora.replace(hour=h, minute=m, second=0, microsecond=0) + timedelta(minutes=10 * i)
            while alvo <= agora:
                alvo += timedelta(days=1)
            espera = (alvo - agora).total_seconds()
            time.sleep(espera if ok else min(espera, 1800))

    def consultas(self):
        """Looking glass: busca um pedido por vez na fila, mede e devolve."""
        fila, avisou = Cliente("coletor"), False
        while True:
            try:
                p = fila.proximo(self.link["id"])
                avisou = False
                if not p:
                    continue
                if self.pesado.acquire(timeout=3):        # junto com o teste de velocidade, um estragaria o outro
                    try:
                        r = medir.fazer(p, self.cfg)
                    finally:
                        self.pesado.release()
                else:
                    r = {"estado": "erro", "erro": "este link está no meio do teste de velocidade ou de rotas; tente daqui a pouco"}
                fila.entregar(p["id"], self.link["id"], r)
            except ErroConsulta as e:
                if not avisou:
                    print("consultas: %s" % e, flush=True)
                    avisou = True
                time.sleep(10)

    def esperar_proxy(self, prazo=900):
        """Na primeira vez o proxy cria o próprio banco antes de atender, e num disco lento isso leva minutos."""
        fim, avisou = time.monotonic() + prazo, False
        while time.monotonic() < fim:
            try:
                socket.create_connection(("127.0.0.1", 10051), timeout=3).close()
                return
            except OSError:
                if not avisou:
                    print("esperando o proxy terminar de subir (na primeira vez pode levar alguns minutos)...", flush=True)
                    avisou = True
                time.sleep(3)
        sys.exit("o proxy não subiu: veja docker compose logs proxy-%s" % self.link["id"])

    def rodar(self):
        self.esperar_proxy()
        fios = [("vivo", 60, 5), ("navegacao", 60, 20), ("saida", 1800, 40)]
        for f in fios:
            threading.Thread(target=self.repetir, args=f, daemon=True).start()
        if self.cfg["medicao"]["velocidade_a_cada"]:
            threading.Thread(target=self.testes_de_velocidade, daemon=True).start()
        if self.cfg["medicao"]["rotas_as"] and any(d["rota"] for d in self.cfg["destinos"]):
            threading.Thread(target=self.medidas_de_rota, daemon=True).start()
        if self.cfg["looking_glass"]["ligado"]:
            threading.Thread(target=self.consultas, daemon=True).start()
        print("coletor do link %s no ar" % self.link["id"], flush=True)
        while self.sem_proxy < 6:
            time.sleep(10)
        # o proxy reiniciou e levou a rede junto: este contêiner só volta a enxergá-lo se for reiniciado também
        sys.exit("sem contato com o proxy há vários minutos: reiniciando")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("link")
    a.add_argument("--uma-vez", choices=TAREFAS)
    o = a.parse_args()
    try:
        cfg = C.ler()
    except C.ErroConfig as e:
        sys.exit("Configuração: %s" % e)
    if C.falta_aplicar():
        print("aviso: o noc.yaml mudou depois do último preparar; reiniciar não basta. Rode docker compose run --rm preparar e depois docker compose up -d --build", flush=True)
    link = next((l for l in cfg["links"] if l["id"] == o.link), None)
    if not link:
        sys.exit("o link %r não está no noc.yaml" % o.link)
    if o.uma_vez:
        print(json.dumps(TAREFAS[o.uma_vez](cfg), ensure_ascii=False, indent=1))
        return
    Coletor(cfg, link).rodar()


if __name__ == "__main__":
    main()
