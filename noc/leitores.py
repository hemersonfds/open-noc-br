"""Como ler o sinal em cada aparelho. Só leitura: nenhum leitor daqui muda configuração.

Cada função recebe o item de "sinais" do noc.yaml e os segredos dele, e devolve {medida: valor}. O que o aparelho não disse não aparece no
resultado: nada vira zero. O do modem NX620v fica em nx620v.py.
"""
import json
import math
import re
import socket
import struct
import time
import urllib.error
import urllib.request

from . import config as C


class ErroSinal(Exception):
    """A mensagem vai para a tela: diz o motivo, sem endereço nem senha."""


def _pagina(url, prazo=15, **cabecalhos):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=cabecalhos), timeout=prazo) as r:
            return json.loads(r.read(2_000_000).decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        raise ErroSinal("o aparelho recusou a leitura (pede senha)" if e.code in (401, 403) else "o aparelho não tem essa página (HTTP %d)" % e.code) from None
    except ValueError:
        raise ErroSinal("a resposta não é a que este leitor conhece") from None


# ---------------------------------------------------------------- fibra: ONU com chip Realtek, por telnet
class _Telnet:
    def __init__(self, endereco, porta=23, prazo=20):
        self.fim, self.texto = time.monotonic() + prazo, b""
        self.s = socket.create_connection((endereco, porta), timeout=8)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.s.close()

    def _negocia(self, dados):
        """Tira os comandos do protocolo do meio do texto e recusa toda opção que o aparelho oferecer."""
        saida, i = bytearray(), 0
        while i < len(dados):
            if dados[i] != 255:
                saida.append(dados[i])
                i += 1
            elif i + 1 < len(dados) and dados[i + 1] == 255:
                saida.append(255)
                i += 2
            elif i + 2 < len(dados) and dados[i + 1] in (251, 252, 253, 254):
                if dados[i + 1] in (251, 253):          # WILL -> DONT, DO -> WONT
                    self.s.sendall(bytes([255, 254 if dados[i + 1] == 251 else 252, dados[i + 2]]))
                i += 3
            elif i + 1 < len(dados) and dados[i + 1] == 250:
                f = dados.find(b"\xff\xf0", i)
                if f < 0:
                    return bytes(saida), dados[i:]
                i = f + 2
            elif i + 2 >= len(dados):
                return bytes(saida), dados[i:]           # comando cortado no meio: espera o resto
            else:
                i += 2
        return bytes(saida), b""

    def ate(self, padrao):
        """Lê até o texto novo casar com o padrão e devolve o que veio."""
        lido, resto = self.texto, b""
        while not re.search(padrao, lido):
            falta = self.fim - time.monotonic()
            if falta <= 0 or len(lido) > 100_000:
                raise ErroSinal("o aparelho não respondeu como este leitor espera")
            self.s.settimeout(falta)
            parte = self.s.recv(4096)
            if not parte:
                raise ErroSinal("o aparelho encerrou a conversa")
            novo, resto = self._negocia(resto + parte)
            lido += novo
        self.texto = b""
        return lido.decode("latin-1")

    def manda(self, texto):
        self.s.sendall(texto.encode() + b"\r")


def onu_realtek(s, segredos):
    """Vale para as ONUs que, no telnet, têm o comando "diag" com "pon get transceiver". Só estes comandos são enviados."""
    saida, pronto = {}, rb"[#>$] ?$"
    with _Telnet(s["endereco"], s.get("porta", 23)) as t:
        t.ate(rb"(?i)(login|user ?name): ?$")
        t.manda(segredos["USUARIO"])
        t.ate(rb"(?i)password: ?$")
        t.manda(segredos["SENHA"])
        if not re.search(r"[#>$] ?$", t.ate(rb"(?i)([#>$] ?$|incorrect|fail|denied|login: ?$)")):
            raise ErroSinal("o aparelho não aceitou o usuário e a senha")
        t.manda("diag")
        t.ate(rb"> ?$")
        for campo in ("rx", "tx"):
            t.manda("pon get transceiver %s-power" % campo)
            m = re.search(r"%s Power:\s*(-?\d+(?:\.\d+)?)\s*dBm" % campo, t.ate(pronto), re.I)
            if m:
                saida[campo] = float(m[1])
        t.manda("exit")
        t.manda("exit")
    if not saida:
        raise ErroSinal("o aparelho entrou, mas não informou o sinal")
    return saida


# ---------------------------------------------------------------- cabo: Sagemcom F@ST 3896
def sagemcom_f3896(s, _):
    """Lê a página de estado do modem. O formato foi documentado pelo projeto modem-stats para o Superhub 5 (ver TERCEIROS.md)."""
    base = "http://%s/rest/v1/cablemodem/" % s["endereco"]
    try:
        desce = [c for c in _pagina(base + "downstream")["downstream"]["channels"] if c.get("lockStatus") is not False]
        sobe = [c for c in _pagina(base + "upstream")["upstream"]["channels"] if c.get("lockStatus") is not False]
        # nos canais do DOCSIS 3.1 este modem informa os números multiplicados por 10
        rx = [c["power"] / (10 if c.get("channelType") == "ofdm" else 1) for c in desce]
        snr = [c["rxMer"] / 10 if c.get("channelType") == "ofdm" else c["snr"] for c in desce if c.get("rxMer") or c.get("snr")]
        tx = [c["power"] / (10 if c.get("channelType") == "ofdma" else 1) for c in sobe]
        erros = sum(c.get("uncorrectedErrors") or 0 for c in desce)
    except (KeyError, TypeError, AttributeError):
        raise ErroSinal("a resposta não é a que este leitor conhece") from None
    if not rx:
        raise ErroSinal("o modem não está preso a nenhum canal")
    saida = {"rx": round(sum(rx) / len(rx), 1), "canais": len(rx), "canais_tx": len(tx), "erros": erros}
    if snr:
        saida["snr"] = round(min(snr), 1)
    if tx:
        saida["tx"] = round(max(tx), 1)
    return saida


# ---------------------------------------------------------------- satélite: antena Starlink, por gRPC
# Uma pergunta só (get_status), feita com o mínimo do HTTP/2 que o gRPC pede: assim não é preciso instalar nada.
# A posição e o número de série da antena vêm na mesma conversa e são ignorados de propósito.
_CAUSA = {1: "Ligando", 2: "Guardada", 3: "Desligada por calor", 4: "Procurando satélite", 5: "Sem satélite", 6: "Obstruída", 7: "Sem sinal de descida", 8: "Sem resposta da rede",
          9: "Movendo a antena", 10: "Testando o cabo", 11: "Dormindo", 13: "Procurando satélite", 14: "Transmissão bloqueada"}
_AVISO = {1: "motor travado", 2: "desligada por calor", 3: "mais lenta por calor", 4: "fora do endereço", 5: "mastro torto", 6: "cabo de rede lento", 10: "fonte quente", 16: "motor fraco",
          17: "sinal abaixo do previsto", 18: "cabo de rede a 100 Mbps", 20: "água na antena", 21: "água no roteador", 23: "sem cabo de rede"}


def _campos(b):
    """Abre uma mensagem do protobuf: {número do campo: valor}. Número com vírgula vem em 4 bytes; bloco vem como bytes."""
    saida, i = {}, 0

    def inteiro():
        nonlocal i
        v = passo = 0
        while True:
            x = b[i]
            i += 1
            v |= (x & 127) << passo
            passo += 7
            if x < 128:
                return v
    while i < len(b):
        t = inteiro()
        campo, tipo = t >> 3, t & 7
        if tipo == 0:
            saida[campo] = inteiro()
        elif tipo == 5:
            saida[campo] = struct.unpack("<f", b[i:i + 4])[0]
            i += 4
        elif tipo == 1:
            i += 8
        elif tipo == 2:
            n = inteiro()
            if i + n > len(b):
                raise ValueError("mensagem cortada")
            saida[campo] = b[i:i + n]
            i += n
        else:
            raise ValueError("tipo desconhecido")
    return saida


def _grpc(endereco, porta, caminho, pedido, prazo=10):
    quadro = lambda tipo, marcas, fluxo, dados=b"": len(dados).to_bytes(3, "big") + bytes([tipo, marcas]) + fluxo.to_bytes(4, "big") + dados  # noqa: E731
    texto = lambda x: bytes([len(x)]) + x.encode()  # noqa: E731
    # POST, http, caminho, autoridade, content-type e te, do jeito mais simples do HPACK (sem compressão)
    cab = b"\x83\x86\x04" + texto(caminho) + b"\x01" + texto("%s:%d" % (endereco, porta)) + b"\x0f\x10" + texto("application/grpc") + b"\x00" + texto("te") + texto("trailers")
    fim, corpo, sobra = time.monotonic() + prazo, b"", b""
    with socket.create_connection((endereco, porta), timeout=prazo) as s:
        s.sendall(b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n" + quadro(4, 0, 0) + quadro(1, 4, 1, cab) + quadro(0, 1, 1, b"\0" + struct.pack(">I", len(pedido)) + pedido))
        while True:
            while len(sobra) < 9 or len(sobra) < 9 + int.from_bytes(sobra[:3], "big"):
                falta = fim - time.monotonic()
                if falta <= 0 or len(sobra) > 1_000_000:
                    raise ErroSinal("a antena não respondeu a tempo")
                s.settimeout(falta)
                parte = s.recv(16384)
                if not parte:
                    raise ErroSinal("a antena encerrou a conversa")
                sobra += parte
            n, tipo, marcas, fluxo = int.from_bytes(sobra[:3], "big"), sobra[3], sobra[4], int.from_bytes(sobra[5:9], "big") & 0x7FFFFFFF
            dados, sobra = sobra[9:9 + n], sobra[9 + n:]
            if tipo == 4 and not marcas & 1:
                s.sendall(quadro(4, 1, 0))
            elif tipo == 6 and not marcas & 1:
                s.sendall(quadro(6, 1, 0, dados))
            elif tipo in (3, 7):
                raise ErroSinal("a antena recusou a pergunta")
            elif fluxo == 1 and tipo == 0:
                corpo += dados[1:len(dados) - dados[0]] if marcas & 8 else dados
            if fluxo == 1 and tipo in (0, 1) and marcas & 1:
                break
    if len(corpo) < 5 or corpo[0] or len(corpo) < 5 + int.from_bytes(corpo[1:5], "big"):
        raise ErroSinal("a antena recusou a pergunta")
    return corpo[5:5 + int.from_bytes(corpo[1:5], "big")]


def estado_starlink(bruto):
    try:
        d = _campos(_campos(bruto)[2004])
        obst, avisos, queda = _campos(d.get(1004, b"")), _campos(d.get(1005, b"")), _campos(d[1014]) if 1014 in d else None
        ligada = _campos(d.get(2, b"")).get(1)
    except (KeyError, ValueError, IndexError, TypeError, struct.error):
        raise ErroSinal("a resposta não é a de uma antena Starlink") from None
    bom = lambda v: v is not None and math.isfinite(v)  # noqa: E731
    saida = {"estado": C.CONECTADA if queda is None else _CAUSA.get(queda.get(1), "Sem conexão"), "avisos": ", ".join(t for n, t in _AVISO.items() if avisos.get(n)) or C.SEM_AVISO}
    perda, ping, tapado = d.get(1003, 0.0), d.get(1009), obst.get(1, 0.0)      # valor zero não é transmitido
    if bom(perda):
        saida["perda"] = round(min(1, max(0, perda)) * 100, 2)
    if bom(ping) and ping > 0:
        saida["ping"] = round(ping, 1)
    if 1004 in d and bom(tapado):
        saida["obstrucao"] = round(min(1, max(0, tapado)) * 100, 3)
    if ligada is not None:
        saida["ligado"] = ligada
    return saida


def starlink(s, _):
    return estado_starlink(_grpc(s["endereco"], s.get("porta", 9200), "/SpaceX.API.Device.Device/Handle", b"\xe2\x3e\x00"))       # campo 1004 (get_status), vazio


# ---------------------------------------------------------------- qualquer aparelho que o Home Assistant já lê
def home_assistant(s, segredos):
    saida = {}
    for campo, entidade in s["medidas"].items():
        v = str(_pagina("%s/api/states/%s" % (s["casa"], entidade), Authorization="Bearer " + segredos["TOKEN"]).get("state", "")).strip()
        if campo in C.TEXTOS[s["tipo"]]:
            if v and v not in ("unavailable", "unknown"):
                saida[campo] = v[:40]
        elif re.fullmatch(r"-?\d+(\.\d+)?", v):
            saida[campo] = float(v)
    if not saida:
        raise ErroSinal("o Home Assistant respondeu, mas os sensores estão sem valor")
    return saida
