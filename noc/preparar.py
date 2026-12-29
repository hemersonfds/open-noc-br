"""Lê o noc.yaml e escreve o que o Docker precisa: .env (senhas geradas aqui) e compose.links.yml (um proxy e um coletor por link).

Rode de novo sempre que mudar o noc.yaml. Senha que já existe nunca é trocada.
"""
import hashlib
import json
import os
import secrets
import shutil
import sys
from pathlib import Path

from . import config as C
from . import modulos

RAIZ = Path(os.environ.get("NOC_PROJETO", "/projeto"))
ZABBIX_PROXY = "zabbix/zabbix-proxy-sqlite3:alpine-7.0.33"
# O Zabbix chama o fping sem dizer IPv4 ou IPv6. Num site que tem os dois ele escolhe IPv6 e, sem IPv6 na rede do contêiner, o site
# parece fora do ar. Este atalho fixa o IPv4, que é o que as outras medições usam. ($$ é o jeito de escrever $ no compose.)
FPING4 = '#!/bin/sh\nexec /usr/sbin/fping -4 "$$@"\n'


def compose(cfg):
    """O pedaço do Docker Compose que depende dos links. JSON é YAML válido, então não há o que escapar errado."""
    servicos, volumes = {}, {}
    m, painel, provisionar = cfg["medicao"], {"environment": {}}, {"environment": {}}
    programa = m["programa_velocidade"] if m["velocidade_a_cada"] else "nenhum"
    por_rede = any(l["saida"]["tipo"] == "rede" for l in cfg["links"])
    for l in cfg["links"]:
        i, r = l["id"], cfg["rede"]
        redes = {"interna": {}}
        if l["saida"]["tipo"] == "rede":
            redes["links"] = {"ipv4_address": l["saida"]["ip"]}
        else:
            redes["saida"] = {}
        proxy = {
            "image": ZABBIX_PROXY, "restart": "unless-stopped", "init": True, "networks": redes, "volumes": ["proxy-%s:/var/lib/zabbix/db_data" % i],
            "environment": {"ZBX_PROXYMODE": "0", "ZBX_HOSTNAME": C.proxy_do(l), "ZBX_SERVER_HOST": "zabbix-server", "ZBX_PROXYCONFIGFREQUENCY": "30",
                            "ZBX_STARTPINGERS": str(min(20, 3 + len(cfg["destinos"]) // 10)), "ZBX_PROXYOFFLINEBUFFER": "72", "ZBX_FPINGLOCATION": "/usr/local/bin/fping4"},
            "configs": [{"source": "fping4", "target": "/usr/local/bin/fping4", "mode": 0o555}],
            "depends_on": {"zabbix-server": {"condition": "service_started"}}}
        if l["saida"]["tipo"] == "rede" and r["dns"]:
            proxy["dns"] = r["dns"]
        servicos["proxy-" + i] = proxy
        servicos["coletor-" + i] = {
            "image": "open-noc-br-coletor-" + programa, "build": {"context": ".", "target": "coletor", "args": {"PROGRAMA": programa}}, "restart": "unless-stopped", "init": True,
            "command": ["python", "-m", "noc.coletor", i], "network_mode": "service:proxy-" + i, "read_only": True, "tmpfs": ["/tmp"],
            "cap_drop": ["ALL"], "cap_add": ["NET_RAW"],
            "environment": {"NOC_SAL": "${NOC_SAL}", "NOC_CONFIG": "/noc.yaml", "NOC_VERSAO": "${NOC_VERSAO}"}, "volumes": ["./noc.yaml:/noc.yaml:ro"],
            "depends_on": {"proxy-" + i: {"condition": "service_started", "restart": True}}}
        volumes["proxy-" + i] = {}
    if cfg["copia"]["ligada"]:
        servicos["copia"] = {
            "image": "open-noc-br-copia", "build": {"context": ".", "target": "copia"}, "restart": "unless-stopped", "init": True, "command": ["python", "-m", "noc.copia"],
            "networks": {"interna": {}}, "read_only": True, "tmpfs": ["/tmp"], "cap_drop": ["ALL"], "cap_add": ["DAC_OVERRIDE", "CHOWN", "FOWNER"],
            "environment": {"PGPASSWORD": "${POSTGRES_PASSWORD}", "NOC_CONFIG": "/noc.yaml", "NOC_VERSAO": "${NOC_VERSAO}"},
            "volumes": ["./noc.yaml:/noc.yaml:ro", "./copias:/copias"], "depends_on": {"postgres": {"condition": "service_healthy"}}}
    if cfg["telegram"]["ligado"] and cfg["telegram"]["resumo_velocidade"] and m["velocidade_a_cada"]:
        servicos["resumo"] = {
            "image": "open-noc-br-nucleo", "build": {"context": ".", "target": "nucleo"}, "restart": "unless-stopped", "init": True, "command": ["python", "-m", "noc.resumo"],
            "networks": {"interna": {}, "saida": {}}, "user": "1000:1000", "read_only": True, "cap_drop": ["ALL"],
            "environment": {"TELEGRAM_TOKEN": "${TELEGRAM_TOKEN:-}", "TELEGRAM_CHAT": "${TELEGRAM_CHAT:-}", "NOC_CONFIG": "/noc.yaml", "NOC_VERSAO": "${NOC_VERSAO}"},
            "volumes": ["./noc.yaml:/noc.yaml:ro"], "depends_on": {"painel": {"condition": "service_started"}}}
    if cfg["nobreak"]:
        servicos["nobreak"] = {
            "image": "open-noc-br-nucleo", "build": {"context": ".", "target": "nucleo"}, "restart": "unless-stopped", "init": True, "command": ["python", "-m", "noc.nobreak"],
            "networks": {"interna": {}, "saida": {}}, "user": "1000:1000", "read_only": True, "cap_drop": ["ALL"],
            "environment": {"NOC_CONFIG": "/noc.yaml", "NOC_VERSAO": "${NOC_VERSAO}"}, "volumes": ["./noc.yaml:/noc.yaml:ro"], "depends_on": {"zabbix-server": {"condition": "service_started"}}}
    if cfg["sinais"]:
        da_casa = C.SEGREDOS["home_assistant"] if any(s["leitor"] == "home_assistant" for s in cfg["sinais"]) else []
        servicos["sinais"] = {
            "image": "open-noc-br-sinais", "build": {"context": ".", "target": "sinais"}, "restart": "unless-stopped", "init": True, "command": ["python", "-m", "noc.sinais"],
            "networks": {"interna": {}, "saida": {}}, "user": "1000:1000", "read_only": True, "tmpfs": ["/tmp:exec,mode=1777"], "cap_drop": ["ALL"],
            "environment": dict({"NOC_CONFIG": "/noc.yaml", "NOC_VERSAO": "${NOC_VERSAO}"}, **{n: "${%s:-}" % n for n in segredos_dos_sinais(cfg) + da_casa}),
            "volumes": ["./noc.yaml:/noc.yaml:ro"], "depends_on": {"zabbix-server": {"condition": "service_started"}}}
    lg, bot, pasta = cfg["looking_glass"], cfg["telegram"]["comandos"], "/bot/destinos.json"
    chave = {"NOC_CHAVE_CONSULTAS": "${NOC_CHAVE_CONSULTAS}"}
    nucleo = {"image": "open-noc-br-nucleo", "build": {"context": ".", "target": "nucleo"}, "restart": "unless-stopped", "init": True, "user": "1000:1000", "read_only": True, "cap_drop": ["ALL"]}
    if lg["ligado"]:
        servicos["consultas"] = dict(nucleo, command=["python", "-m", "noc.consultas"], networks={"interna": {}}, environment=dict(chave, NOC_CONFIG="/noc.yaml", NOC_VERSAO="${NOC_VERSAO}"), volumes=["./noc.yaml:/noc.yaml:ro"])
        for l in cfg["links"]:
            servicos["coletor-" + l["id"]]["environment"].update(chave)
        if lg["na_tela"]:
            painel["environment"].update(chave)
    if bot:
        # o bot fala com a internet e não tem senha nenhuma do Zabbix; o aplicador tem a senha e não tem internet. Entre os dois, só a pasta bot/
        servicos["bot"] = dict(nucleo, command=["python", "-m", "noc.bot"], networks={"interna": {}, "saida": {}}, volumes=["./noc.yaml:/noc.yaml:ro", "./bot:/bot"],
                               environment=dict(chave if lg["ligado"] else {}, TELEGRAM_TOKEN="${TELEGRAM_TOKEN:-}", TELEGRAM_QUEM_PODE="${TELEGRAM_QUEM_PODE:-}", NOC_DESTINOS=pasta, NOC_CONFIG="/noc.yaml", NOC_VERSAO="${NOC_VERSAO}"))
        servicos["aplicador"] = {"extends": {"file": "compose.noc.yml", "service": "provisionar"}, "command": ["python", "-m", "noc.provisionar", "--vigiar"], "restart": "unless-stopped", "init": True,
                                 "environment": {"NOC_DESTINOS": pasta}, "volumes": ["./bot:/bot"], "depends_on": {"zabbix-web": {"condition": "service_started"}}}
        for s in (painel, provisionar, *(servicos["coletor-" + l["id"]] for l in cfg["links"])):
            s["environment"]["NOC_DESTINOS"] = pasta
            s.setdefault("volumes", []).append("./bot:/bot:ro")
    log = {"driver": "json-file", "options": {"max-size": "10m", "max-file": "3"}}
    for s in servicos.values():
        s["logging"] = log
    d = {"services": servicos, "volumes": volumes, "configs": {"fping4": {"content": FPING4}}}
    d["services"].update({n: s for n, s in (("painel", painel), ("provisionar", provisionar)) if s["environment"]})
    if por_rede:
        r = cfg["rede"]
        d["networks"] = {"links": {"driver": "macvlan", "driver_opts": {"parent": r["placa"]}, "ipam": {"config": [{"subnet": r["faixa"], "gateway": r["roteador"]}]}}}
    if cfg["telegram"]["ligado"] or C.usa_rede_local(cfg):      # sem Telegram e sem módulos o servidor não precisa sair da rede interna
        d["services"]["zabbix-server"] = {"networks": {"interna": {}, "saida": {}}, "environment": {"ZBX_FPINGLOCATION": "/usr/local/bin/fping4"},
                                          "configs": [{"source": "fping4", "target": "/usr/local/bin/fping4", "mode": 0o555}]}
    return "# Gerado por: docker compose run --rm preparar. Não edite: mude o noc.yaml e rode de novo.\n" + json.dumps(d, ensure_ascii=False, indent=2) + "\n"


def segredos_dos_sinais(cfg):
    return [n for s in cfg["sinais"] for n in C.segredos_do_sinal(s).values()]


def ler_env(texto):
    return dict(x.split("=", 1) for x in texto.splitlines() if "=" in x and not x.lstrip().startswith("#"))


def env(cfg, atual, versao):
    """O .env completo. Mantém o que já existe e as linhas que a pessoa acrescentou."""
    a, t = ler_env(atual), {"ligado": cfg["telegram"]["ligado"]}
    fixo = {
        "COMPOSE_PROJECT_NAME": a.get("COMPOSE_PROJECT_NAME") or "noc", "COMPOSE_PATH_SEPARATOR": ":", "COMPOSE_FILE": "compose.yml:compose.noc.yml:compose.links.yml", "COMPOSE_REMOVE_ORPHANS": "1",
        "NOC_VERSAO": versao, "FUSO": cfg["fuso"],
        "PAINEL_PORTA": ("0.0.0.0" if cfg["painel"]["abrir_na_rede"] else "127.0.0.1") + ":%d" % cfg["painel"]["porta"], "ZABBIX_PORTA": "127.0.0.1:%d" % cfg["zabbix"]["porta"]}
    segredo = {"POSTGRES_PASSWORD": secrets.token_urlsafe(24), "ZABBIX_ADMIN_SENHA": secrets.token_urlsafe(18), "NOC_SAL": secrets.token_hex(24), "NOC_CHAVE_CONSULTAS": secrets.token_hex(24), "TELEGRAM_TOKEN": "", "TELEGRAM_CHAT": ""}
    segredo.update({s: "" for m, nomes in C.SEGREDOS.items() if cfg[m] for s in nomes})
    segredo.update({s: "" for s in segredos_dos_sinais(cfg)})
    if cfg["telegram"]["comandos"]:
        segredo["TELEGRAM_QUEM_PODE"] = ""
    segredo = {k: a.get(k) or v for k, v in segredo.items()}
    outros = {k: v for k, v in a.items() if k not in fixo and k not in segredo}
    linhas = ["# Senhas geradas neste computador. Não mande este arquivo para ninguém nem para o Git.", *("%s=%s" % x for x in segredo.items()),
              "# Gerado a partir do noc.yaml: mude lá, não aqui.", *("%s=%s" % x for x in fixo.items())]
    if outros:
        linhas += ["# Suas linhas", *("%s=%s" % x for x in outros.items())]
    return "\n".join(linhas) + "\n", t["ligado"] and not (segredo["TELEGRAM_TOKEN"] and segredo["TELEGRAM_CHAT"])


def gravar(p, texto, modo):
    dono = RAIZ.stat()
    novo = p.with_name(p.name + ".novo")
    novo.touch(mode=modo)
    novo.write_text(texto, encoding="utf-8", newline="\n")
    try:
        novo.chmod(modo)
        os.chown(novo, dono.st_uid, dono.st_gid)     # o Docker roda como root; o arquivo tem de ser de quem instalou
    except (OSError, AttributeError):
        pass                                          # pasta do Windows: não há dono para acertar
    novo.replace(p)


def pasta(nome, modo, dono, grupo):
    p = RAIZ / nome
    if not p.exists():
        p.mkdir(mode=modo)
        try:
            os.chown(p, dono, grupo)
        except (OSError, AttributeError):
            pass                                          # pasta do Windows


def main():
    arq = RAIZ / "noc.yaml"
    if not arq.exists():
        shutil.copyfile(RAIZ / "noc.exemplo.yaml", arq)
        gravar(arq, arq.read_text(encoding="utf-8"), 0o644)
        print("criei o noc.yaml a partir do exemplo")
    try:
        cfg = C.ler(arq)
    except C.ErroConfig as e:
        sys.exit("Configuração: %s" % e)
    e = RAIZ / ".env"
    texto, falta_telegram = env(cfg, e.read_text(encoding="utf-8") if e.exists() else "", hashlib.sha256(arq.read_bytes()).hexdigest()[:12])
    links = compose(cfg)
    # senão o Docker cria, e a pasta fica do root
    pasta("copias", 0o700, RAIZ.stat().st_uid, RAIZ.stat().st_gid)
    if cfg["telegram"]["comandos"]:
        pasta("bot", 0o755, 1000, 1000)          # é com este usuário que o bot roda
    gravar(e, texto, 0o600)
    gravar(RAIZ / "compose.links.yml", links, 0o644)
    if cfg["telegram"]["resumo_velocidade"] and not (cfg["telegram"]["ligado"] and cfg["medicao"]["velocidade_a_cada"]):
        print("aviso: resumo_velocidade precisa do Telegram ligado e do teste de velocidade ligado; por enquanto não será enviado.")
    comuns = [l["nome"] for l in cfg["links"] if l["saida"]["tipo"] == "comum"]
    print("pronto: %d link(s), %d destino(s). Senhas no arquivo .env (não mostro aqui)." % (len(cfg["links"]), len(cfg["destinos"])))
    if len(comuns) > 1:
        print("aviso: %s usam a mesma saída deste computador e vão medir a mesma internet. Veja docs/saida-por-link.md." % " e ".join(comuns))
    if cfg["medicao"]["falta_aceite"]:
        print("aviso: o teste de velocidade está DESLIGADO. Ele usa o Speedtest da Ookla, que é proprietário e só para uso pessoal, não comercial. "
              "Leia https://www.speedtest.net/about/eula e, se aceitar, ponha aceito_os_termos_da_ookla: true no noc.yaml. Em empresa, use librespeed (docs/velocidade.md).")
    if falta_telegram:
        print("aviso: o Telegram está ligado; preencha TELEGRAM_TOKEN e TELEGRAM_CHAT no .env antes de subir.")
    cheio = ler_env(texto)
    if cfg["telegram"]["comandos"] and not cheio.get("TELEGRAM_QUEM_PODE"):
        print("aviso: os comandos do bot estão ligados, mas ele não atende ninguém até você pôr o seu número em TELEGRAM_QUEM_PODE no .env (docs/bot.md).")
    if cfg["looking_glass"]["ligado"] and not (cfg["looking_glass"]["na_tela"] or cfg["telegram"]["comandos"]):
        print("aviso: o looking glass está ligado, mas ninguém pode usá-lo: ligue também na_tela ou os comandos do Telegram (docs/bot.md).")
    if cfg["looking_glass"]["na_tela"]:
        print("aviso: na_tela: true deixa qualquer pessoa que abra o painel mandar testes. O painel não tem senha: não o abra para a internet assim.")
    for m, s in modulos.faltam_segredos(cfg, cheio) + [("sinais", s) for s in segredos_dos_sinais(cfg) if not cheio.get(s)]:
        print("aviso: o módulo %s está ligado; preencha %s no .env antes de subir (docs/%s.md)." % (m, s, "sinais" if m == "sinais" else "modulos"))
    print("agora rode: docker compose up -d --build")


if __name__ == "__main__":
    main()
