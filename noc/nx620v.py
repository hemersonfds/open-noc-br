"""Lê o sinal do modem 5G TP-Link NX620v, pelo SSH do próprio aparelho.

Adaptado do nx620v-suite, de londresarthur (https://github.com/londresarthur/nx620v-suite). Este arquivo continua sob a GPL-3.0
(licencas/GPL-3.0.txt); o resto do projeto é AGPL-3.0. Foi londresarthur que descobriu como conversar com este modem. Vieram de lá: a
entrada na página de administração com a criptografia da TP-Link, o comando que liga o SSH e o jeito de decifrar as respostas de AT+ECELL e
AT+EDMFAPP. Mudado em dezembro de 2026: só a leitura foi trazida, em funções menores, sem gravar nada no modem além do que está escrito abaixo.

O que este programa muda no modem:
  - liga o SSH, só se você puser "ligar_ssh: true" e só quando ele estiver desligado (volta a desligar quando o modem reinicia);
  - apaga da memória os restos que o próprio comando de leitura do modem deixa em /var/tmp, que se acumulam até ele reiniciar.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from .leitores import ErroSinal

# A lista é fixa e só tem consulta. AT vai pelo mobile_cli: o outro caminho do modem (mipc_wan_cli) disputa a porta com a conexão e a derruba.
COMANDOS = [("LIGADO", "cat /proc/uptime"), ("CELULA", "/usr/sbin/mobile_cli send_at_cmd 'AT+ECELL' 2>&1"), ("BANDAS", "/usr/sbin/mobile_cli send_at_cmd 'AT+EDMFAPP=6,4' 2>&1"),
            ("CALOR", "/usr/sbin/mobile_cli send_at_cmd 'AT+QTEMP' 2>&1")]
# Cada consulta deixa dois arquivos mp_clnt_<processo> em /var/tmp. Só apaga o que não está em uso e cujo processo já acabou.
LIMPEZA = ("(cd /var/tmp && ls | awk 'BEGIN{while((getline l < \"/proc/net/unix\")>0) if(match(l,/mp_clnt_[0-9]+/)) u[substr(l,RSTART,RLENGTH)]=1} "
           "/^mp_clnt_[0-9]+(_resp)?$/{b=$0; sub(/_resp$/,\"\",b); if(b in u) next; f=\"/proc/\" substr(b,9) \"/comm\"; r=(getline x < f); close(f); if(r>0) next; print; if(++n>=2000) exit}' "
           "| while read -r a; do rm -f \"$a\"; done) 2>/dev/null")

def _tabela():
    """A tabela de troca do AES (FIPS-197, 5.1.1), calculada."""
    s, p, q = [0x63] * 256, 1, 1
    while True:
        p ^= (p << 1 ^ (0x1B if p & 128 else 0)) & 255        # p vezes 3; q dividido por 3: um é sempre o inverso do outro
        q ^= q << 1
        q ^= q << 2
        q ^= q << 4
        q &= 255
        q ^= 9 if q & 128 else 0
        s[p] = 0x63 ^ q ^ (q << 1 | q >> 7) & 255 ^ (q << 2 | q >> 6) & 255 ^ (q << 3 | q >> 5) & 255 ^ (q << 4 | q >> 4) & 255
        if p == 1:
            return bytes(s)


_SBOX = _tabela()


def aes_cbc(chave, iv, texto):
    """AES-128-CBC com PKCS#7. O Python não traz AES, e é só isto que o modem pede."""
    dobro = lambda a: ((a << 1) ^ 0x1B) & 255 if a & 128 else a << 1  # noqa: E731
    w, rcon = [list(chave[i:i + 4]) for i in range(0, 16, 4)], 1
    for i in range(4, 44):
        t = w[i - 1]
        if i % 4 == 0:
            t = [_SBOX[b] for b in t[1:] + t[:1]]
            t[0] ^= rcon
            rcon = dobro(rcon)
        w.append([a ^ b for a, b in zip(w[i - 4], t)])
    voltas = [sum(w[i:i + 4], []) for i in range(0, 44, 4)]
    falta = 16 - len(texto) % 16
    texto, saida, anterior = texto + bytes([falta]) * falta, b"", iv
    for i in range(0, len(texto), 16):
        s = [a ^ b ^ k for a, b, k in zip(texto[i:i + 16], anterior, voltas[0])]
        for n in range(1, 11):
            s = [_SBOX[s[(j + 4 * (j % 4)) % 16]] for j in range(16)]
            if n < 10:
                m = []
                for c in range(0, 16, 4):
                    a, t = s[c:c + 4], s[c] ^ s[c + 1] ^ s[c + 2] ^ s[c + 3]
                    m += [a[j] ^ t ^ dobro(a[j] ^ a[(j + 1) % 4]) for j in range(4)]
                s = m
            s = [a ^ k for a, k in zip(s, voltas[n])]
        anterior = bytes(s)
        saida += anterior
    return saida


