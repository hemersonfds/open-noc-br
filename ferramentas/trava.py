#!/usr/bin/env python3
"""Impede que dado pessoal ou segredo entre no repositório. Só usa o Python, sem instalar nada.

  python ferramentas/trava.py               tudo o que iria para o Git (arquivos novos incluídos)
  python ferramentas/trava.py --commit      só o que está no commit que vai ser feito, mais o autor dele
  python ferramentas/trava.py --historico   também cada linha já acrescentada na história e o autor de cada commit
  python ferramentas/trava.py --mensagem A  o texto da mensagem de commit no arquivo A

Procura: endereço IP real, MAC, e-mail, senha, chave, token, coordenada de casa em foto, arquivo que não deveria estar aqui
e os SEUS termos proibidos. Esses ficam numa lista fora do repositório, um por linha (domínio, nome, número de contrato...):
  git config noc.termos CAMINHO    ou a variável NOC_TERMOS    ou o arquivo .noc-termos-proibidos.txt na sua pasta pessoal
Nunca mostra o que achou, só onde: a saída do CI é pública.
"""
import argparse
import ipaddress
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

AQUI = Path(__file__).resolve().parent
DOCUMENTACAO = [ipaddress.ip_network(x) for x in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32")]
# endereços que não são de ninguém em particular: este computador, "qualquer um" e resolvedores públicos conhecidos
PUBLICOS = {ipaddress.ip_address(x) for x in ("0.0.0.0", "127.0.0.1", "127.0.0.11", "255.255.255.255", "::", "::1", "1.1.1.1", "1.0.0.1", "8.8.8.8", "8.8.4.4", "9.9.9.9", "149.112.112.112")}
IPV4 = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?![\w]|\.\d)")
IPV6 = re.compile(r"(?<![\w:.])(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4}(?![\w:])", re.I)
MAC = re.compile(r"(?<![0-9a-f:-])[0-9a-f]{2}([:-])(?:[0-9a-f]{2}\1){4}[0-9a-f]{2}(?![0-9a-f:-])|\b[0-9a-f]{4}\.[0-9a-f]{4}\.[0-9a-f]{4}\b", re.I)
EMAIL = re.compile(r"[a-z0-9._%+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}", re.I)
EMAIL_LIVRE = re.compile(r"@(?:.+\.)?(?:example\.(?:com|org|net)|exemplo\.com|users\.noreply\.github\.com)$|^noreply@|^git@github\.com$", re.I)
CHAVES = [
    ("chave privada", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY")),
    ("token do Telegram", re.compile(r"(?<!\d)\d{8,10}:[A-Za-z0-9_-]{35}(?![A-Za-z0-9_-])")),
    ("token do GitHub", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})")),
    ("chave da AWS", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("chave de serviço", re.compile(r"\b(?:sk-[A-Za-z0-9_-]{20,}|xox[abposr]-[A-Za-z0-9-]{10,}|AIza[A-Za-z0-9_-]{35})")),
    ("token de sessão", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}")),
    ("sequência que parece chave", re.compile(r"(?<![0-9a-zA-Z])[0-9a-f]{40,128}(?![0-9a-zA-Z])", re.I)),
]
SENHA = re.compile(r"""(?:senha|password|passwd|passwort|secret|segredo|token|api_?key|apikey|community|psk)[a-z_]*["']?\s*[:=]\s*(["']?)([^\s"',;)}\]]{6,})\1""", re.I)
SENHA_LIVRE = re.compile(r"""^(?:[$%<{(*]|[A-Za-z_][\w.]*[(\[.]|(?:true|false|none|null|str|string)$)|^\W+$|\.\.\.$""", re.I)
ARQUIVOS = re.compile(r"(?:^|/)(?:\.env(?!\.exemplo$)[^/]*|id_(?:rsa|ed25519|ecdsa)[^/]*|[^/]+\.(?:pem|key|p12|pfx|jks|keystore|apk|kdbx|pcap(?:ng)?|har|sqlite3?|db|sql|copia|gz|zip|7z|bak|log|xlsx?|docx?|pdf))$|^noc\.yaml$|^compose\.links\.yml$", re.I)


def git(*a, binario=False):
    r = subprocess.run(["git", "-c", "core.quotepath=off", *a], cwd=AQUI.parent, capture_output=True)
    if r.returncode:
        raise SystemExit("trava: git %s falhou: %s" % (a[0], r.stderr.decode("utf-8", "replace").strip()))
    return r.stdout if binario else r.stdout.decode("utf-8", "replace")


def simples(t):
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if not unicodedata.combining(c))


