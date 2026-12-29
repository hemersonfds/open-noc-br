"""Auditoria de cada link contra metas de qualidade para banda larga fixa. Só contas: quem lê o Zabbix é leitura.py.

As metas são as da fase final da Resolução Anatel 574/2011 (artigos 16 a 21). Ela foi revogada pela Resolução 717/2019, que
trocou metas fixas por índices e selos calculados pela Anatel com valores próprios. As metas antigas continuam aqui porque são
públicas, simples e dão para conferir em casa; o painel diz isso a quem lê. Nada aqui é medição oficial.
"""
from datetime import datetime

JANELAS = {"12h": 12, "24h": 24, "7d": 168}
HORARIO = (10, 22)                  # a resolução media das 10h às 22h
METAS = {"latencia_ms": 80, "latencia_satelite_ms": 900, "jitter_ms": 50, "perda_pct": 2, "medicoes_pct": 95, "instantanea_pct": 40, "media_pct": 80, "no_ar_pct": 99}


def recortar(pontos, inicio, fuso=None):
    """Valores a partir de `inicio`; com `fuso`, só os do horário da resolução."""
    return [v for c, v in pontos if c >= inicio and (fuso is None or HORARIO[0] <= datetime.fromtimestamp(c, fuso).hour < HORARIO[1])]


def descontar(pontos, pausas):
    """Tira o que foi medido em manutenção marcada: não é falha da operadora."""
    return [(c, v) for c, v in pontos if not any(a <= c < b for a, b in pausas)] if pausas else pontos


def percentil(valores, p):
    if not valores:
        return None
    v = sorted(valores)
    k = (len(v) - 1) * p / 100
    i = int(k)
    return v[i] + (v[min(i + 1, len(v) - 1)] - v[i]) * (k - i)


def _r(v, casas=1):
    return None if v is None else round(v, casas)


def _situacao(valor, meta):
    return "sem_dados" if valor is None else "cumpre" if valor >= meta else "nao_cumpre"


def velocidade(valores, contratada):
    """Cada teste com 40% ou mais do contratado, em 95% dos testes; e a média com 80% ou mais. Sem contratada mostra os números e não julga."""
    n = len(valores)
    media = sum(valores) / n if n else None
    r = {"testes": n, "media_mbps": _r(media), "minimo_mbps": _r(min(valores)) if n else None, "maximo_mbps": _r(max(valores)) if n else None, "contratada_mbps": contratada}
    if not contratada:
        sem = "sem_meta" if n else "sem_dados"
        return dict(r, instantanea_pct=None, instantanea=sem, media_pct=None, media=sem)
    inst = 100 * sum(v >= contratada * METAS["instantanea_pct"] / 100 for v in valores) / n if n else None
    media_pct = 100 * media / contratada if n else None
    return dict(r, instantanea_pct=_r(inst), instantanea=_situacao(inst, METAS["medicoes_pct"]), media_pct=_r(media_pct), media=_situacao(media_pct, METAS["media_pct"]))


def limite(valores, maximo):
    """Resposta, variação ou perda: quanto das medições ficou dentro do limite."""
    n = len(valores)
    dentro = 100 * sum(v <= maximo for v in valores) / n if n else None
    return {"medicoes": n, "limite": maximo, "dentro_pct": _r(dentro), "mediana": _r(percentil(valores, 50), 2), "p95": _r(percentil(valores, 95), 2),
            "pior": _r(max(valores), 2) if n else None, "situacao": _situacao(dentro, METAS["medicoes_pct"])}


def no_ar(valores):
    """valores: 1 no ar, 0 fora, uma leitura por vez. Leitura que não houve não conta para nenhum lado."""
    n, fora = len(valores), sum(1 for v in valores if not v)
    quedas = sum(1 for a, b in zip([1] + valores, valores) if a and not b)
    pct = 100 * (n - fora) / n if n else None
    return {"medicoes": n, "fora": fora, "quedas": quedas, "pct": _r(pct, 2), "situacao": _situacao(pct, METAS["no_ar_pct"])}


def link(l, series, pausas, fuso, agora, passo):
    """series: {download, upload (Mbps), jitter, ping (ms), perda (%), no_ar (0/1), ping_teste (ms)}, cada uma [(clock, valor)]."""
    satelite, movel = l["tecnologia"] == "satelite", l["tecnologia"] == "movel"
    limpas = {k: descontar(v, pausas) for k, v in series.items()}
    # servidor de teste longe mede a distância, não o link: a velocidade aparece, mas sem julgamento
    ping_teste = percentil([v for _, v in limpas["ping_teste"]], 50)
    longe = (ping_teste or 0) > 40 and not satelite
    c = l["contratado"] if l["contratado"] and l["avaliar_velocidade"] and not longe else {}
    janelas = {}
    for nome, horas in JANELAS.items():
        inicio, janelas[nome] = agora - horas * 3600, {}
        for filtro, f in (("horario", fuso), ("dia", None)):
            s = {k: recortar(v, inicio, f) for k, v in limpas.items()}
            disponivel = no_ar(s["no_ar"])
            disponivel["minutos_fora"] = round(disponivel["fora"] * passo / 60)
            disponivel["minutos_descontados"] = round((len(recortar(series["no_ar"], inicio, f)) - len(s["no_ar"])) * passo / 60)
            janelas[nome][filtro] = {
                "download": velocidade(s["download"], c.get("download")), "upload": velocidade(s["upload"], c.get("upload")),
                "latencia": limite(s["ping"], METAS["latencia_satelite_ms"] if satelite else METAS["latencia_ms"]),
                "jitter": limite(s["jitter"], METAS["jitter_ms"]), "perda": limite(s["perda"], METAS["perda_pct"]), "no_ar": disponivel}
    return {"id": l["id"], "nome": l["nome"], "tecnologia": l["tecnologia"], "satelite": satelite, "movel": movel, "contratado": l["contratado"],
            "sem_nota": "" if c else "sem_plano" if not l["contratado"] else "desligada" if not l["avaliar_velocidade"] else "longe",
            "ultimo_teste": max((c for c, _ in series["download"]), default=None),
            "pausas": [{"inicio": a, "fim": min(b, agora), "aberta": b > agora} for a, b in pausas if b >= agora - max(JANELAS.values()) * 3600 and a <= agora], "janelas": janelas}
