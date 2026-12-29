"""Cópia de segurança do banco, uma vez por dia, com aviso no Zabbix quando falha ou atrasa.

Cada cópia é lida de volta inteira antes de valer: arquivo cortado ou corrompido não toma o lugar de uma cópia boa.
Uso: python -m noc.copia [--uma-vez]
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import config as C
from .zabbix import ErroZabbix, enviar

PASTA = Path("/copias")
BANCO = ["-h", "postgres", "-U", "zabbix"]


class ErroCopia(Exception):
    pass


def _rodar(comando):
    r = subprocess.run(comando, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if r.returncode:
        raise ErroCopia("%s: %s" % (comando[0], " ".join(r.stderr.split())[-180:] or "erro %d" % r.returncode))


def copias(pasta):
    return sorted(pasta.glob("noc-????-??-??-????.copia"))


def espaco(pasta):
    """Falta de espaço derruba também o banco, que costuma estar no mesmo disco: melhor avisar e não copiar."""
    antes = copias(pasta)
    precisa = max(200 * 2 ** 20, int(1.3 * antes[-1].stat().st_size) if antes else 0)
    livre = shutil.disk_usage(pasta).free
    if livre < precisa:
        raise ErroCopia("pouco espaço: livres %d MB, preciso de %d MB" % (livre >> 20, precisa >> 20))


def limpar(pasta, guardar):
    """Fica com as `guardar` mais novas."""
    for p in copias(pasta)[:-guardar]:
        p.unlink()


def copiar(cfg, pasta=PASTA, agora=None, rodar=_rodar):
    """Faz uma cópia, confere, apaga as antigas e devolve o tamanho em bytes."""
    agora = agora or datetime.now(ZoneInfo(cfg["fuso"]))
    espaco(pasta)
    for resto in pasta.glob("*.parcial"):
        resto.unlink()
    pronto = pasta / agora.strftime("noc-%Y-%m-%d-%H%M.copia")
    parcial = pronto.with_suffix(".parcial")
    try:
        parcial.touch(mode=0o600)
        rodar(["pg_dump", *BANCO, "-Fc", "-f", str(parcial), "zabbix"])
        rodar(["pg_restore", "-f", "/dev/null", str(parcial)])      # lê e descompacta tudo, sem gravar nada
        dono = pasta.stat()
        os.chown(parcial, dono.st_uid, dono.st_gid)
        parcial.replace(pronto)
    except AttributeError:
        parcial.replace(pronto)                                      # sistema sem dono de arquivo
    finally:
        parcial.unlink(missing_ok=True)
    limpar(pasta, cfg["copia"]["guardar"])
    return pronto.stat().st_size


def avisar(valores):
    """O Zabbix pode estar reiniciando: tenta por alguns minutos."""
    for _ in range(10):
        try:
            if enviar(C.HOST_CENTRAL, valores, "zabbix-server") == len(valores):
                return True
        except (OSError, ErroZabbix, ValueError):
            pass
        time.sleep(30)
    print("o Zabbix não recebeu o resultado da cópia", flush=True)
    return False


def fazer(cfg):
    try:
        tamanho = copiar(cfg)
    except (ErroCopia, OSError) as e:
        print("cópia: FALHOU: %s" % e, flush=True)
        avisar({C.COPIA_ESTADO: "falhou: %s" % str(e)[:180]})
        return False
    print("cópia: pronta e conferida, %.1f MB" % (tamanho / 1e6), flush=True)
    avisar({C.COPIA_ESTADO: "ok", C.COPIA_HORA: int(time.time()), C.COPIA_TAMANHO: tamanho})
    return True


def proxima(cfg, agora):
    h, m = map(int, cfg["copia"]["as"].split(":"))
    alvo = agora.replace(hour=h, minute=m, second=0, microsecond=0)
    return alvo if alvo > agora else alvo + timedelta(days=1)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--uma-vez", action="store_true")
    o = a.parse_args()
    try:
        cfg = C.ler()
    except C.ErroConfig as e:
        sys.exit("Configuração: %s" % e)
    if o.uma_vez:
        sys.exit(0 if fazer(cfg) else 1)
    antes, fuso = copias(PASTA), ZoneInfo(cfg["fuso"])
    ok = True
    if not antes or time.time() - antes[-1].stat().st_mtime > 26 * 3600:
        time.sleep(600)            # instalação nova, ou computador que ficou desligado: não espera até amanhã
        ok = fazer(cfg)
    while True:
        espera = (proxima(cfg, datetime.now(fuso)) - datetime.now(fuso)).total_seconds()
        time.sleep(max(1, espera if ok else min(espera, 3600)))
        ok = fazer(cfg)


if __name__ == "__main__":
    main()
