"""Bot do Telegram: acrescenta e tira destinos do ping e testa um endereço por cada link.

Só responde, em conversa particular, a quem está em TELEGRAM_QUEM_PODE; para os outros fica mudo. Ele não conhece senha nenhuma do Zabbix:
grava o pedido em bot/destinos.json, e quem aplica é o contêiner "aplicador", que não tem internet. O noc.yaml nunca é alterado.
Um destino entra ou sai de todos os links de uma vez.

Uso: python -m noc.bot
"""
import hashlib
import json
import os
import re
import secrets
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import config as C
from .consultas import Cliente, ErroConsulta, alvo

VALE_CONVERSA, VALE_MENSAGEM, POR_PAGINA, MAXIMO = 600, 300, 8, 100
COMANDOS = {"destinos": "ver o que é testado com ping", "acrescentar": "pôr um destino no ping", "tirar": "tirar um destino do ping", "cancelar": "desistir do que está em andamento", "ajuda": "o que eu faço"}
DE_TESTE = {"ping": "ping de um endereço por cada link", "rota": "caminho até um endereço por um link"}
DE_TESTE_UM = {"ping": "ping de um endereço", "rota": "caminho até um endereço"}      # com um link só não há o que escolher


class ErroTelegram(Exception):
    pass


class Telegram:
    def __init__(self, token, base=None):
        self._base = (base or os.environ.get("NOC_TELEGRAM_API") or "https://api.telegram.org") + "/bot%s/" % token

    def chamar(self, metodo, prazo=20, **dados):
        """O endereço leva o token: por isso nenhum erro daqui repete a mensagem original."""
        try:
            with urllib.request.urlopen(urllib.request.Request(self._base + metodo, json.dumps(dados).encode(), {"Content-Type": "application/json"}), timeout=prazo) as r:
                return json.load(r)["result"]
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(5)
            raise ErroTelegram({401: "o Telegram não reconhece o token: confira TELEGRAM_TOKEN no .env", 404: "o Telegram não reconhece o token: confira TELEGRAM_TOKEN no .env",
                                409: "outro programa já está lendo as mensagens deste bot: use um bot só para o NOC"}.get(e.code, "o Telegram respondeu HTTP %d" % e.code)) from None
        except (OSError, ValueError, KeyError) as e:
            raise ErroTelegram("sem resposta do Telegram (%s)" % type(e).__name__) from None


def quem_pode(texto):
    """Números de usuário separados por vírgula ou espaço. Nome de usuário não serve: ele pode mudar de dono."""
    partes = [p for p in re.split(r"[\s,;]+", texto or "") if p]
    if not all(re.fullmatch(r"[1-9]\d{3,15}", p) for p in partes):
        raise C.ErroConfig("TELEGRAM_QUEM_PODE: ponha só os números de usuário, separados por vírgula")
    return {int(p) for p in partes}


# ---------------------------------------------------------------- a lista de destinos
class Lista:
    """O arquivo que só o bot escreve. A mudança só é gravada se o NOC inteiro continuar válido com ela."""

    def __init__(self, arquivo, ler=C.ler):
        self.arquivo, self.ler, self.trava = Path(arquivo), ler, threading.Lock()

    def atuais(self):
        return self.ler()["destinos"]

    def _gravar(self, d):
        texto = json.dumps(d, ensure_ascii=False, indent=1)
        f, novo = tempfile.mkstemp(dir=self.arquivo.parent)
        with os.fdopen(f, "w", encoding="utf-8", newline="\n") as f:
            f.write(texto)
        os.chmod(novo, 0o644)
        os.replace(novo, self.arquivo)
        return hashlib.sha256(texto.encode()).hexdigest()[:12]

    def acrescentar(self, nome, endereco):
        with self.trava:
            tem, d = self.atuais(), C.do_bot()[0]
            if C.chave(nome) in [x["chave"] for x in tem]:
                raise ErroConsulta("já existe um destino com esse nome")
            if len(d["novos"]) >= MAXIMO:
                raise ErroConsulta("já são %d destinos postos por aqui; os próximos vão no noc.yaml" % MAXIMO)
            novo = {"nome": nome, "endereco": endereco}
            try:
                C._destinos([novo])
            except C.ErroConfig as e:
                raise ErroConsulta(str(e).split(": ", 1)[-1]) from None
            original = next((x for x in C._destinos(C.arquivo()["destinos"]) if x["chave"] == C.chave(nome)), None)
            if original and original["endereco"] == endereco:             # tinha saído e volta igual: vale de novo a linha do noc.yaml, com grupo e lugar
                return self._gravar(dict(d, fora=[x for x in d["fora"] if x != original["chave"]]))
            return self._gravar(dict(d, novos=d["novos"] + [novo]))

    def tirar(self, chave):
        with self.trava:
            tem, d = self.atuais(), C.do_bot()[0]
            if chave not in [x["chave"] for x in tem]:
                raise ErroConsulta("esse destino já não está na lista")
            if len(tem) == 1:
                raise ErroConsulta("é o último destino: o NOC precisa de pelo menos um")
            novos = [x for x in d["novos"] if C.chave(x["nome"]) != chave]
            # se veio do noc.yaml, fica anotado que saiu; se veio daqui, basta esquecer
            fora = d["fora"] if len(novos) < len(d["novos"]) else d["fora"] + [chave]
            return self._gravar({"novos": novos, "fora": fora})


