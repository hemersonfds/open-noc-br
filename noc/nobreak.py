"""Lê o nobreak no NUT (Network UPS Tools) e entrega ao Zabbix. Só leitura: nunca manda comando ao nobreak.

Uso: python -m noc.nobreak [--uma-vez]
"""
import re
import socket
import sys
import time

from . import config as C
from .zabbix import ErroZabbix, enviar

CADA = 30


class ErroNut(Exception):
    pass


def interpretar(texto, ups):
    """Resposta do comando LIST VAR -> {variável: valor}."""
    if texto.startswith("ERR "):
        motivo = texto.split()[1]
        raise ErroNut({"UNKNOWN-UPS": "o NUT não conhece o nobreak %r (confira o campo ups)" % ups, "ACCESS-DENIED": "o NUT recusou este computador",
                       "DATA-STALE": "o NUT perdeu o contato com o nobreak", "DRIVER-NOT-CONNECTED": "o NUT não está conectado ao nobreak"}.get(motivo, "o NUT respondeu " + motivo))
    return {k: v.replace('\\"', '"').replace("\\\\", "\\") for k, v in re.findall(r'^VAR %s (\S+) "((?:[^"\\]|\\.)*)"$' % re.escape(ups), texto, re.M)}


def ler(n, prazo=10):
    texto, fim = b"", time.monotonic() + prazo
    try:
        with socket.create_connection((n["endereco"], n["porta"]), timeout=prazo) as s:
            s.sendall(("LIST VAR %s\n" % n["ups"]).encode())
            while not (texto.startswith(b"ERR ") and texto.endswith(b"\n")) and b"END LIST VAR" not in texto:
                parte = s.recv(4096)
                if not parte or len(texto) > 200_000 or time.monotonic() > fim:
                    raise ErroNut("a resposta do NUT veio cortada")
                texto += parte
    except OSError as e:
        raise ErroNut("sem conexão com o NUT (%s)" % type(e).__name__) from None
    v = interpretar(texto.decode("utf-8", "replace"), n["ups"])
    if not v.get("ups.status"):
        raise ErroNut("o NUT não informou o estado do nobreak")
    return v


def valores(v):
    """O que vai para o Zabbix. Nem todo nobreak informa tudo; número que não veio não é mandado."""
    saida = {C.nut("estado"): v["ups.status"][:200]}
    for campo, nome in C.NUT.items():
        if campo != "estado" and re.fullmatch(r"-?\d+(\.\d+)?", v.get(nome, "")):
            saida[C.nut(campo)] = v[nome]
    return saida


def main():
    try:
        cfg = C.ler()
    except C.ErroConfig as e:
        sys.exit("Configuração: %s" % e)
    ultimo = None
    while True:
        try:
            v = valores(ler(cfg["nobreak"]))
            aceitos = enviar(C.HOST_NOBREAK, v, "zabbix-server")
            diz = "lendo o nobreak" if aceitos else "o Zabbix ainda não conhece o nobreak"
        except (ErroNut, ErroZabbix, OSError) as e:
            aceitos, diz = 0, "sem leitura: %s" % (e if isinstance(e, (ErroNut, ErroZabbix)) else "o Zabbix não respondeu (%s)" % type(e).__name__)
        if diz != ultimo:                      # só quando muda, para não encher o log
            print(diz, flush=True)
            ultimo = diz
        if "--uma-vez" in sys.argv:
            sys.exit(0 if aceitos else 1)
        time.sleep(CADA)


if __name__ == "__main__":
    main()
