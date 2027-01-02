"""Contas do painel, sem rede e sem relógio próprio: nota do link, disponibilidade, placar do dia e do mês."""
from datetime import datetime, timedelta
from statistics import median

PONTOS = [10, 6, 3, 1]
PESO_NOTA, PESO_NO_AR = 65, 35


def pena_perda(perda):
    return 0 if perda < 1 else 10 if perda < 5 else 25 if perda < 20 else 45


def pena_ping(ping, normal):
    """Ping alto é relativo ao costume do próprio link: 600 ms é normal num satélite antigo e péssimo numa fibra."""
    if ping is None or not normal:
        return 0
    if ping > 3 * normal and ping > normal + 60:
        return 30
    return 15 if ping > 1.5 * normal and ping > normal + 20 else 0


def _velocidade(medido, contratado, nome, forte, fraca):
    if medido is None or not contratado or medido >= 0.7 * contratado:
        return 0, None
    pena = forte if medido < 0.4 * contratado else fraca
    return pena, "%s abaixo do contratado: %.0f de %.0f Mbps" % (nome, medido, contratado)


def servidor_longe(velocidade):
    """Teste contra um servidor distante mede a distância, não o link: serve para comparar um dia com outro, não para cobrar o contratado."""
    return (velocidade.get("ping_ms") or 0) > 40


def saude(no_ar, ping, perda, normal, velocidade=None, contratado=None):
    """Nota de 0 a 100 e os motivos. no_ar None = sem leitura: não há nota, em vez de fingir que caiu ou que está bem."""
    if no_ar is None:
        return {"score": None, "level": "none", "label": "SEM LEITURA", "reasons": ["Nenhuma medição recente deste link"]}
    if not no_ar:
        return {"score": 0, "level": "critical", "label": "FORA DO AR", "reasons": ["Nenhum endereço de referência respondeu"]}
    nota, motivos = 100, []
    p = pena_perda(perda or 0)
    if p:
        nota -= p
        motivos.append("Perda de pacotes de %.0f%%" % perda)
    p = pena_ping(ping, normal)
    if p:
        nota -= p
        motivos.append("Resposta de %.0f ms, o normal deste link é %.0f ms" % (ping, normal))
    if velocidade and contratado:
        for campo, nome, forte, fraca in (("download", "Download", 30, 15), ("upload", "Upload", 20, 10)):
            p, motivo = _velocidade(velocidade.get(campo + "_mbps"), contratado.get(campo), nome, forte, fraca)
            if p:
                nota -= p
                motivos.append(motivo)
    nota = max(1, nota)
    nivel, rotulo = ("excellent", "EXCELENTE") if nota >= 90 else ("good", "BOM") if nota >= 75 else ("warning", "ATENÇÃO") if nota >= 50 else ("critical", "CRÍTICO")
    return {"score": nota, "level": nivel, "label": rotulo, "reasons": motivos or ["Link saudável"]}


def mediana(valores):
    v = [x for x in valores if x is not None]
    return median(v) if v else None


def horas_do_link(no_ar, perda, ping):
    """Junta as tendências por hora: {inicio: (fração no ar, amostras, perda média, ping médio)}."""
    p, t = {x[0]: x[1] for x in perda}, {x[0]: x[1] for x in ping}
    return {hora: (media, n, p.get(hora), t.get(hora)) for hora, media, n in no_ar if n}


def dia_do_link(horas, normal):
    """Resumo de um dia de um link a partir das horas dele. Hora com o link fora não entra na nota média: já pesa na disponibilidade."""
    n = sum(h[1] for h in horas)
    if not n:
        return None
    no_ar = sum(h[0] * h[1] for h in horas)
    boas = [(100 - pena_perda(h[2] or 0) - pena_ping(h[3], normal), h[0] * h[1], h[2] or 0, h[3]) for h in horas if h[0] > 0]
    peso = sum(b[1] for b in boas)
    nota = sum(b[0] * b[1] for b in boas) / peso if peso else 0
    pings = [(b[3], b[1]) for b in boas if b[3] is not None]
    disp = 100 * no_ar / n
    return {"samples": n, "online_samples": round(no_ar), "availability": round(disp, 2), "avg_score": round(nota, 2),
            "avg_rtt": round(sum(v * w for v, w in pings) / sum(w for _, w in pings), 2) if pings else None,
            "avg_loss": round(sum(b[2] * b[1] for b in boas) / peso, 2) if peso else None,
            "index": round((nota * PESO_NOTA + disp * PESO_NO_AR) / 100, 2)}


