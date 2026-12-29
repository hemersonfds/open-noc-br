"""Lê e confere o noc.yaml. Todo o resto do projeto parte daqui: nada mais sabe quantos links existem nem como se chamam."""
import ipaddress
import json
import os
import re
import unicodedata
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

CASA = Path(__file__).resolve().parent
LUGARES = json.loads((CASA / "lugares.json").read_text(encoding="utf-8"))
TECNOLOGIAS = ["fibra", "cabo", "radio", "movel", "satelite", "outra"]
TIPOS = ["modem", "switch", "wifi", "servidor", "outro"]
CORES = ["#a855f7", "#10b981", "#38bdf8", "#f59e0b", "#e11d48", "#4f46e5", "#65a30d", "#db2777"]


# Módulos opcionais: bloco que não está no noc.yaml não existe em lugar nenhum, nem no Zabbix nem na tela.
MODULOS = ["roteador", "aparelhos", "proxmox", "nobreak", "home_assistant"]
SEGREDOS = {"roteador": "SNMP_COMUNIDADE", "proxmox": "PROXMOX_TOKEN", "home_assistant": "HOME_ASSISTANT_TOKEN"}


class ErroConfig(Exception):
    """O noc.yaml tem algo que precisa ser corrigido por quem instala. A mensagem diz o que e onde."""


def chave(texto):
    """'São Paulo 1' -> 'sao-paulo-1': nome técnico de um destino, sem acento nem espaço."""
    limpo = unicodedata.normalize("NFD", str(texto)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", limpo).strip("-")


def _numero(valor, onde, minimo, maximo, inteiro=False):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not minimo <= valor <= maximo or (inteiro and int(valor) != valor):
        raise ErroConfig("%s: esperava um número %sde %s a %s, veio %r" % (onde, "inteiro " if inteiro else "", minimo, maximo, valor))
    return int(valor) if inteiro else valor


def _so(d, permitidas, onde):
    if not isinstance(d, dict):
        raise ErroConfig("%s: esperava um bloco com campos, veio %r" % (onde, d))
    sobra = [k for k in d if k not in permitidas]
    if sobra:
        raise ErroConfig("%s: campo desconhecido %s. Os aceitos são: %s" % (onde, ", ".join(map(repr, sobra)), ", ".join(permitidas)))
    return d


def _endereco(valor, onde):
    v = str(valor or "").strip()
    try:
        return str(ipaddress.IPv4Address(v))
    except ValueError:
        pass
    # vai para dentro de uma chave do Zabbix e para a linha de comando do mtr: só nome de host de verdade
    if not re.fullmatch(r"(?=.{1,253}$)(?!-)[A-Za-z0-9-]{1,63}(\.(?!-)[A-Za-z0-9-]{1,63})+", v) or re.fullmatch(r"[\d.]+", v):
        raise ErroConfig("%s: %r não é um IPv4 nem um nome de host" % (onde, valor))
    return v.lower()


def _hora(valor, onde):
    if isinstance(valor, int) and not isinstance(valor, bool):    # 20:00 sem aspas vira 1200 no YAML
        valor = "%02d:%02d" % divmod(valor, 60)
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(valor)):
        raise ErroConfig('%s: escreva a hora entre aspas, como "05:30"' % onde)
    return str(valor)


CIDADES = {chave(v["nome"].split(",")[0]): k for k, v in LUGARES.items() if not v.get("area")}


def lugar_pelo_nome(nome):
    """'Vultr São Paulo 2' -> 'sao-paulo'. Vale a cidade mais comprida e mais perto do fim. Palavra solta no começo costuma ser a empresa
    ("Santos Telecom"), então só conta quando vem separada: "Santos - servidor 1"."""
    p = chave(nome).split("-")
    for tamanho in range(min(4, len(p)), 0, -1):
        for i in range(len(p) - tamanho, -1, -1):
            achada = CIDADES.get("-".join(p[i:i + tamanho]))
            if achada and (i or tamanho > 1 or len(p) == 1 or re.match(r"\s*\S+\s*[-:/|]\s", nome)):
                return achada
    return None


