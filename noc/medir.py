"""O que o coletor faz com um pedido do looking glass: ping ou rota até um endereço, pela internet do link dele."""
import re
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor

from . import rotas
from .config import LUGARES
from .consultas import ErroConsulta, publico


def resolver(alvo):
    """O nome pode apontar para dentro da rede: por isso quem é conferido é o IP, e é ele que vai para o ping."""
    try:
        ips = [x[4][0] for x in socket.getaddrinfo(alvo, None, socket.AF_INET, socket.SOCK_DGRAM)]
    except OSError:
        raise ErroConsulta("esse nome não existe, ou não tem IPv4") from None
    if not ips or not all(map(publico, ips)):
        raise ErroConsulta("só vale endereço da internet, em IPv4")
    return ips[0]


def ler_ping(texto):
    m = re.search(r"(\d+) packets transmitted, (\d+) (?:packets )?received", texto)
    if not m or not int(m[1]):
        raise ErroConsulta("o ping não rodou")
    t = re.search(r"= *([\d.]+)/([\d.]+)/([\d.]+)", texto)
    saida = {"estado": "pronto", "perda": round(100 * (1 - int(m[2]) / int(m[1])))}
    return dict(saida, min=float(t[1]), media=float(t[2]), max=float(t[3])) if t else saida


def ler_rota(saltos, nomes, origem):
    """saltos: [[número, endereço, perda, melhor tempo]]. Roteador de rede interna não leva nome nem endereço."""
    respondeu = bool(saltos) and saltos[-1][1] != "???"
    while saltos and saltos[-1][1] == "???":
        saltos = saltos[:-1]
    saida = []
    for n, ip, perda, ms in saltos:
        s = {"n": n}
        if ip == "???":
            s["situacao"] = "mudo"
        elif not publico(ip):
            s.update(situacao="interno", ms=ms, perda=perda)
        else:
            nome = nomes.get(ip, "")
            c = rotas.cidade(nome, ms, origem) if nome else None
            s.update(nome=nome, ip=ip, ms=ms, perda=perda, **({"cidade": LUGARES[c]["nome"]} if c else {}))
        saida.append(s)
    if respondeu:
        saida[-1]["destino"] = True
    return {"estado": "pronto", "chegou": respondeu, "saltos": saida, **({"media": saltos[-1][3]} if respondeu else {})}


def fazer(pedido, cfg):
    """Sempre devolve um resultado: erro também é resposta."""
    try:
        ip = resolver(pedido["alvo"])
        if pedido["tipo"] == "ping":
            r = subprocess.run(["ping", "-4", "-c", "5", "-W", "2", ip], capture_output=True, text=True, timeout=30)
            return ler_ping(r.stdout)
        saltos = rotas.tracar(ip)
        with ThreadPoolExecutor(8) as t:
            ips = sorted({s[1] for s in saltos if publico(s[1])})
            nomes = dict(zip(ips, t.map(rotas._nome, ips)))
        return ler_rota(saltos, nomes, cfg["origem"])
    except ErroConsulta as e:
        return {"estado": "erro", "erro": str(e)}
    except Exception as e:  # noqa: BLE001  um pedido estranho não derruba o coletor
        return {"estado": "erro", "erro": "o teste falhou (%s)" % type(e).__name__}