def termos():
    """Os termos da pessoa e de onde vieram. Lista pedida e não encontrada é erro: uma trava desligada sem aviso é pior que nenhuma."""
    try:
        cfg = subprocess.run(["git", "config", "--path", "noc.termos"], cwd=AQUI.parent, capture_output=True, text=True, encoding="utf-8").stdout.strip()
    except OSError:
        cfg = ""
    pedido = os.environ.get("NOC_TERMOS") or cfg
    p = Path(pedido) if pedido else Path.home() / ".noc-termos-proibidos.txt"
    if p.is_file():
        texto = p.read_text(encoding="utf-8-sig")
    elif pedido:
        raise SystemExit("trava: não achei a lista de termos proibidos configurada")
    else:
        texto = os.environ.get("NOC_TERMOS_TEXTO", "")
    return [simples(x.strip()) for x in texto.splitlines() if len(x.strip()) >= 3 and not x.startswith("#")]


def batem(texto, proibidos):
    """Os números dos termos achados no texto. A linha "+palavra" da lista libera só aquela palavra inteira, mesmo que contenha um termo."""
    s = simples(texto)
    for livre in (p[1:] for p in proibidos if p.startswith("+")):
        s = re.sub(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(livre), " ", s)
    return [n for n, p in enumerate(proibidos, 1) if not p.startswith("+") and p in s]