def _links(lista, rede):
    if not isinstance(lista, list) or not lista:
        raise ErroConfig("links: escreva pelo menos um link")
    saida, ids, nomes, ips = [], set(), set(), set()
    for n, l in enumerate(lista):
        onde = "links, item %d" % (n + 1)
        _so(l, ["id", "nome", "cor", "tecnologia", "contratado", "avaliar_velocidade", "saida"], onde)
        i = str(l.get("id") or "")
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,18}[a-z0-9])?", i):
            raise ErroConfig("%s: id %r deve ter de 1 a 20 letras minúsculas, números ou hífens" % (onde, i))
        nome = str(l.get("nome") or i).strip()
        if not re.fullmatch(r"[^\x00-\x1f\"\\/{}<>]{1,40}", nome):
            raise ErroConfig("%s: nome %r longo demais ou com caractere que o Zabbix não aceita" % (onde, nome))
        if i in ids or nome_do_link({"nome": nome}).casefold() in nomes:
            raise ErroConfig("%s: id ou nome repetido (%s)" % (onde, i))
        cor = str(l.get("cor") or CORES[n % len(CORES)])
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", cor):
            raise ErroConfig('%s: cor %r deve ser como "#a855f7", entre aspas' % (onde, cor))
        tecnologia = l.get("tecnologia") or "outra"
        if tecnologia not in TECNOLOGIAS:
            raise ErroConfig("%s: tecnologia %r: use uma de %s" % (onde, tecnologia, ", ".join(TECNOLOGIAS)))
        c = l.get("contratado")
        if c is not None:
            _so(c, ["download", "upload"], onde + ", contratado")
            c = {k: _numero(c.get(k), "%s, contratado, %s" % (onde, k), 0.1, 1_000_000) for k in ("download", "upload")}
        s = _so(l.get("saida") or {"tipo": "comum"}, ["tipo", "ip"], onde + ", saida")
        if s.get("tipo") not in ("comum", "rede"):
            raise ErroConfig('%s: saida, tipo %r: use "comum" ou "rede"' % (onde, s.get("tipo")))
        s = {"tipo": s["tipo"], "ip": s.get("ip")}
        if s["tipo"] == "rede":
            if not rede:
                raise ErroConfig('%s: saida do tipo "rede" precisa do bloco "rede" (placa, faixa, roteador)' % onde)
            try:
                ip = ipaddress.IPv4Address(str(s["ip"]))
            except ValueError:
                raise ErroConfig("%s: saida, ip %r não é um IPv4" % (onde, s["ip"])) from None
            faixa = ipaddress.IPv4Network(rede["faixa"])
            if ip not in faixa or ip in (faixa.network_address, faixa.broadcast_address):
                raise ErroConfig("%s: o ip %s não cabe na faixa %s" % (onde, ip, faixa))
            if str(ip) == rede["roteador"] or str(ip) in ips:
                raise ErroConfig("%s: o ip %s já está em uso (pelo roteador ou por outro link)" % (onde, ip))
            ips.add(str(ip))
            s["ip"] = str(ip)
        avaliar = l.get("avaliar_velocidade", True)
        if not isinstance(avaliar, bool):
            raise ErroConfig("%s: avaliar_velocidade é true ou false" % onde)
        ids.add(i)
        nomes.add(nome_do_link({"nome": nome}).casefold())
        saida.append({"id": i, "nome": nome, "cor": cor.lower(), "tecnologia": tecnologia, "contratado": c, "avaliar_velocidade": avaliar, "saida": s})
    return saida


def _rede(r):
    if r is None:
        return None
    _so(r, ["placa", "faixa", "roteador", "dns"], "rede")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,15}", str(r.get("placa") or "")):
        raise ErroConfig("rede: placa %r não parece um nome de placa de rede (ex.: eth0)" % r.get("placa"))
    try:
        faixa = ipaddress.IPv4Network(str(r.get("faixa")))
        roteador = ipaddress.IPv4Address(str(r.get("roteador")))
        dns = [str(ipaddress.IPv4Address(str(x))) for x in (r.get("dns") or [])]
    except ValueError as e:
        raise ErroConfig("rede: %s" % e) from None
    if roteador not in faixa:
        raise ErroConfig("rede: o roteador %s não está na faixa %s" % (roteador, faixa))
    return {"placa": str(r["placa"]), "faixa": str(faixa), "roteador": str(roteador), "dns": dns}