class _Pagina:
    """A página de administração do modem, só para ligar o SSH. Sempre sai da conta no fim: ela aceita uma pessoa de cada vez."""

    def __init__(self, endereco, senha):
        self.base, self.cab, self.senha = "http://" + endereco, {"Referer": "http://%s/superadmin" % endereco}, senha

    def _pede(self, caminho, corpo=None):
        pedido = urllib.request.Request(self.base + caminho, corpo, dict(self.cab, **({"Content-Type": "text/plain"} if corpo is not None else {})))
        with urllib.request.urlopen(pedido, timeout=15) as r:
            return r.headers, r.read(500_000).decode("utf-8", "replace")

    def _cifra(self, pedido, entrada=False):
        dados = base64.b64encode(aes_cbc(self.k.encode(), self.iv.encode(), json.dumps(pedido, separators=(",", ":")).encode() + (b"" if entrada else b"\r\n"))).decode()
        conta = ("key=%s&iv=%s&" % (self.k, self.iv) if entrada else "") + "h=%s&s=%d" % (self.resumo, self.seq + len(dados))
        conta = conta.encode()
        # RSA de 512 bits sem enchimento, em pedaços de 64 bytes: é o que o modem entende
        sinal = "".join("%0128x" % pow(int.from_bytes(conta[i:i + 64].ljust(64, b"\0"), "big"), self.e, self.n) for i in range(0, len(conta), 64))
        return ("sign=%s\r\ndata=%s\r\n" % (sinal, dados)).encode()

    def _manda(self, onde, operacao, dados, entrada=False):
        return self._pede("/cgi_gdpr?9", self._cifra({"data": dados, "operation": operacao, "oid": onde}, entrada))

    def ligar_ssh(self):
        zero = {"stack": "0,0,0,0,0,0", "pstack": "0,0,0,0,0,0"}
        try:
            self._pede("/superadmin")
            _, p = self._pede("/cgi/getGDPRParm", b"")
            self.n, self.e, self.seq = (int(re.search(r'var\s+%s="([0-9A-Fa-f]+)"' % x, p)[1], b) for x, b in (("nn", 16), ("ee", 16), ("seq", 10)))
            self.resumo = hashlib.md5(("admin" + self.senha).encode(), usedforsecurity=False).hexdigest()
            self.k, self.iv = ("%016d" % secrets.randbelow(10 ** 16) for _ in range(2))
            b64 = lambda x: base64.b64encode(x.encode()).decode()  # noqa: E731
            cab, _ = self._manda("/cgi/login", "cgi", dict(zero, UserName=b64("admin"), Passwd=b64(self.senha), Action="1"), entrada=True)
            biscoito = cab.get("Set-Cookie") or ""
            if "JSESSIONID=" not in biscoito or "deleted" in biscoito:
                raise ErroSinal("a página do modem não aceitou a senha, ou outra pessoa está nela")
            self.cab["Cookie"] = biscoito.split(";", 1)[0]
            try:                          # daqui em diante a conta está aberta: aconteça o que acontecer, sai dela
                m = re.search(r'var\s+token\s*=\s*"([^"]+)"', self._pede("/superadmin")[1])
                if not m:
                    raise ErroSinal("a página do modem não é a que este leitor conhece")
                self.cab.update(TokenID=m[1], Referer=self.base + "/")
                self._manda("DEV2_SSH_CFG", "so", dict(zero, localEnabled="1", sessionLifeTime="7200"))
            finally:
                self._manda("/cgi/logout", "cgi", zero)
        except (OSError, TypeError, ValueError):
            raise ErroSinal("não consegui ligar o SSH pela página do modem") from None