def liberados():
    """Valores exatos que parecem segredo e não são, cada um com o motivo ao lado."""
    p = AQUI / "trava-liberados.txt"
    return {x.split()[0].lower() for x in p.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")} if p.exists() else set()


def _ip_ruim(texto):
    try:
        ip = ipaddress.ip_address(texto)
    except ValueError:
        return None
    if ip in PUBLICOS or any(ip in r for r in DOCUMENTACAO if r.version == ip.version):
        return None
    if ip.version == 6 and len(texto.replace(":", "")) < 5:
        return None                       # "::", "a::b": pseudo-elemento de CSS, fatia de lista
    return "endereço IP público" if ip.is_global else "endereço IP interno"


def achados(linha, proibidos=(), livres=frozenset()):
    """Os tipos de problema de uma linha, sem o valor."""
    r = []
    for m in list(IPV4.finditer(linha)) + list(IPV6.finditer(linha)):
        if m[0].lower() not in livres and (t := _ip_ruim(m[0])):
            r.append(t)
    r += ["endereço MAC" for m in MAC.finditer(linha) if not m[0].lower().replace("-", ":").startswith("00:00:5e:00:53") and m[0].lower() not in livres]
    r += ["e-mail" for m in EMAIL.finditer(linha) if not EMAIL_LIVRE.search(m[0])]
    for nome, regra in CHAVES:
        r += [nome for m in regra.finditer(linha) if m[0].lower() not in livres]
    r += ["senha ou token escrito" for m in SENHA.finditer(linha) if not SENHA_LIVRE.search(m[2]) and m[2].lower() not in livres and re.search(r"\d", m[2])]
    if proibidos:
        r += ["termo proibido nº %d da sua lista" % n for n in batem(linha, proibidos)]
    return sorted(set(r))


def do_arquivo(nome, dados, proibidos, livres):
    r = [(nome, 0, "arquivo que não deve ir para o Git")] if ARQUIVOS.search(nome) else []
    r += [(nome, 0, x + " no nome do arquivo") for x in achados(nome, proibidos, livres)]
    if b"\0" in dados[:8000]:
        # imagem e outros binários: não há linha para ler, mas a foto do celular leva o lugar e o texto escondido fica em claro
        if b"Exif\0\0" in dados[:200000] or b"eXIf" in dados[:200000]:
            r.append((nome, 0, "imagem com dados da câmera ou do lugar"))
        dados = b"\n".join(re.findall(rb"[\x20-\x7e]{6,}", dados)) if proibidos else b""
        return r + [(nome, 0, "termo proibido nº %d da sua lista" % n) for n in batem(dados.decode("ascii", "replace"), proibidos) if len(proibidos[n - 1]) >= 5]
    for n, linha in enumerate(dados.decode("utf-8", "replace").splitlines(), 1):
        r += [(nome, n, x) for x in achados(linha, proibidos, livres)]
    return r


def autor_ruim(email):
    return not EMAIL_LIVRE.search(email) and email.lower() != "noreply@github.com"


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--commit", action="store_true")
    a.add_argument("--historico", action="store_true")
    a.add_argument("--mensagem")
    o = a.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    proibidos, livres, r, lidos = termos(), liberados(), [], 0
    if o.mensagem:
        texto = Path(o.mensagem).read_text(encoding="utf-8", errors="replace").split("\n# ------------------------ >8")[0]
        for n, linha in enumerate(texto.splitlines(), 1):
            if not linha.startswith("#"):
                r += [("mensagem do commit", n, x) for x in achados(linha, proibidos, livres)]
    elif o.commit:
        for nome in git("diff", "--cached", "--name-only", "--diff-filter=d", "-z").split("\0")[:-1]:
            r += do_arquivo(nome, git("show", ":" + nome, binario=True), proibidos, livres)
            lidos += 1
        for quem in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
            m = re.search(r"(.*) <(.*)>", git("var", quem))
            if m and (autor_ruim(m[2]) or batem(m[1], proibidos)):
                r.append(("autor do commit", 0, "e-mail ou nome pessoal: use o endereço noreply da sua conta do GitHub (docs/contribuir.md)"))
    else:
        for nome in git("ls-files", "-co", "--exclude-standard", "-z").split("\0")[:-1]:
            p = AQUI.parent / nome
            if p.is_file():
                r += do_arquivo(nome, p.read_bytes(), proibidos, livres)
                lidos += 1
        if o.historico and git("rev-list", "--all", "--max-count=1").strip():
            for linha in git("log", "--all", "--format=%h%x09%ae%x09%ce").splitlines():
                h, ae, ce = linha.split("\t")
                if autor_ruim(ae) or autor_ruim(ce):
                    r.append(("commit " + h, 0, "autor com e-mail pessoal"))
            onde, arquivo = "", ""
            for linha in git("log", "--all", "-p", "--no-color", "--no-ext-diff", "--format=commit %h%n%B").splitlines():
                if linha.startswith("commit "):
                    onde = linha[:20]
                elif linha.startswith("+++ "):
                    arquivo = linha[6:]
                    r += [("%s, %s" % (onde, arquivo), 0, "arquivo que não deve ir para o Git")] if ARQUIVOS.search(arquivo) else []
                elif not linha.startswith(("-", "index ", "diff ", "@@")):
                    r += [("%s, %s" % (onde, arquivo), 0, x) for x in achados(linha[1:] if linha.startswith("+") else linha, proibidos, livres)]
    for nome, n, tipo in sorted(set(r)):
        print("%s%s: %s" % (nome, ":%d" % n if n else "", tipo))
    lista = "%d termo(s) seus" % sum(not p.startswith("+") for p in proibidos) if proibidos else "SEM lista de termos seus (leia docs/contribuir.md)"
    print("trava: %s, %s" % ("%d problema(s)" % len(set(r)) if r else "nada encontrado", ("%d arquivo(s), " % lidos if lidos else "") + lista))
    sys.exit(1 if r else 0)


if __name__ == "__main__":
    main()