def _destinos(lista):
    if not isinstance(lista, list) or not lista:
        raise ErroConfig("destinos: escreva pelo menos um destino")
    saida, vistos = [], set()
    for n, d in enumerate(lista):
        onde = "destinos, item %d" % (n + 1)
        _so(d, ["nome", "endereco", "grupo", "lugar", "rota"], onde)
        nome = str(d.get("nome") or "").strip()
        if not re.fullmatch(r"[^\x00-\x1f\"\\/{}<>]{1,60}", nome) or not chave(nome):
            raise ErroConfig("%s: nome %r vazio, longo demais ou com caractere que o Zabbix não aceita" % (onde, nome))
        k = chave(nome)
        if k in vistos:
            raise ErroConfig("%s: já existe um destino com o nome %r" % (onde, nome))
        vistos.add(k)
        lugar = d.get("lugar") or lugar_pelo_nome(nome)
        if lugar == "nenhum":
            lugar = None
        if lugar is not None and lugar not in LUGARES:
            raise ErroConfig("%s: lugar %r não está em noc/lugares.json" % (onde, lugar))
        rota = d.get("rota", False)
        if not isinstance(rota, bool):
            raise ErroConfig("%s: rota é true ou false" % onde)
        if rota and (not lugar or LUGARES[lugar].get("area")):
            raise ErroConfig("%s: para medir a rota diga em que cidade o destino fica (lugar)" % onde)
        saida.append({"chave": k, "nome": nome, "endereco": _endereco(d.get("endereco"), onde), "grupo": str(d["grupo"]).strip() if d.get("grupo") else None, "lugar": lugar, "rota": rota})
    return saida


def _nome(valor, onde, limite=40):
    nome = str(valor or "").strip()
    if not re.fullmatch(r"[^\x00-\x1f\"\\/{}<>]{1,%d}" % limite, nome) or not chave(nome):
        raise ErroConfig("%s: nome %r vazio, longo demais ou com caractere que o Zabbix não aceita" % (onde, nome))
    return nome


def _sem_repetir(nomes, onde):
    vistos = set()
    for n in map(chave, nomes):
        if n in vistos:
            raise ErroConfig("%s: dois com o nome %r" % (onde, n))
        vistos.add(n)


def _roteador(r, links):
    if r is None:
        return None
    _so(r, ["nome", "endereco", "portas"], "roteador")
    if "roteador" in [l["id"] for l in links]:
        raise ErroConfig('links: com o bloco "roteador" nenhum link pode ter o id "roteador"')
    portas = r.get("portas")
    if not isinstance(portas, list) or not portas:
        raise ErroConfig("roteador, portas: liste pelo menos uma placa do roteador")
    saida, ligados = [], set()
    for n, p in enumerate(portas):
        onde = "roteador, portas, item %d" % (n + 1)
        _so(p, ["nome", "placa", "link"], onde)
        placa = str(p.get("placa") or "").strip()
        # vai para dentro de um endereço SNMP entre aspas
        if not re.fullmatch(r"[A-Za-z0-9 ._:/@<>()+-]{1,60}", placa):
            raise ErroConfig("%s: placa %r: escreva o nome que o roteador dá a ela (ex.: igb0, ether1, pppoe0)" % (onde, placa))
        link = p.get("link")
        if link is not None and link not in [l["id"] for l in links]:
            raise ErroConfig("%s: não há link com o id %r" % (onde, link))
        if link in ligados:
            raise ErroConfig("%s: o link %r já tem uma porta" % (onde, link))
        if link:
            ligados.add(link)
        nome = _nome(p.get("nome") or next((l["nome"] for l in links if l["id"] == link), placa), onde)
        saida.append({"chave": chave(nome), "nome": nome, "placa": placa, "link": link})
    _sem_repetir([p["nome"] for p in saida], "roteador, portas")
    return {"id": "roteador", "nome": _nome(r.get("nome") or "Roteador", "roteador"), "endereco": _endereco(r.get("endereco"), "roteador"), "portas": saida}


