"""Mede com o mtr por onde cada link passa e transforma o traçado num caminho por cidades.

A cidade de um salto vem do código no nome do roteador (mia, jfk, lon, fra...) e só vale se o tempo do salto permitir: a luz na fibra
faz 200 km por ms, ou seja, 100 km por ms de ida e volta. Geolocalização de IP não serve: erra feio com roteador de operadora.
Trecho duvidoso fica marcado (d = deduzido pelo tempo, "?" = não identificado). Endereço de roteador nunca sai deste arquivo.
"""
import json
import math
import re
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor

from .config import LUGARES

CODIGOS = {
    "sao-paulo": "gru sao spo spomb saopaulo", "rio-de-janeiro": "rio gig rjo rjoen", "fortaleza": "for fla grtfortw fortaleza", "salvador": "ssa",
    "buenos-aires": "eze bue bna baires", "santiago": "scl sgo", "lima": "lim", "bogota": "bog", "barranquilla": "baq", "quito": "uio",
    "miami": "mia mianap miami miamfl nota northdade pompanobeach grtmiabr grtmiana grtmia", "atlanta": "atl atlnga atlanta",
    "nova-york": "jfk nyc nyk ewr lga nwrk nycmny newyork grtnycpt", "ashburn": "iad ash asbnva ashburn", "washington": "dca wdc was",
    "dallas": "dfw dal dallas dllstx", "los-angeles": "lax losangeles lsanca", "san-jose": "sjc sjo pao snjsca sanjose", "seattle": "sea sttlwa seattle",
    "chicago": "ord chi chcgil chicago", "denver": "den", "jackson": "jan", "el-paso": "elp", "phoenix": "phx", "boston": "bos", "houston": "iah hou",
    "kansas-city": "mci", "salt-lake": "slc", "cleveland": "cle", "tampa": "tpa", "montreal": "yul mtl", "toronto": "yyz tor", "vancouver": "yvr", "monterrey": "mty",
    "londres": "lon lhr ldn slou londen londn", "manchester": "man", "paris": "par prs cdg parsfr", "marselha": "mrs mei", "madri": "mad mdrdsp", "barcelona": "bcn",
    "bilbao": "bio", "lisboa": "lis", "porto": "opo", "frankfurt": "fra ffm frnkge", "amsterda": "ams adm amstnl", "milao": "mil mxp mln-it", "roma": "fco rom",
    "berlim": "ber", "copenhague": "cph kbn", "estocolmo": "sto arn", "helsinque": "hel hls", "viena": "vie", "varsovia": "waw", "munique": "muc", "hamburgo": "ham hbg",
    "praga": "prg", "kiev": "kbp iev", "moscou": "mow svo mosc", "dublin": "dub",
    "toquio": "tyo nrt tokyjp tokyo toyohashi", "osaka": "osa kix osakjp", "singapura": "sin esin sng singapore sngpsi", "hong-kong": "hkg hong", "seul": "icn sel",
    "sydney": "syd", "dubai": "dxb", "joanesburgo": "jnb joburg", "cidade-do-cabo": "cpt", "luanda": "lad luanda", "lagos": "los", "mumbai": "bom mum",
}
CIDADE = {c: k for k, v in CODIGOS.items() for c in v.split()}
IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
AFRICA_SUL = ("joanesburgo", "cidade-do-cabo", "lagos", "luanda")


def regiao(lugar):
    la, lo = LUGARES[lugar]["lat"], LUGARES[lugar]["lon"]
    if la < 13 and -82 < lo < -34:
        return "sul"
    return "norte" if lo < -52 else "europa" if la > 35 and lo < 45 else "leste"


def km(a, b):
    a, b = LUGARES[a], LUGARES[b]
    la, lo, lb, lp = map(math.radians, (a["lat"], a["lon"], b["lat"], b["lon"]))
    return 6371 * 2 * math.asin(math.sqrt(math.sin((lb - la) / 2) ** 2 + math.cos(la) * math.cos(lb) * math.sin((lp - lo) / 2) ** 2))


def cidade(nome, ms, origem):
    if re.search(r"dynamic|cust\.|customer", nome):
        return None
    for rotulo in nome.lower().split(".")[:-2]:
        for parte in reversed(re.split(r"[-_]", rotulo)):   # o código costuma vir por último: edge04-cdg01
            c = CIDADE.get(re.sub(r"\d+[a-z]?$", "", parte))
            if c in LUGARES and ms * 1.03 >= km(origem, c) / 100:
                return c
    return None


