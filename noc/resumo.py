"""Manda ao Telegram a velocidade de cada link, nos horários do noc.yaml ou depois de cada rodada de testes.

Lê a mesma API que o painel lê. O token vem do .env e nunca aparece em mensagem de erro.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import config as C

PAINEL = "http://painel:8080"


def _n(v, casas=0):
    return ("%.*f" % (casas, v)).replace(".", ",")


def texto(cfg, links, velocidade, agora):
    """links e velocidade: respostas de /api/links e /api/velocidade. Link sem teste recente diz isso, não some."""
    v = {x["id"]: x for x in velocidade["links"]}
    linhas = ["%s - velocidade %s" % (cfg["nome"], "dos links" if len(links["links"]) > 1 else "do link"), agora.strftime("%d/%m/%Y %H:%M"), ""]
    for l in links["links"]:
        m, c = v.get(l["id"], {}), l["contract"]
        d, u = m.get("download_mbps"), m.get("upload_mbps")
        linhas.append(l["label"])
        if l["status"]["online"] is False:
            linhas.append("FORA DO AR agora")
        if d is None or u is None:
            linhas.append("sem teste recente")
        else:
            linhas.append("Download: %s Mbps" % _n(d))
            linhas.append("Upload: %s Mbps" % _n(u))
            if m.get("ping_ms") is not None:
                linhas.append("Ping do teste: %s ms" % _n(m["ping_ms"], 1))
            if c and not c.get("ignore_bandwidth_score"):
                linhas.append("Do contratado: %s%% e %s%%" % (_n(100 * d / c["download_mbps"]), _n(100 * u / c["upload_mbps"])))
        linhas.append("")
    return "\n".join(linhas).strip()


def proximo(cfg, agora):
    """Segundos até o próximo envio."""
    quando = cfg["telegram"]["resumo_velocidade"]
    if quando == "sempre":
        cada = cfg["medicao"]["velocidade_a_cada"] * 60
        t = agora.timestamp()
        return cada - (t + 120) % cada or cada          # 2 minutos antes de começar a rodada seguinte: a atual já terminou
    alvos = []
    for q in quando:
        h, m = map(int, q.split(":"))
        a = agora.replace(hour=h, minute=m, second=0, microsecond=0)
        alvos.append(a if a > agora else a + timedelta(days=1))
    return (min(alvos) - agora).total_seconds()


def _ler(caminho):
    with urllib.request.urlopen(PAINEL + caminho, timeout=30) as r:
        return json.load(r)


def mandar(mensagem, token, chat):
    dados = urllib.parse.urlencode({"chat_id": chat, "text": mensagem, "disable_web_page_preview": "true"}).encode()
    try:
        with urllib.request.urlopen("https://api.telegram.org/bot%s/sendMessage" % token, dados, timeout=30) as r:
            return bool(json.load(r).get("ok"))
    except urllib.error.HTTPError as e:
        print("o Telegram recusou: HTTP %d (confira o token e o chat no .env)" % e.code, flush=True)
    except (OSError, ValueError) as e:
        print("não consegui falar com o Telegram (%s)" % type(e).__name__, flush=True)
    return False


def enviar(cfg, token, chat):
    try:
        links, velocidade = _ler("/api/links"), _ler("/api/velocidade")
    except (OSError, ValueError) as e:
        print("o painel não respondeu (%s): resumo não enviado" % type(e).__name__, flush=True)
        return False
    return mandar(texto(cfg, links, velocidade, datetime.now(ZoneInfo(cfg["fuso"]))), token, chat)


def main():
    try:
        cfg = C.ler()
    except C.ErroConfig as e:
        sys.exit("Configuração: %s" % e)
    token, chat = os.environ.get("TELEGRAM_TOKEN", ""), os.environ.get("TELEGRAM_CHAT", "")
    if not token or not chat:
        sys.exit("faltam TELEGRAM_TOKEN e TELEGRAM_CHAT no .env")
    if "--uma-vez" in sys.argv:
        sys.exit(0 if enviar(cfg, token, chat) else 1)
    while True:
        time.sleep(max(1, proximo(cfg, datetime.now(ZoneInfo(cfg["fuso"])))))
        if enviar(cfg, token, chat):
            print("resumo da velocidade enviado", flush=True)
        time.sleep(1)


if __name__ == "__main__":
    main()