def _aparelhos(lista, links, roteador):
    if lista is None:
        return []
    if not isinstance(lista, list) or len(lista) > 60:
        raise ErroConfig("aparelhos: é uma lista de até 60 aparelhos")
    saida, ids = [], {l["id"] for l in links} | {"roteador"}
    for n, a in enumerate(lista):
        onde = "aparelhos, item %d" % (n + 1)
        _so(a, ["id", "nome", "tipo", "endereco", "liga_em", "por", "sem_fio"], onde)
        i = str(a.get("id") or "")
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,28}[a-z0-9])?", i):
            raise ErroConfig("%s: id %r deve ter de 1 a 30 letras minúsculas, números ou hífens" % (onde, i))
        if i in ids:
            raise ErroConfig("%s: o id %r já existe (os links e o roteador também contam)" % (onde, i))
        tipo = a.get("tipo") or "outro"
        if tipo not in TIPOS:
            raise ErroConfig("%s: tipo %r: use um de %s" % (onde, tipo, ", ".join(TIPOS)))
        sem_fio = a.get("sem_fio", False)
        if not isinstance(sem_fio, bool):
            raise ErroConfig("%s: sem_fio é true ou false" % onde)
        por = str(a.get("por") or "").strip()
        if not re.fullmatch(r"[^\x00-\x1f<>]{0,16}", por):
            raise ErroConfig('%s: "por" é um texto curto sobre a ligação, como "1 Gbps"' % onde)
        ids.add(i)
        saida.append({"id": i, "nome": _nome(a.get("nome") or i, onde), "tipo": tipo, "endereco": _endereco(a["endereco"], onde) if a.get("endereco") else None,
                      "liga_em": a.get("liga_em") or ("roteador" if roteador else None), "por": por, "sem_fio": sem_fio})
    _sem_repetir([a["nome"] for a in saida], "aparelhos")
    pai = {a["id"]: a["liga_em"] for a in saida}
    modens = {}
    for a in saida:
        onde, p = "aparelhos, %s" % a["id"], a["liga_em"]
        if p is not None and p not in ids or p == "roteador" and not roteador:
            raise ErroConfig("%s: liga_em %r não é um link, um aparelho nem o roteador configurado" % (onde, p))
        if p in [l["id"] for l in links]:
            if modens.setdefault(p, a["id"]) != a["id"]:
                raise ErroConfig("%s: o link %r já está ligado em %r" % (onde, p, modens[p]))
        visto, x = {a["id"]}, p
        while x in pai:
            if x in visto:
                raise ErroConfig("%s: as ligações dão a volta e voltam ao mesmo aparelho" % onde)
            visto.add(x)
            x = pai[x]
    return saida


def _proxmox(p):
    if p is None:
        return None
    _so(p, ["nome", "endereco", "porta"], "proxmox")
    return {"nome": _nome(p.get("nome") or "Proxmox", "proxmox"), "endereco": _endereco(p.get("endereco"), "proxmox"), "porta": _numero(p.get("porta", 8006), "proxmox, porta", 1, 65535, True)}


def _nobreak(n):
    if n is None:
        return None
    _so(n, ["nome", "endereco", "porta", "ups"], "nobreak")
    ups = str(n.get("ups") or "ups")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", ups):     # vai para dentro de um comando do NUT
        raise ErroConfig("nobreak, ups: %r não parece um nome do NUT (o que está entre colchetes no ups.conf)" % ups)
    return {"nome": _nome(n.get("nome") or "Nobreak", "nobreak"), "endereco": _endereco(n.get("endereco"), "nobreak"), "porta": _numero(n.get("porta", 3493), "nobreak, porta", 1, 65535, True), "ups": ups}