def caminho(lugar, saltos, nomes, origem):
    """([[cidade, marca]], ms) ou None. A marca é do trecho que CHEGA na cidade. saltos: [[número, endereço, perda, melhor tempo]]."""
    resp = [s for s in saltos if s[1] != "???"]
    if not resp or saltos[-1][1] == "???" or resp[-1][2] >= 100:   # o destino não respondeu: o mtr segue até o limite de saltos
        return None
    ms = resp[-1][3]
    if ms * 1.03 < km(origem, lugar) / 100:
        return None                                      # rápido demais para a distância: responde de outro lugar
    sul = regiao(origem) == "sul"                        # as deduções abaixo foram tiradas de medidas feitas da América do Sul
    p, vazio = [[origem, ""]], []
    for _, h, _, t in resp[:-1] + [[0, None, 0, ms]]:
        c = lugar if h is None else cidade(nomes.get(h, ""), t, origem)
        if not c:
            vazio.append(t)
            continue
        if c == p[-1][0]:
            vazio = []
            continue
        a, b, marca = regiao(p[-1][0]), regiao(c), ""
        if sul and a == "sul":
            if b == "europa" and t >= 170:
                if any(100 <= x <= 145 for x in vazio):
                    p.append(["miami", "d"])             # salto sem nome a 100-145 ms e Europa só depois de 170: passou pela costa leste dos EUA
                else:
                    marca = "?"
            elif b == "leste" and (c not in AFRICA_SUL or (c != "luanda" and t > 200)):
                marca = "?"
            elif h is None and b == "sul" and t > 2.2 * km(origem, c) / 100 + 25:
                marca = "?"                              # tempo de quem deu volta, sem nome que diga por onde
        elif not sul and h is None and vazio and t > 2.2 * km(origem, c) / 100 + 25:
            marca = "?"
        p.append([c, marca])
        vazio = []
    # volta a uma cidade já visitada (balanceamento entre roteadores): fica só a primeira passagem
    limpo = []
    for c in p:
        i = next((j for j, x in enumerate(limpo) if x[0] == c[0]), None)
        limpo = limpo + [c] if i is None else limpo[:i + 1]
    if sum(km(a[0], b[0]) for a, b in zip(limpo, limpo[1:])) / 100 * 1.1 > ms:
        return None                                      # caminho mais comprido do que o tempo permite: algum nome mente
    return limpo, ms


def caminhos(medidas, nomes, origem):
    """[[lugar, nome do destino, saltos]] -> {lugar: {"p", "ms", "d"}}, com o melhor caminho de cada lugar."""
    melhor = {}
    for lugar, destino, saltos in medidas:
        r = caminho(lugar, saltos, nomes, origem) if saltos else None
        if not r:
            continue
        nota = r[1] + 15 * sum(m == "?" for _, m in r[0])   # entre tempos parecidos, prefere o caminho que dá para ler
        if lugar not in melhor or nota < melhor[lugar][0]:
            melhor[lugar] = (nota, {"p": [c + ("|" + m if m else "") for c, m in r[0]], "ms": round(r[1]), "d": destino})
    return {k: v for k, (_, v) in melhor.items()}


def tracar(ip):
    """[[número, endereço ou "???", perda, melhor tempo]]"""
    r = subprocess.run(["mtr", "-4", "--json", "-n", "-c", "4", "-i", "0.4", "-G", "1", "-m", "28", "--", ip], capture_output=True, text=True, timeout=60)
    return [[h["count"], h["host"], round(h["Loss%"]), round(h["Best"], 1)] for h in json.loads(r.stdout)["report"]["hubs"]]


def _traca(alvo):
    lugar, destino, endereco = alvo
    try:
        saltos = tracar(socket.getaddrinfo(endereco, None, socket.AF_INET, socket.SOCK_DGRAM)[0][4][0])
    except Exception:  # noqa: BLE001  um destino ruim não derruba os outros
        saltos = []
    return [lugar, destino, saltos]


def _nome(ip):
    try:
        nome = socket.gethostbyaddr(ip)[0].rstrip(".")
    except OSError:
        return ""
    return "" if IPV4.fullmatch(nome) else nome          # no Alpine, endereço sem nome volta como o próprio endereço


def medir(cfg):
    """O texto que vai para o Zabbix, ou None quando quase nada respondeu: um dia ruim não vira "medição"."""
    alvos = [(d["lugar"], d["nome"], d["endereco"]) for d in cfg["destinos"] if d["rota"]]
    if not alvos:
        return None
    with ThreadPoolExecutor(5) as t:
        medidas = list(t.map(_traca, alvos))
    bons = sum(1 for m in medidas if m[2] and m[2][-1][1] != "???")
    if bons and all(len(m[2]) <= 2 for m in medidas):
        # acontece no Docker Desktop (Windows e Mac): a rede dele esconde os roteadores do meio. Rota sem meio não é rota.
        print("rotas: o traçado só enxerga o destino, não o caminho. No Docker Desktop é sempre assim; num Linux funciona. Nada enviado.", flush=True)
        return None
    ips = sorted({s[1] for m in medidas for s in m[2] if s[1] != "???"})
    with ThreadPoolExecutor(16) as t:
        nomes = dict(zip(ips, t.map(_nome, ips)))
    rotas = caminhos(medidas, nomes, cfg["origem"])
    print("rotas: %d de %d destinos responderam, %d de %d roteadores com nome, %d caminhos" % (bons, len(alvos), sum(map(bool, nomes.values())), len(ips), len(rotas)), flush=True)
    valor = json.dumps(rotas, separators=(",", ":"), ensure_ascii=False)
    return None if bons < 0.4 * len(alvos) or not rotas or IPV4.search(valor) else valor
