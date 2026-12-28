"""Cliente mínimo da API do Zabbix (7.0) e do protocolo de envio de valores. Só biblioteca padrão."""
import json
import socket
import struct
import threading
import urllib.error
import urllib.request


class ErroZabbix(Exception):
    pass


class Zabbix:
    def __init__(self, url, token=None, prazo=30):
        self.url, self.token, self.prazo = url, token, prazo
        self._n, self._trava = 0, threading.Lock()

    def chamar(self, metodo, params=None):
        with self._trava:
            self._n += 1
            n = self._n
        corpo = json.dumps({"jsonrpc": "2.0", "method": metodo, "params": params if params is not None else {}, "id": n}).encode()
        cabecalhos = {"Content-Type": "application/json-rpc"}
        if self.token and metodo not in ("apiinfo.version", "user.login"):
            cabecalhos["Authorization"] = "Bearer " + self.token
        try:
            with urllib.request.urlopen(urllib.request.Request(self.url, corpo, cabecalhos), timeout=self.prazo) as r:
                d = json.load(r)
        except (OSError, ValueError) as e:
            raise ErroZabbix("sem resposta do Zabbix (%s)" % type(e).__name__) from e
        if "error" in d:
            raise ErroZabbix("%s: %s" % (metodo, d["error"].get("data") or d["error"].get("message")))
        return d["result"]


def enviar(host, valores, servidor="127.0.0.1", porta=10051, prazo=15):
    """Entrega {chave: valor} ao proxy, como faz o zabbix_sender. Devolve quantos foram aceitos."""
    dados = [{"host": host, "key": k, "value": str(v)} for k, v in valores.items() if v is not None]
    if not dados:
        return 0
    corpo = json.dumps({"request": "sender data", "data": dados}, ensure_ascii=False).encode()
    with socket.create_connection((servidor, porta), timeout=prazo) as s:
        s.sendall(b"ZBXD\x01" + struct.pack("<II", len(corpo), 0) + corpo)
        resposta = b""
        while True:
            parte = s.recv(4096)
            if not parte:
                break
            resposta += parte
    if resposta[:4] != b"ZBXD":
        raise ErroZabbix("o proxy respondeu algo que não é do Zabbix")
    info = json.loads(resposta[13:]).get("info", "")
    aceitos = [p for p in info.split(";") if p.strip().startswith("processed")]
    return int(aceitos[0].split(":")[1]) if aceitos else 0