def _home_assistant(h):
    if h is None:
        return None
    _so(h, ["endereco", "sensores"], "home_assistant")
    url = str(h.get("endereco") or "").rstrip("/")
    if not re.fullmatch(r"https?://[A-Za-z0-9.-]+(:\d{1,5})?", url):
        raise ErroConfig("home_assistant, endereco: escreva como http://192.0.2.20:8123")
    lista = h.get("sensores")
    if not isinstance(lista, list) or not 1 <= len(lista) <= 60:
        raise ErroConfig("home_assistant, sensores: liste de 1 a 60 sensores")
    saida = []
    for n, s in enumerate(lista):
        onde = "home_assistant, sensores, item %d" % (n + 1)
        _so(s, ["nome", "entidade", "unidade"], onde)
        e = str(s.get("entidade") or "")
        if not re.fullmatch(r"[a-z0-9_]+\.[a-z0-9_]+", e):
            raise ErroConfig("%s: entidade %r: copie do Home Assistant, como sensor.tomada_potencia" % (onde, e))
        u = str(s.get("unidade") or "").strip()
        if not re.fullmatch(r"[^\x00-\x1f<>\"\\{}]{0,10}", u):
            raise ErroConfig("%s: unidade %r longa demais" % (onde, u))
        nome = _nome(s.get("nome"), onde)
        saida.append({"chave": chave(nome), "nome": nome, "entidade": e, "unidade": u})
    _sem_repetir([s["nome"] for s in saida], "home_assistant, sensores")
    return {"endereco": url, "sensores": saida}


def validar(d):
    """Devolve a configuração completa, com os padrões preenchidos, ou explica o que está errado."""
    _so(d, ["nome", "fuso", "painel", "zabbix", "origem", "links", "rede", "referencias", "medicao", "alertas", "copia", "destinos", "telegram", *MODULOS], "noc.yaml")
    nome = str(d.get("nome") or "Meu NOC").strip()[:60]
    fuso = str(d.get("fuso") or "America/Sao_Paulo")
    try:
        ZoneInfo(fuso)
    except Exception:  # noqa: BLE001
        raise ErroConfig("fuso: %r não existe (ex.: America/Sao_Paulo)" % fuso) from None
    p = _so(d.get("painel") or {}, ["porta", "abrir_na_rede"], "painel")
    z = _so(d.get("zabbix") or {}, ["porta"], "zabbix")
    painel = {"porta": _numero(p.get("porta", 8080), "painel, porta", 1, 65535, True), "abrir_na_rede": p.get("abrir_na_rede", False)}
    if not isinstance(painel["abrir_na_rede"], bool):
        raise ErroConfig("painel, abrir_na_rede: é true ou false")
    zabbix = {"porta": _numero(z.get("porta", 8081), "zabbix, porta", 1, 65535, True)}
    if zabbix["porta"] == painel["porta"]:
        raise ErroConfig("painel e zabbix estão na mesma porta (%d)" % painel["porta"])
    origem = d.get("origem") or "sao-paulo"
    if origem not in LUGARES or LUGARES[origem].get("area"):
        raise ErroConfig("origem: %r não é uma cidade de noc/lugares.json" % origem)
    rede = _rede(d.get("rede"))
    refs = d.get("referencias") or ["1.1.1.1", "8.8.8.8", "9.9.9.9"]
    if not isinstance(refs, list) or not 1 <= len(refs) <= 6:
        raise ErroConfig("referencias: de 1 a 6 endereços")
    refs = [_endereco(r, "referencias") for r in refs]
    if len(set(refs)) != len(refs):
        raise ErroConfig("referencias: endereço repetido")
    m = _so(d.get("medicao") or {}, ["ping_a_cada", "velocidade_a_cada", "programa_velocidade", "servidor_velocidade", "aceito_os_termos_da_ookla", "rotas_as"], "medicao")
    rotas_as = m.get("rotas_as", "05:30")
    rotas_as = _hora(rotas_as, "medicao, rotas_as") if rotas_as else ""
    velocidade = _numero(m.get("velocidade_a_cada", 60), "medicao, velocidade_a_cada", 0, 1440, True)
    if 0 < velocidade < 15:
        raise ErroConfig("medicao, velocidade_a_cada: menos de 15 minutos ocupa o link o tempo todo; use 15 ou mais, ou 0 para desligar")
    programa = m.get("programa_velocidade", "ookla")
    if programa not in ("librespeed", "ookla"):
        raise ErroConfig('medicao, programa_velocidade: "ookla" ou "librespeed"')
    aceito = m.get("aceito_os_termos_da_ookla", False)
    if not isinstance(aceito, bool):
        raise ErroConfig("medicao, aceito_os_termos_da_ookla: é true ou false")
    # sem o aceite de quem instala o programa da Ookla não é baixado nem roda; o resto do NOC funciona
    falta_aceite = bool(velocidade and programa == "ookla" and not aceito)
    servidor = m.get("servidor_velocidade") or ""
    if servidor and (programa != "librespeed" or not re.fullmatch(r"https?://[A-Za-z0-9.:-]+(/[\w./-]*)?", str(servidor))):
        raise ErroConfig("medicao, servidor_velocidade: é o endereço de um servidor LibreSpeed, como https://velocidade.exemplo.com")
    a = _so(d.get("alertas") or {}, ["leituras", "perda_pct", "ping_ms"], "alertas")
    t = _so(d.get("telegram") or {}, ["ligado", "gravidade_minima", "resumo_velocidade"], "telegram")
    if not isinstance(t.get("ligado", False), bool):
        raise ErroConfig("telegram, ligado: é true ou false")
    resumo = t.get("resumo_velocidade") or []
    if resumo != "sempre":
        if not isinstance(resumo, list) or len(resumo) > 24:
            raise ErroConfig('telegram, resumo_velocidade: "sempre" ou uma lista de horas, como ["08:00", "20:00"]')
        resumo = sorted({_hora(x, "telegram, resumo_velocidade") for x in resumo})
    k = _so(d.get("copia") or {}, ["ligada", "as", "guardar"], "copia")
    if not isinstance(k.get("ligada", True), bool):
        raise ErroConfig("copia, ligada: é true ou false")
    links = _links(d.get("links"), rede)
    destinos = _destinos(d.get("destinos"))
    roteador = _roteador(d.get("roteador"), links)
    return {
        "nome": nome, "fuso": fuso, "painel": painel, "zabbix": zabbix, "origem": origem, "links": links, "rede": rede, "referencias": refs,
        "medicao": {"ping_a_cada": _numero(m.get("ping_a_cada", 60), "medicao, ping_a_cada", 30, 600, True), "velocidade_a_cada": 0 if falta_aceite else velocidade,
                    "programa_velocidade": programa, "falta_aceite": falta_aceite, "servidor_velocidade": str(servidor), "rotas_as": rotas_as},
        "alertas": {"leituras": _numero(a.get("leituras", 2), "alertas, leituras", 1, 10, True), "perda_pct": _numero(a.get("perda_pct", 20), "alertas, perda_pct", 1, 99),
                    "ping_ms": _numero(a.get("ping_ms", 400), "alertas, ping_ms", 1, 10000)},
        "copia": {"ligada": k.get("ligada", True), "as": _hora(k.get("as", "03:30"), "copia, as"), "guardar": _numero(k.get("guardar", 7), "copia, guardar", 1, 365, True)},
        "destinos": destinos,
        "telegram": {"ligado": t.get("ligado", False), "gravidade_minima": _numero(t.get("gravidade_minima", 3), "telegram, gravidade_minima", 0, 5, True),
                     "resumo_velocidade": resumo},
        "roteador": roteador, "aparelhos": _aparelhos(d.get("aparelhos"), links, roteador), "proxmox": _proxmox(d.get("proxmox")), "nobreak": _nobreak(d.get("nobreak")),
        "home_assistant": _home_assistant(d.get("home_assistant")),
    }


