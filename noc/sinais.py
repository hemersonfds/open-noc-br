"""Lê o sinal de cada conexão (fibra, cabo, celular, satélite) e entrega ao Zabbix. Um aparelho com problema não atrasa os outros.

Uso: python -m noc.sinais [--uma-vez]
"""
import os
import sys
import threading
import time

from . import config as C
from .leitores import ErroSinal, home_assistant, onu_realtek, sagemcom_f3896, starlink
from .nx620v import nx620v
from .zabbix import ErroZabbix, enviar

LER = {"onu_realtek": onu_realtek, "sagemcom_f3896": sagemcom_f3896, "nx620v": nx620v, "starlink": starlink, "home_assistant": home_assistant}


def segredos(s, ambiente=os.environ):
    nomes = {"TOKEN": C.SEGREDOS["home_assistant"][0]} if s["leitor"] == "home_assistant" else C.segredos_do_sinal(s)
    achados = {k: ambiente.get(n, "").strip() for k, n in nomes.items()}
    faltam = [nomes[k] for k, v in achados.items() if not v]
    if faltam:
        raise ErroSinal("falta %s no .env" % " e ".join(faltam))
    return achados


def uma_leitura(s):
    """O que vai para o Zabbix. A situação vai sempre: é ela que diz por que não há leitura."""
    try:
        v = LER[s["leitor"]](s, segredos(s))
        return dict({C.medida(k): x for k, x in v.items()}, **{C.SITUACAO: "ok"})
    except ErroSinal as e:
        return {C.SITUACAO: str(e)[:200]}
    except OSError as e:
        return {C.SITUACAO: "sem conexão com o aparelho (%s)" % type(e).__name__}
    except Exception as e:  # noqa: BLE001  resposta que ninguém previu: não pode derrubar a leitura dos outros
        return {C.SITUACAO: "a leitura falhou (%s)" % type(e).__name__}


def vigiar(s, uma_vez, notas):
    ultimo = None
    while True:
        inicio, v = time.monotonic(), uma_leitura(s)
        try:
            aceitos = enviar(C.host_do_sinal(s), v, "zabbix-server")
            diz = v[C.SITUACAO] if aceitos else "o Zabbix ainda não conhece este sinal"
        except (ErroZabbix, OSError) as e:
            aceitos, diz = 0, "o Zabbix não respondeu (%s)" % type(e).__name__
        if diz != ultimo:                       # só quando muda, para não encher o log
            print("%s: %s" % (s["nome"], diz), flush=True)
            ultimo = diz
        if uma_vez:
            notas.append(bool(aceitos) and v[C.SITUACAO] == "ok")
            return
        # logo depois de ligar o Zabbix ainda está sendo montado: tenta de novo sem esperar o intervalo inteiro
        time.sleep(max(5, (s["cada"] if aceitos else 30) - (time.monotonic() - inicio)))


def main():
    try:
        cfg = C.ler()
    except C.ErroConfig as e:
        sys.exit("Configuração: %s" % e)
    notas, uma_vez = [], "--uma-vez" in sys.argv
    fios = [threading.Thread(target=vigiar, args=(dict(s, casa=cfg["home_assistant"]["endereco"]) if cfg["home_assistant"] else s, uma_vez, notas), daemon=True) for s in cfg["sinais"]]
    for f in fios:
        f.start()
    for f in fios:
        f.join()
    sys.exit(0 if all(notas) else 1)


if __name__ == "__main__":
    main()