def aplicado(arquivo, marca, prazo=240, pausa=2):
    """Espera o aplicador dizer que terminou. None = não disse nada a tempo; senão, o motivo da falha ou ""."""
    fim = time.monotonic() + prazo
    while time.monotonic() < fim:
        try:
            r = json.loads(Path(arquivo).read_text(encoding="utf-8"))
            if r["marca"] == marca:
                return r["erro"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        time.sleep(pausa)
    return None


# ---------------------------------------------------------------- os textos
def _ms(v):
    return ("%.*f" % (0 if v >= 100 else 1, v)).replace(".", ",") + " ms"


def texto_ping(endereco, r, nomes):
    linhas = ["Ping de " + endereco, ""]
    for l in r["links"]:
        if l["estado"] == "erro":
            v = l["erro"]
        elif l["estado"] != "pronto":
            v = "medindo..."
        elif l.get("media") is None:
            v = "sem resposta"
        else:
            v = "%s (de %s a %s)%s" % (_ms(l["media"]), _ms(l["min"]), _ms(l["max"]), ", %d%% de perda" % l["perda"] if l["perda"] else "")
        linhas.append("%s: %s" % (nomes[l["id"]], v))
    return "\n".join(linhas)


def texto_rota(endereco, r, nomes):
    linhas = []
    for l in r["links"]:
        linhas += ["Rota até %s pelo link %s" % (endereco, nomes[l["id"]]), ""]
        if l["estado"] == "erro":
            linhas.append(l["erro"])
        elif l["estado"] != "pronto":
            linhas.append("medindo...")
        else:
            for s in l["saltos"]:
                quem = {"mudo": "não respondeu", "interno": "rede interna"}.get(s.get("situacao")) or s.get("nome") or s.get("ip")
                linhas.append("%d. %s%s%s" % (s["n"], quem, ", " + s["cidade"] if s.get("cidade") else "", " - " + _ms(s["ms"]) if s.get("ms") is not None else ""))
            linhas += ["", "Chegou em " + _ms(l["media"]) if l["chegou"] else "O destino não respondeu; o caminho acima é até onde deu para ver."]
    return "\n".join(linhas)


# ---------------------------------------------------------------- a conversa
class Bot:
    def __init__(self, cfg, tg, pode, lista, fila=None, estado=None, relogio=time.time):
        self.links = [(l["id"], l["nome"]) for l in cfg["links"]]
        self.tg, self.pode, self.lista, self.fila, self.estado, self.agora = tg, pode, lista, fila, estado, relogio
        self.conversas, self.avisados = {}, set()
        self.comandos = dict((DE_TESTE if len(self.links) > 1 else DE_TESTE_UM) if fila else {}, **COMANDOS)
        self.em_fio = lambda f, *a: threading.Thread(target=self._sem_cair, args=(f, *a), daemon=True).start()

    def _sem_cair(self, f, *a):
        try:
            f(*a)
        except (ErroTelegram, ErroConsulta, C.ErroConfig) as e:
            print("bot: %s" % e, flush=True)
        except Exception as e:  # noqa: BLE001  uma mensagem estranha não derruba o bot
            print("bot: falhou ao atender (%s)" % type(e).__name__, flush=True)

    def dizer(self, chat, texto, botoes=None, em=None):
        """Texto puro, sem formatação: o que a pessoa escreveu não vira marcação. em = mensagem a trocar, em vez de mandar outra."""
        d = {"chat_id": chat, "text": texto if len(texto) <= 4000 else texto[:3990] + "\n(...)", "link_preview_options": {"is_disabled": True}}
        if botoes:
            d["reply_markup"] = {"inline_keyboard": [[{"text": t, "callback_data": c} for t, c in linha] for linha in botoes]}
        if em:
            return self.tg.chamar("editMessageText", message_id=em, **d)
        return self.tg.chamar("sendMessage", **d)

    def insistir(self, chat, texto, em, vezes=12, pausa=10):
        """Para o resultado do que já foi feito: se o Telegram estiver fora do ar naquela hora, tenta por uns minutos."""
        for n in range(vezes):
            try:
                return self.dizer(chat, texto, em=em)
            except ErroTelegram:
                if n == vezes - 1:
                    raise
                time.sleep(pausa)

    def conversa(self, chat, etapa, **dados):
        c = self.conversas[chat] = dict(dados, etapa=etapa, id=secrets.token_hex(4), hora=self.agora())
        return c["id"]

    # ---------------------------------------------------------------- entrada
    def atender(self, u):
        botao = u.get("callback_query")
        m = (botao or {}).get("message") if botao else u.get("message")
        if not m:
            return
        quem, chat = (botao or m).get("from") or {}, m.get("chat") or {}
        if quem.get("id") not in self.pode or quem.get("is_bot") or chat.get("type") != "private":
            # o número aparece só no registro deste computador: é como quem instala descobre o próprio
            if quem.get("id") not in self.avisados and len(self.avisados) < 50:
                self.avisados.add(quem.get("id"))
                print("bot: não atendi o usuário %s%s" % (quem.get("id"), " (fora de conversa particular)" if quem.get("id") in self.pode else ", que não está em TELEGRAM_QUEM_PODE"), flush=True)
            return
        try:
            if botao:
                self.tg.chamar("answerCallbackQuery", callback_query_id=botao["id"])
                self.botao(chat["id"], m["message_id"], str(botao.get("data") or ""), quem["id"])
            elif self.agora() - m.get("date", 0) <= VALE_MENSAGEM and m.get("text"):       # pedido feito enquanto o bot estava desligado já não vale
                self.mensagem(chat["id"], m["text"].strip())
        except ErroConsulta as e:
            self.dizer(chat["id"], str(e)[:1].upper() + str(e)[1:] + ".")

    def mensagem(self, chat, texto):
        if texto.startswith("/"):
            comando, _, resto = texto[1:].partition(" ")
            comando, resto = comando.split("@")[0].lower(), resto.strip()
            self.conversas.pop(chat, None)
            if comando not in self.comandos:
                comando = "ajuda"
            return getattr(self, "c_" + comando)(chat, resto)
        c = self.conversas.get(chat)
        if not c or self.agora() - c["hora"] > VALE_CONVERSA:
            return self.c_ajuda(chat, "")
        c["hora"] = self.agora()
        if c["etapa"] == "endereco":
            endereco = alvo(texto)
            self.conversa(chat, "nome", endereco=endereco)
            return self.dizer(chat, "Que nome ele vai ter no painel?\nSe o nome tiver uma cidade, como \"Provedor Curitiba\", ele já aparece no mapa.")
        if c["etapa"] == "nome":
            return self.confirmar_novo(chat, " ".join(texto.split()), c["endereco"])
        if c["etapa"] in ("ping", "rota"):
            return self.testar(chat, c["etapa"], texto)
        return self.dizer(chat, "Use os botões da mensagem acima, ou /cancelar.")

    def botao(self, chat, msg, dado, quem):
        acao, _, resto = dado.partition(":")
        idc, _, arg = resto.partition(":")
        c = self.conversas.get(chat)
        if not c or c["id"] != idc or self.agora() - c["hora"] > VALE_CONVERSA:
            return self.dizer(chat, "Esse pedido já não vale. Comece de novo.", em=msg)
        if acao == "nao":
            self.conversas.pop(chat)
            return self.dizer(chat, "Nada mudou.", em=msg)
        if acao == "pag" and c["etapa"] == "tirar":
            return self.escolher(chat, int(arg) if arg.isdigit() else 0, msg)
        if acao == "esc" and c["etapa"] == "tirar":
            d = next((x for x in self.lista.atuais() if self._curta(x["chave"]) == arg), None)
            if not d:
                raise ErroConsulta("esse destino já não está na lista")
            i = self.conversa(chat, "tirar_ok", chave=d["chave"], nome=d["nome"])
            return self.dizer(chat, "Tirar %s (%s) do ping?\nEle sai %s. O histórico fica guardado e volta se você puser de novo com o mesmo nome." % (d["nome"], d["endereco"], self._todos("dos", "do link")),
                              [[("Tirar", "sim:" + i), ("Cancelar", "nao:" + i)]], msg)
        if acao == "sim" and c["etapa"] in ("novo_ok", "tirar_ok"):
            self.conversas.pop(chat)             # um segundo toque no botão não repete o pedido
            novo = c["etapa"] == "novo_ok"
            marca = self.lista.acrescentar(c["nome"], c["endereco"]) if novo else self.lista.tirar(c["chave"])
            print("bot: o usuário %d %s o destino %s" % (quem, "acrescentou" if novo else "tirou", c["nome"]), flush=True)
            self.dizer(chat, "%s: aplicando..." % c["nome"], em=msg)
            return self.em_fio(self.acompanhar, chat, msg, marca, c["nome"], novo)
        if acao == "por" and c["etapa"] == "link" and arg in dict(self.links):
            self.conversas.pop(chat)
            return self.pedir(chat, "rota", c["endereco"], [arg], msg)

    # ---------------------------------------------------------------- comandos
    def c_ajuda(self, chat, _):
        self.dizer(chat, "\n".join(["O que eu faço:", ""] + ["/%s - %s" % x for x in self.comandos.items()]))

    c_start = c_ajuda

    def c_cancelar(self, chat, _):
        self.dizer(chat, "Pronto, nada em andamento.")

    def c_destinos(self, chat, _):
        d = self.lista.atuais()
        self.dizer(chat, "%d destino(s), testados %s:\n\n%s" % (len(d), self._todos("pelos", "pelo link"), "\n".join("%s (%s)" % (x["nome"], x["endereco"]) for x in d)))

    def c_acrescentar(self, chat, resto):
        if resto:
            endereco = alvo(resto)
            self.conversa(chat, "nome", endereco=endereco)
            return self.dizer(chat, "Que nome %s vai ter no painel?" % endereco)
        self.conversa(chat, "endereco")
        self.dizer(chat, "Qual o endereço? Pode ser um IP (1.1.1.1) ou um nome (www.example.com).")

    def c_tirar(self, chat, _):
        self.conversa(chat, "tirar")
        self.escolher(chat, 0)

    def c_ping(self, chat, resto):
        self.c_teste(chat, "ping", resto)

    def c_rota(self, chat, resto):
        self.c_teste(chat, "rota", resto)

    # ---------------------------------------------------------------- partes
    def _todos(self, varios, um):
        return "%s %d links" % (varios, len(self.links)) if len(self.links) > 1 else "%s %s" % (um, self.links[0][1])

    @staticmethod
    def _curta(chave):
        return hashlib.sha256(chave.encode()).hexdigest()[:16]        # o Telegram só aceita 64 bytes por botão

    def escolher(self, chat, pagina, msg=None):
        d, i = self.lista.atuais(), self.conversas[chat]["id"]
        ultima = (len(d) - 1) // POR_PAGINA
        pagina = max(0, min(pagina, ultima))
        botoes = [[(x["nome"], "esc:%s:%s" % (i, self._curta(x["chave"])))] for x in d[pagina * POR_PAGINA:(pagina + 1) * POR_PAGINA]]
        andar = ([("Anteriores", "pag:%s:%d" % (i, pagina - 1))] if pagina else []) + ([("Próximos", "pag:%s:%d" % (i, pagina + 1))] if pagina < ultima else [])
        self.dizer(chat, "Qual destino sai do ping?" + (" (%d de %d)" % (pagina + 1, ultima + 1) if ultima else ""), botoes + ([andar] if andar else []) + [[("Cancelar", "nao:" + i)]], msg)

    def confirmar_novo(self, chat, nome, endereco):
        try:
            d = C._destinos([{"nome": nome, "endereco": endereco}])[0]
        except C.ErroConfig as e:
            raise ErroConsulta(str(e).split(": ", 1)[-1]) from None
        if d["chave"] in [x["chave"] for x in self.lista.atuais()]:
            raise ErroConsulta("já existe um destino com esse nome; mande outro nome")
        i = self.conversa(chat, "novo_ok", nome=nome, endereco=endereco)
        self.dizer(chat, "Pôr no ping?\n\nNome: %s\nEndereço: %s\nNo mapa: %s\n\nEle entra %s." % (nome, endereco, C.LUGARES[d["lugar"]]["nome"] if d["lugar"] else "não aparece", self._todos("nos", "no link")),
                   [[("Pôr", "sim:" + i), ("Cancelar", "nao:" + i)]])

    def acompanhar(self, chat, msg, marca, nome, novo):
        erro = aplicado(self.estado, marca)
        if erro is None or erro:
            return self.insistir(chat, "%s: o pedido ficou gravado, mas ainda não foi aplicado%s. Veja, no computador do NOC: docker compose logs aplicador" % (nome, " (%s)" % erro if erro else ""), msg)
        self.insistir(chat, "%s entrou no ping %s. As primeiras medidas aparecem em uns 2 minutos." % (nome, self._todos("dos", "do link")) if novo else "%s saiu do ping %s." % (nome, self._todos("dos", "do link")), msg)

    def c_teste(self, chat, tipo, resto):
        if resto:
            return self.testar(chat, tipo, resto)
        self.conversa(chat, tipo)
        self.dizer(chat, "Qual o endereço? Pode ser um IP (1.1.1.1) ou um nome (www.example.com).")

    def testar(self, chat, tipo, texto):
        endereco = alvo(texto)
        self.conversas.pop(chat, None)
        if tipo == "rota" and len(self.links) > 1:
            i = self.conversa(chat, "link", endereco=endereco)
            return self.dizer(chat, "Rota até %s por qual link?" % endereco, [[(n, "por:%s:%s" % (i, l))] for l, n in self.links] + [[("Cancelar", "nao:" + i)]])
        self.pedir(chat, tipo, endereco, None)

    def pedir(self, chat, tipo, endereco, links, msg=None):
        i = self.fila.pedir(tipo, endereco, links)
        msg = msg or self.dizer(chat, "%s: medindo..." % endereco)["message_id"]
        self.em_fio(self.esperar_teste, chat, msg, tipo, endereco, i)

    def esperar_teste(self, chat, msg, tipo, endereco, i, prazo=110, pausa=2):
        escreve, fim = texto_ping if tipo == "ping" else texto_rota, time.monotonic() + prazo
        while True:
            time.sleep(pausa)
            try:
                r = self.fila.resultado(i)
            except ErroConsulta as e:
                return self.insistir(chat, "%s: %s." % (endereco, e), msg)
            if r["pronto"] or time.monotonic() > fim:
                return self.insistir(chat, escreve(endereco, r, dict(self.links)), msg)

    def rodar(self):
        self._sem_cair(lambda: self.tg.chamar("setMyCommands", commands=[{"command": c, "description": d} for c, d in self.comandos.items()]))
        proximo, dito = 0, None
        while True:
            try:
                novas = self.tg.chamar("getUpdates", prazo=65, offset=proximo, timeout=50, allowed_updates=["message", "callback_query"])
                dito = None
            except ErroTelegram as e:
                if str(e) != dito:
                    dito = str(e)
                    print("bot: %s" % dito, flush=True)
                time.sleep(10)
                continue
            for u in novas:
                proximo = u["update_id"] + 1
                self._sem_cair(self.atender, u)


def main():
    try:
        cfg, pode = C.ler(), quem_pode(os.environ.get("TELEGRAM_QUEM_PODE", ""))
    except C.ErroConfig as e:
        sys.exit("Configuração: %s" % e)
    token = os.environ.get("TELEGRAM_TOKEN", "")
    if not token:
        sys.exit("falta TELEGRAM_TOKEN no .env")
    arquivo = Path(os.environ["NOC_DESTINOS"])
    if not pode:
        print("bot: TELEGRAM_QUEM_PODE está vazio no .env, então não atendo ninguém. Mande uma mensagem ao bot e veja aqui o seu número.", flush=True)
    b = Bot(cfg, Telegram(token), pode, Lista(arquivo), Cliente("bot") if cfg["looking_glass"]["ligado"] else None, arquivo.with_name("aplicado.json"))
    print("bot no ar: %d pessoa(s) na lista" % len(pode), flush=True)
    b.rodar()


if __name__ == "__main__":
    main()