def ler(caminho=None):
    p = Path(caminho or os.environ.get("NOC_CONFIG") or "noc.yaml")
    try:
        texto = p.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise ErroConfig("não achei %s" % p) from None
    try:
        d = yaml.safe_load(texto)
    except yaml.YAMLError as e:
        raise ErroConfig("%s não é um YAML válido: %s" % (p.name, " ".join(str(e).split()))) from None
    return validar(d or {})


# Nomes no Zabbix, num lugar só: quem provisiona, quem coleta e quem lê usam estes.
GRUPO = "NOC"
MODELO_LINK, MODELO_DESTINO, MODELO_CENTRAL = "NOC - Link de internet", "NOC - Destino do ping", "NOC - Central"
HOST_CENTRAL, NOME_CENTRAL = "noc-central", "Central do NOC"
COPIA_ESTADO, COPIA_HORA, COPIA_TAMANHO = "noc.copia.estado", "noc.copia.hora", "noc.copia.tamanho"
COPIA_FALHOU, COPIA_ATRASADA = "Cópia de segurança falhou", "Cópia de segurança atrasada"


def proxy_do(link):
    return "noc-proxy-" + link["id"]


def nome_do_link(link):
    """Como o link aparece no Zabbix e nos avisos, sem virar "Link Link reserva"."""
    return link["nome"] if link["nome"].lower().startswith("link") else "Link " + link["nome"]