def placar(links, horas, fuso, agora):
    """links: [(id, nome)]; horas: {id: {inicio: (...)}}. Devolve o placar no formato que o painel lê."""
    por_dia = {}
    for i, _ in links:
        normal = mediana([h[3] for h in horas.get(i, {}).values()])
        separadas = {}
        for inicio, h in horas.get(i, {}).items():
            separadas.setdefault(datetime.fromtimestamp(inicio, fuso).strftime("%Y-%m-%d"), []).append(h)
        for d, hs in separadas.items():
            r = dia_do_link(hs, normal)
            if r:
                por_dia.setdefault(d, []).append(dict(r, link_id=i))
    nomes, hoje = dict(links), datetime.fromtimestamp(agora, fuso).strftime("%Y-%m-%d")
    historico = []
    for d in sorted(por_dia, reverse=True):
        lista = sorted(por_dia[d], key=lambda r: (-r["index"], -r["availability"], r["avg_loss"] or 0, r["avg_rtt"] if r["avg_rtt"] is not None else 1e9, r["link_id"]))
        for n, r in enumerate(lista):
            r.update(date=d, position=n + 1, label=nomes[r["link_id"]], points=PONTOS[n] if n < len(PONTOS) else 0)
        historico.append({"date": d, "month": d[:7], "provisional": d == hoje, "standings": lista})
    mes = hoje[:7]
    do_mes = [h for h in historico if h["month"] == mes]
    total = {}
    for h in do_mes:
        for r in h["standings"]:
            t = total.setdefault(r["link_id"], {"link_id": r["link_id"], "label": r["label"], "points": 0, "wins": 0, "days_counted": 0, "_no_ar": 0, "_n": 0, "_indice": 0})
            t["points"] += r["points"]
            t["wins"] += r["position"] == 1
            t["days_counted"] += 1
            t["_no_ar"] += r["availability"] * r["samples"]
            t["_n"] += r["samples"]
            t["_indice"] += r["index"]
    tabela = [dict({k: v for k, v in t.items() if k[0] != "_"}, availability=round(t["_no_ar"] / t["_n"], 2), avg_index=round(t["_indice"] / t["days_counted"], 2)) for t in total.values()]
    tabela.sort(key=lambda t: (-t["points"], -t["wins"], -t["avg_index"], t["link_id"]))
    for n, t in enumerate(tabela):
        t["position"] = n + 1
    return {"formula": {"daily_index": {"average_online_score_weight": PESO_NOTA, "availability_weight": PESO_NO_AR},
                        "daily_points": dict(zip(("first", "second", "third", "fourth"), PONTOS))},
            "today": next((h for h in historico if h["date"] == hoje), None),
            "month": {"month": mes, "provisional": True, "days_counted": len(do_mes), "standings": tabela} if tabela else None,
            "daily_history": historico}


def reduzir(pontos, maximo, juntar=None):
    """[(clock, valor)] em no máximo `maximo` pontos, por faixas de tempo iguais. juntar=max guarda a queda curta que a média esconderia."""
    if len(pontos) <= maximo:
        return pontos
    ini, fim = pontos[0][0], pontos[-1][0]
    passo = (fim - ini) / maximo + 1e-9
    faixas = {}
    for c, v in pontos:
        faixas.setdefault(int((c - ini) / passo), []).append((c, v))
    juntar = juntar or (lambda vs: sum(vs) / len(vs))
    return [(f[len(f) // 2][0], juntar([v for _, v in f])) for _, f in sorted(faixas.items())]


def media_das_respostas(vs):
    """O Zabbix grava 0 quando o ping não volta. Zero não é resposta rápida: fica fora da média, e só sobra se nada respondeu."""
    bons = [v for v in vs if v > 0]
    return sum(bons) / len(bons) if bons else 0


def ultimo_dia_de_rota(valores, fuso, agora, dias=7):
    """valores: [(clock, {lugar: caminho})] do mais novo para o mais velho. Um caminho que falhou só hoje fica com o último visto, por até `dias`, com a data."""
    if not valores:
        return None, {}
    clock = valores[0][0]
    rotas = {k: dict(v) for k, v in valores[0][1].items()}
    limite = clock - timedelta(days=dias).total_seconds()
    for c, antigas in valores[1:]:
        if c < limite:
            break
        for lugar, r in antigas.items():
            if lugar not in rotas:
                rotas[lugar] = dict(r, de=datetime.fromtimestamp(c, fuso).strftime("%Y-%m-%d"))
    return clock, rotas