def _ssh(endereco, porta, senha, prazo=60):
    """O SSH deste modem não aceita comando direto: a lista vai pela entrada. A chave dele muda a cada reinício, então não há como conferir."""
    roteiro = "export PATH=/sbin:/usr/sbin:/bin:/usr/bin\n" + "".join("echo '@@%s@@'\n%s\n" % c for c in COMANDOS) + LIMPEZA + "\necho '@@FIM@@'\nexit\n"
    with tempfile.TemporaryDirectory() as pasta:
        ajuda = Path(pasta, "senha.sh")
        ajuda.write_text('#!/bin/sh\nprintf "%s\\n" "$SENHA_DO_MODEM"\n', encoding="ascii")
        ajuda.chmod(0o700)
        try:
            p = subprocess.run(["ssh", "-4", "-T", "-p", str(porta), "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "PubkeyAuthentication=no", "-o", "PreferredAuthentications=password",
                                "-o", "NumberOfPasswordPrompts=1", "-o", "ConnectTimeout=10", "-o", "LogLevel=ERROR", "admin@" + endereco], input=roteiro.encode(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               timeout=prazo, start_new_session=True, env=dict(os.environ, SENHA_DO_MODEM=senha, SSH_ASKPASS=str(ajuda), SSH_ASKPASS_REQUIRE="force"))
        except subprocess.TimeoutExpired:
            raise ErroSinal("o modem não respondeu a tempo") from None
    return p.stdout.decode("utf-8", "replace")


# ---------------------------------------------------------------- decifrar
# Número do canal -> banda (3GPP). Só as que se encontram no Brasil.
_4G = [(0, 599, 1), (600, 1199, 2), (1200, 1949, 3), (1950, 2399, 4), (2400, 2649, 5), (2750, 3449, 7), (3450, 3799, 8), (9210, 9659, 28), (37750, 38249, 38), (38650, 39649, 40), (39650, 41589, 41), (66436, 67335, 66)]
_5G = [(151600, 160600, 28), (173800, 178800, 5), (185000, 192000, 8), (361000, 376000, 3), (422000, 434000, 1), (460000, 480000, 40), (524000, 538000, 7), (620000, 653333, 78)]
_SEM = {255, 65535, -32768, 2147483647, -2147483648}                 # como o modem escreve "não medi"


def _inteiros(texto):
    return [int(x) if re.fullmatch(r"-?\d+", x.strip()) else None for x in texto.split(",")]


def _banda(canal, tabela, letra):
    return next((letra + str(b) for de, ate, b in tabela if canal is not None and de <= canal <= ate), None)


def celulas(texto):
    """AT+ECELL: a célula 4G e a 5G em uso. São 15 campos por célula, e a primeira de cada tipo é a que serve."""
    m = re.search(r"\+ECELL:\s*(\d+)\s*,(.+)", texto)
    if not m:
        return {}
    v, saida = _inteiros(m[2]), {}
    entre = lambda x, de, ate: round(x, 1) if x is not None and de <= x <= ate else None  # noqa: E731
    for i in range(min(int(m[1]), len(v) // 15)):
        c = [None if x in _SEM else x for x in v[i * 15:i * 15 + 15]]
        tipo, canal = c[0], c[14]
        e5g = tipo in (8, 10, 11, 12) or (tipo == 13 and (canal or 0) >= 100000)
        if not e5g and tipo not in (7, 9, 13, 14):
            continue
        if e5g:
            rsrp, rsrq, sinr = entre(-156 + c[6] if c[6] else None, -156, -25), entre(-43 + c[7] / 2 if c[7] else None, -43, 20), entre(-23 + c[11] / 2 if c[11] is not None else None, -23, 45)
        else:
            rsrp = entre(c[8] / 4 if c[8] else None, -145, -1) or entre(-140 + c[6] if c[6] else None, -145, -1)
            rsrq, sinr = entre(c[9] / 4 if c[9] is not None else None, -40, 0), entre(c[11], -30, 60)
        fim = "" if e5g else "_4g"
        if rsrp is not None and "rsrp" + fim not in saida:
            saida.update({"rsrp" + fim: rsrp, "rsrq" + fim: rsrq, "sinr" + fim: sinr, "banda" + fim: _banda(canal, _5G if e5g else _4G, "n" if e5g else "B")})
    return {k: x for k, x in saida.items() if x is not None}


def agregadas(texto):
    """AT+EDMFAPP=6,4: todas as bandas somadas na conexão, como "B7+B3" e "n78". Portadora configurada e parada não conta."""
    bandas = {"banda": [], "banda_4g": []}
    for nome, resto in re.findall(r'\+EDMFAPP:\s*6,4,\s*"((?:LTE|NR) [^"]+)"\s*,([^\r\n]*)', texto):
        v = _inteiros(resto)
        if "PCC" not in nome:
            if len(v) < 3 or not (v[0] or v[1]):
                continue
            v = v[2:]
        if v and v[0] and 0 < v[0] < 255:
            bandas["banda" if nome.startswith("NR") else "banda_4g"].append(("n" if nome.startswith("NR") else "B") + str(v[0]))
    return {k: "+".join(x)[:40] for k, x in bandas.items() if x}


def decifrar(texto):
    p = re.split(r"@@([A-Z]+)@@\r?\n?", texto)
    b = dict(zip(p[1::2], p[2::2]))
    saida = celulas(b.get("CELULA", ""))
    if saida:                             # sem célula em uso, a lista de bandas é a da última conexão
        saida.update({k: x for k, x in agregadas(b.get("BANDAS", "")).items() if k.replace("banda", "rsrp") in saida})
    m, t = re.match(r"\s*(\d+)", b.get("LIGADO", "")), re.search(r'\+QTEMP:\s*"soc_max","(-?\d+(?:\.\d+)?)"', b.get("CALOR", ""))
    if m:
        saida["ligado"] = int(m[1])
    if t:
        saida["temperatura"] = float(t[1])
    return saida


def nx620v(s, segredos):
    senha, porta = segredos["SENHA"], s.get("porta", 22)
    texto = _ssh(s["endereco"], porta, senha)
    if "@@FIM@@" not in texto:
        if "denied" in texto.lower():
            raise ErroSinal("o modem não aceitou a senha")
        if not s["ligar_ssh"]:
            raise ErroSinal("o SSH do modem está desligado; veja ligar_ssh em docs/sinais.md")
        _Pagina(s["endereco"], senha).ligar_ssh()
        time.sleep(2)
        texto = _ssh(s["endereco"], porta, senha)
        if "@@FIM@@" not in texto:
            raise ErroSinal("liguei o SSH do modem, mas ele não respondeu")
    saida = decifrar(texto)
    if not {"rsrp", "rsrp_4g"} & set(saida):
        raise ErroSinal("o modem respondeu, mas não está preso a nenhuma antena")
    return saida