def host_do_link(link):
    return "noc-link-" + link["id"]


def grupo_do_link(link):
    return "%s/%s" % (GRUPO, link["nome"])


def host_do_destino(link, destino):
    return "noc-ping-%s-%s" % (link["id"], destino["chave"])


def nome_do_destino(link, destino):
    return "%s - %s" % (destino["nome"], link["nome"])


# Chaves dos itens. No destino o endereço vem da interface do host; na referência vai escrito na chave.
_PING = "3,500,,1500"   # 3 pings, um a cada 0,5 s, esperando até 1,5 s por resposta
PING, PERDA, TEMPO = ("%s[,%s]" % (k, _PING) for k in ("icmpping", "icmppingloss", "icmppingsec"))
LINK_PERDA, LINK_PING, LINK_NO_AR = "noc.link.perda", "noc.link.ping", "noc.link.no_ar"
VELOCIDADE = {"download_mbps": "noc.velocidade.download", "upload_mbps": "noc.velocidade.upload", "ping_ms": "noc.velocidade.ping",
              "jitter_ms": "noc.velocidade.jitter", "server_name": "noc.velocidade.servidor"}
HTTP = {"dns_ms": "noc.http.dns", "tcp_ms": "noc.http.tcp", "tls_ms": "noc.http.tls", "server_wait_ms": "noc.http.espera",
        "ttfb_ms": "noc.http.primeiro_byte", "total_ms": "noc.http.total"}
VIVO, SAIDA, ROTAS = "noc.coletor.vivo", "noc.saida", "noc.rotas"
SEM_PING, PING_ALTO, COM_PERDA = "Sem resposta ao ping", "Ping alto", "Perda de pacotes no ping"
LINK_FORA = "Link de internet fora do ar"
SEM_LEITURA = "Ping sem leitura: o nome do destino pode ter deixado de existir"


# Módulos: o próprio servidor do Zabbix conversa com os aparelhos da rede local.
GRUPO_REDE = GRUPO + "/Rede local"
MODELO_ROTEADOR, MODELO_APARELHO, MODELO_PROXMOX, MODELO_NOBREAK, MODELO_CASA = "NOC - Roteador", "NOC - Aparelho da rede", "NOC - Proxmox", "NOC - Nobreak", "NOC - Home Assistant"
HOST_ROTEADOR, HOST_PROXMOX, HOST_NOBREAK, HOST_CASA = "noc-roteador", "noc-proxmox", "noc-nobreak", "noc-home-assistant"
NOME_CASA = "Home Assistant"
APARELHO_FORA = "Aparelho não responde ao ping"
R_CPU, R_MEMORIA, R_LIGADO, R_CONEXOES, R_CONEXOES_MAX = "noc.roteador.cpu", "noc.roteador.memoria", "noc.roteador.ligado", "noc.roteador.conexoes", "noc.roteador.conexoes_max"
P_TUDO, P_CPU, P_MEMORIA, P_DISCO, P_FORA = "noc.proxmox.tudo", "noc.proxmox.cpu", "noc.proxmox.memoria", "noc.proxmox.disco", "noc.proxmox.nos_fora"
NUT = {"estado": "ups.status", "bateria": "battery.charge", "autonomia": "battery.runtime", "carga": "ups.load", "entrada": "input.voltage", "saida": "output.voltage", "potencia": "ups.realpower"}


def host_do_aparelho(a):
    return "noc-aparelho-" + a["id"]


def porta(p, medida):
    """medida: entrada, saida (bits por segundo), estado (1 ligada) ou erros_entrada, erros_saida (novos a cada leitura)."""
    return "noc.roteador.%s[%s]" % (medida, p["chave"])


def nut(campo):
    return "noc.nobreak." + campo


def sensor(s):
    return "noc.sensor[%s]" % s["chave"]


def usa_rede_local(cfg):
    return any(cfg[m] for m in MODULOS)


def referencia(endereco, chave_base="icmppingloss"):
    return "%s[%s,%s]" % (chave_base, endereco, _PING)
