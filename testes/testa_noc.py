"""Testes do programa, sem Docker e sem rede: python -m unittest discover -s testes -p "testa_*.py" """
import json
import os
import re
import socket
import struct
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import yaml

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from noc import auditoria, bot, coletor, config as C, consultas, contas, copia, leitores, leitura, medir, modulos, nobreak, nx620v, preparar, provisionar, rede, resumo, rotas, servidor as srv, sinais  # noqa: E402
from noc.demo import ConsultasDemo, ZabbixDemo  # noqa: E402
from noc.leitura import Leitor  # noqa: E402


def exemplo(**troca):
    d = yaml.safe_load((RAIZ / "noc.exemplo.yaml").read_text(encoding="utf-8"))
    d.update(troca)
    return d


REDE = {"placa": "eth0", "faixa": "192.0.2.0/24", "roteador": "192.0.2.1"}


class Configuracao(unittest.TestCase):
    def test_arquivos_do_projeto(self):
        for nome, n in (("noc.exemplo.yaml", 2), ("demo/noc.yaml", 4), ("testes/dois-links.yaml", 2), ("testes/sete-links.yaml", 7)):
            self.assertEqual(n, len(C.ler(RAIZ / nome)["links"]), nome)

    def test_recusa(self):
        rede = lambda ip: [{"id": "a", "nome": "A", "saida": {"tipo": "rede", "ip": ip}}]  # noqa: E731
        casos = [
            {"links": []}, {"links": [{"id": "a", "nome": "A"}, {"id": "a", "nome": "B"}]}, {"links": [{"id": "a", "nome": "A"}, {"id": "b", "nome": "Link A"}]},
            {"links": [{"id": "../x", "nome": "A"}]}, {"links": rede("192.0.2.11")}, {"links": rede("192.0.2.1"), "rede": REDE}, {"links": rede("198.51.100.1"), "rede": REDE},
            {"medicao": {"velocidade_a_cada": 5}}, {"medicao": {"programa_velocidade": "outro"}}, {"medicao": {"aceito_os_termos_da_ookla": "sim"}}, {"medicao": {"servidor_velocidade": "ftp://x"}}, {"palavra_errada": 1}, {"copia": {"as": "25:00"}}, {"copia": {"guardar": 0}}, {"telegram": {"resumo_velocidade": "20:00"}}, {"links": [{"id": "a", "nome": "A", "tecnologia": "adsl"}]},
            {"destinos": [{"nome": "x", "endereco": "a b; rm"}]}]
        for c in casos:
            with self.subTest(caso=c), self.assertRaises(C.ErroConfig):
                C.validar(exemplo(**c))

    def test_ookla_so_com_aceite(self):
        imagem = lambda cfg: yaml.safe_load(preparar.compose(cfg))["services"]["coletor-" + cfg["links"][0]["id"]]  # noqa: E731
        sem, com, livre = (C.validar(exemplo(medicao=m)) for m in ({}, {"aceito_os_termos_da_ookla": True}, {"programa_velocidade": "librespeed"}))
        self.assertEqual((0, True, "nenhum"), (sem["medicao"]["velocidade_a_cada"], sem["medicao"]["falta_aceite"], imagem(sem)["build"]["args"]["PROGRAMA"]))
        self.assertEqual((60, False, "ookla"), (com["medicao"]["velocidade_a_cada"], com["medicao"]["falta_aceite"], imagem(com)["build"]["args"]["PROGRAMA"]))
        self.assertEqual((60, False, "librespeed"), (livre["medicao"]["velocidade_a_cada"], livre["medicao"]["falta_aceite"], imagem(livre)["build"]["args"]["PROGRAMA"]))
        self.assertTrue(C.validar(yaml.safe_load((RAIZ / "noc.exemplo.yaml").read_text(encoding="utf-8")))["medicao"]["falta_aceite"])   # o exemplo não aceita por ninguém


    def test_lugar_pelo_nome(self):
        for nome, lugar in (("Servidor São Paulo 2", "sao-paulo"), ("IX Foz do Iguaçu", "foz-do-iguacu"), ("Miami", "miami"), ("Santos - servidor 1", "santos"),
                            ("Santos Telecom", None), ("Banco do Brasil", None), ("Google", None)):
            self.assertEqual(lugar, C.lugar_pelo_nome(nome), nome)
        d = C.validar(exemplo(destinos=[{"nome": "Servidor Recife", "endereco": "a.example.com", "lugar": "nenhum"}, {"nome": "Outro Recife", "endereco": "b.example.com"}]))["destinos"]
        self.assertEqual([None, "recife"], [x["lugar"] for x in d])

    def test_hora_sem_aspas(self):          # o YAML lê 20:00 como 1200
        cfg = C.validar(yaml.safe_load("links: [{id: a, nome: A}]\ndestinos: [{nome: x, endereco: x.example.com}]\ncopia: {as: 20:00}\ntelegram: {resumo_velocidade: [20:00, '08:00']}\n"))
        self.assertEqual(("20:00", ["08:00", "20:00"]), (cfg["copia"]["as"], cfg["telegram"]["resumo_velocidade"]))


class Preparar(unittest.TestCase):
    def test_copia_e_resumo_so_quando_pedidos(self):
        livre = {"programa_velocidade": "librespeed"}
        servicos = lambda **t: set(yaml.safe_load(preparar.compose(C.validar(exemplo(**t))))["services"])  # noqa: E731
        self.assertNotIn("copia", servicos(copia={"ligada": False}))
        ligado = {"ligado": True, "resumo_velocidade": "sempre"}
        self.assertIn("resumo", servicos(telegram=ligado, medicao=livre))
        self.assertNotIn("resumo", servicos(telegram=dict(ligado, ligado=False), medicao=livre))
        self.assertNotIn("resumo", servicos(telegram=ligado, medicao={"velocidade_a_cada": 0}))
        d = yaml.safe_load(preparar.compose(C.validar(exemplo(telegram=ligado, medicao=livre))))["services"]
        self.assertEqual({"interna"}, set(d["copia"]["networks"]))                   # quem tem a senha do banco não tem internet
        self.assertNotIn("PGPASSWORD", d["resumo"]["environment"])

    def test_um_proxy_e_um_coletor_por_link(self):
        for n in (1, 7, 20):
            cfg = C.validar(exemplo(links=[{"id": "l%d" % i, "nome": "L%d" % i, "saida": {"tipo": "rede", "ip": "192.0.2.%d" % (10 + i)}} for i in range(n)], rede=REDE))
            d = yaml.safe_load(preparar.compose(cfg))
            self.assertEqual(2 * n + 1, len(d["services"]))          # mais a cópia do banco
            for i in range(n):
                self.assertEqual("service:proxy-l%d" % i, d["services"]["coletor-l%d" % i]["network_mode"])
                # nenhuma outra saída: só a rede interna, que não tem internet, e a do link
                self.assertEqual({"interna": {}, "links": {"ipv4_address": "192.0.2.%d" % (10 + i)}}, d["services"]["proxy-l%d" % i]["networks"])

    def test_destino_que_some_do_dns_tem_alerta(self):
        destino = provisionar.modelos(C.validar(exemplo()))["zabbix_export"]["templates"][1]
        nomes = {g["name"] for i in destino["items"] for g in i.get("triggers", [])}
        self.assertEqual({C.SEM_PING, C.SEM_LEITURA, C.COM_PERDA, C.PING_ALTO}, nomes)

    def test_senha_nao_muda_e_linha_da_pessoa_fica(self):
        cfg = C.validar(exemplo())
        um = preparar.env(cfg, "MINHA=1\n", "a")[0]
        dois = preparar.env(cfg, um, "b")[0]
        a, b = preparar.ler_env(um), preparar.ler_env(dois)
        self.assertEqual({k: v for k, v in a.items() if k != "NOC_VERSAO"}, {k: v for k, v in b.items() if k != "NOC_VERSAO"})
        self.assertEqual("1", b["MINHA"])
        self.assertGreaterEqual(len(a["ZABBIX_ADMIN_SENHA"]), 20)
        self.assertNotEqual(a["POSTGRES_PASSWORD"], preparar.ler_env(preparar.env(cfg, "", "a")[0])["POSTGRES_PASSWORD"])


class Provisionar(unittest.TestCase):
    def test_modelos_iguais_a_cada_vez(self):
        cfg = C.validar(exemplo())
        a, b = json.dumps(provisionar.modelos(cfg)), json.dumps(provisionar.modelos(cfg))
        self.assertEqual(a, b)
        ids = re.findall(r'"uuid": "(\w+)"', a)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}", i) for i in ids))

    def test_so_conta_mudanca_de_verdade(self):
        igual = {"templates": {"updated": [{"before": {"a": 1}, "after": {"a": 1}, "items": {"updated": [{"before": {"k": 1}, "after": {"k": 1}}]}}]}}
        self.assertFalse(provisionar.mudou(igual))
        self.assertFalse(provisionar.mudou([]))
        igual["templates"]["updated"][0]["items"]["updated"][0]["after"] = {"k": 2}
        self.assertTrue(provisionar.mudou(igual))
        self.assertTrue(provisionar.mudou({"items": {"added": [{"k": 1}]}}))

    def test_a_chave_do_painel_so_le(self):
        self.assertTrue(all(m.endswith(".get") for m in provisionar.LEITURA))


class Rotas(unittest.TestCase):
    NOMES = {"r1": "ae1.gru01.rede.example", "r2": "be2.mia03.rede.example", "r3": "ae5.nyk02.rede.example", "r4": "ae5.lon01.rede.example", "mente": "x.fra01.rede.example"}

    def anda(self, lugar, saltos):
        return rotas.caminho(lugar, [[n, h, 0, t] for n, (h, t) in enumerate(saltos, 1)], self.NOMES, "sao-paulo")

    def test_le_as_cidades(self):
        p, ms = self.anda("londres", [("r1", 2), ("r2", 108), ("r3", 135), ("r4", 185), ("fim", 186)])
        self.assertEqual(["sao-paulo", "miami", "nova-york", "londres"], [c for c, _ in p])
        self.assertEqual(186, ms)

    def test_nome_que_o_tempo_desmente(self):
        # Frankfurt a 5 ms de São Paulo é impossível: o nome é ignorado
        p, _ = self.anda("miami", [("mente", 5), ("fim", 110)])
        self.assertEqual(["sao-paulo", "miami"], [c for c, _ in p])

    def test_destino_rapido_demais_ou_mudo(self):
        self.assertIsNone(self.anda("londres", [("r1", 2), ("fim", 12)]))
        self.assertIsNone(self.anda("londres", [("r1", 2), ("???", 0)]))

    def medir(self, saltos):
        with mock.patch.object(rotas, "_traca", lambda a: [a[0], a[1], saltos]), mock.patch.object(rotas, "_nome", lambda ip: ""), mock.patch("builtins.print"):
            return rotas.medir(C.validar(exemplo()))

    def test_docker_desktop_esconde_o_caminho(self):
        self.assertIsNone(self.medir([[1, "192.0.2.1", 0, 0.1], [2, "192.0.2.9", 0, 340]]))
        self.assertIsNotNone(self.medir([[1, "192.0.2.1", 0, 0.1], [2, "192.0.2.5", 0, 9], [3, "192.0.2.9", 0, 340]]))

    def test_endereco_nao_sai(self):
        self.assertNotRegex(self.medir([[1, "192.0.2.1", 0, 0.1], [2, "192.0.2.5", 0, 9], [3, "192.0.2.9", 0, 340]]), rotas.IPV4)

    def test_endereco_sem_nome_nao_conta_como_nome(self):
        for volta, nome in (("192.0.2.9", ""), ("ae1.edge.lon1.example.net.", "ae1.edge.lon1.example.net")):
            with mock.patch("socket.gethostbyaddr", return_value=(volta, [], [])):
                self.assertEqual(nome, rotas._nome("192.0.2.9"))

    def test_quase_nada_respondeu(self):
        self.assertIsNone(self.medir([]))


class Coletor(unittest.TestCase):
    def test_le_os_dois_programas(self):
        v = coletor.ler_librespeed([{"download": 300.5, "upload": 40, "ping": 12, "jitter": 1, "server": {"name": "Cidade"}}])
        self.assertEqual((300.5, "Cidade"), (v["download_mbps"], v["server_name"]))
        v = coletor.ler_ookla({"download": {"bandwidth": 12500000}, "upload": {"bandwidth": 1250000}, "ping": {"latency": 3, "jitter": .2}, "server": {"name": "X", "location": "Y"}})
        self.assertEqual((100, 10, "X, Y"), (v["download_mbps"], v["upload_mbps"], v["server_name"]))

    def test_links_nao_testam_juntos(self):
        cfg = C.ler(RAIZ / "testes/sete-links.yaml")
        cada = 3600
        horas = {coletor.Coletor(cfg, l).proxima_velocidade(1_800_000_123, cada, cada * i // 7) % cada for i, l in enumerate(cfg["links"])}
        self.assertEqual(7, len(horas))
        self.assertGreater(min(abs(a - b) for a in horas for b in horas if a != b), 400)


class Painel(unittest.TestCase):
    def test_nota(self):
        self.assertIsNone(contas.saude(None, None, None, None)["score"])
        self.assertEqual(0, contas.saude(False, None, 100, 5)["score"])
        self.assertEqual(100, contas.saude(True, 5, 0, 5)["score"])
        self.assertEqual(100, contas.saude(True, 600, 0, 600)["score"])
        self.assertEqual(70, contas.saude(True, 5, 0, 5, {"download_mbps": 10, "upload_mbps": 99}, {"download": 100, "upload": 100})["score"])
        self.assertTrue(contas.servidor_longe({"ping_ms": 110}))
        self.assertFalse(contas.servidor_longe({"ping_ms": None}))

    def test_guardado_nao_serve_coisa_velha(self):
        hora, n = [1000.0], [0]

        def montar():
            n[0] += 1
            if n[0] == 4:
                raise OSError("Zabbix fora")
            return n[0]
        with mock.patch.object(leitura.time, "monotonic", lambda: hora[0]):
            g = leitura.Guardado(montar, 15, 300, por_tras=False)
            self.assertEqual(1, g.pegar()[0])
            hora[0] += 10
            self.assertEqual(1, g.pegar()[0])          # dentro da validade
            hora[0] += 10
            self.assertEqual(2, g.pegar()[0])          # venceu: busca na hora
            g.folga = 45
            hora[0] += 60
            self.assertEqual(3, g.pegar()[0])          # velha demais para servir por trás
            hora[0] += 60
            self.assertEqual(3, g.pegar()[0])          # o Zabbix falhou: vale a antiga
            n[0] = 3
            hora[0] += 300
            with self.assertRaises(OSError):
                g.pegar()                              # falhou e já passou da tolerância

    def test_api_sem_endereco(self):
        for n in ("dois", "sete"):
            cfg = C.ler(RAIZ / ("testes/%s-links.yaml" % n))
            L = Leitor(cfg, ZabbixDemo(cfg))
            for f in (L.visao, L.links, L.velocidade, L.navegacao, L.ping, L.rotas, L.saude, L.auditoria):
                self.assertNotRegex(json.dumps(f(), ensure_ascii=False), rotas.IPV4, f.__name__)
            self.assertEqual(len(cfg["links"]), len(L.links()["links"]))


class Auditoria(unittest.TestCase):
    def test_contas(self):
        v = auditoria.velocidade([39.0] + [100.0] * 9, 100)
        self.assertEqual((90.0, "nao_cumpre", 93.9, "cumpre"), (v["instantanea_pct"], v["instantanea"], v["media_pct"], v["media"]))
        self.assertEqual(("sem_meta", "sem_dados"), (auditoria.velocidade([5.0], None)["media"], auditoria.velocidade([], 100)["media"]))
        self.assertEqual("cumpre", auditoria.limite([80.0] * 95 + [81.0] * 5, 80)["situacao"])
        self.assertEqual("nao_cumpre", auditoria.limite([80.0] * 94 + [81.0] * 6, 80)["situacao"])
        a = auditoria.no_ar([0, 1, 1, 0, 0, 1])
        self.assertEqual((3, 2, 50.0), (a["fora"], a["quedas"], a["pct"]))
        self.assertEqual("sem_dados", auditoria.no_ar([])["situacao"])

    def test_horario_e_manutencao(self):
        base = int(datetime(2026, 1, 15, 0, 30, tzinfo=timezone.utc).timestamp())
        pontos = [(base + h * 3600, h) for h in range(24)]
        self.assertEqual(list(range(10, 22)), auditoria.recortar(pontos, 0, timezone.utc))
        self.assertEqual([h for h in range(24) if h not in (5, 6)], [v for _, v in auditoria.descontar(pontos, [(base + 5 * 3600, base + 7 * 3600)])])

    def test_quando_nao_julga(self):
        def nota(ping_teste=5.0, **t):
            l = C.validar(exemplo(links=[dict({"id": "a", "nome": "A", "contratado": {"download": 100, "upload": 50}}, **t)]))["links"][0]
            s = {k: [(1000, v)] for k, v in (("download", 90.0), ("upload", 45.0), ("jitter", 1.0), ("ping", 100.0), ("perda", 0.0), ("no_ar", 1), ("ping_teste", ping_teste))}
            r = auditoria.link(l, s, [], timezone.utc, 1060, 60)
            return r["sem_nota"], r["janelas"]["12h"]["dia"]["download"]["media"], r["janelas"]["12h"]["dia"]["latencia"]["situacao"]
        self.assertEqual(("", "cumpre", "nao_cumpre"), nota())
        self.assertEqual(("", "cumpre", "cumpre"), nota(600.0, tecnologia="satelite"))
        self.assertEqual("longe", nota(60.0)[0])
        self.assertEqual(("desligada", "sem_meta"), nota(avaliar_velocidade=False)[:2])
        self.assertEqual(("sem_plano", "sem_meta"), nota(contratado=None)[:2])


class Copia(unittest.TestCase):
    def test_guarda_so_as_ultimas_e_nunca_uma_ruim(self):
        cfg = C.validar(exemplo(copia={"guardar": 2}))
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)

            def rodar(cmd):
                if cmd[0] == "pg_dump":
                    Path(cmd[cmd.index("-f") + 1]).write_bytes(b"banco")
            for dia in (1, 2, 3):
                self.assertEqual(5, copia.copiar(cfg, p, datetime(2026, 1, dia, 3, 30), rodar))
            boas = ["noc-2026-01-02-0330.copia", "noc-2026-01-03-0330.copia"]
            self.assertEqual(boas, sorted(x.name for x in p.iterdir()))

            def estragada(cmd):
                rodar(cmd)
                if cmd[0] == "pg_restore":
                    raise copia.ErroCopia("arquivo cortado")
            with self.assertRaises(copia.ErroCopia):
                copia.copiar(cfg, p, datetime(2026, 1, 4, 3, 30), estragada)
            self.assertEqual(boas, sorted(x.name for x in p.iterdir()))          # nem apaga as boas, nem deixa resto

    def test_sem_espaco(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(copia.shutil, "disk_usage", return_value=mock.Mock(free=10 << 20)), self.assertRaises(copia.ErroCopia):
            copia.espaco(Path(t))


class UmLink(unittest.TestCase):
    """Uma configuração com um link só, tirada da demonstração."""
    def cfg(self):
        c = yaml.safe_load((RAIZ / "demo/noc.yaml").read_text(encoding="utf-8"))
        um = c["links"][0]["id"]
        c["links"] = c["links"][:1]
        for m in ("sinais", *C.DA_REDE):
            c.pop(m, None)
        return um, C.validar(c)

    def test_leitura_e_textos(self):
        um, cfg = self.cfg()
        L = Leitor(cfg, ZabbixDemo(cfg))
        self.assertEqual([um], [l["id"] for l in L.links()["links"]])
        t = resumo.texto(cfg, L.links(), L.velocidade(), datetime(2026, 1, 15, 20, 0))
        self.assertIn(" - velocidade do link\n", t)
        b = bot.Bot(cfg, None, None, None, fila=object())
        self.assertEqual("ping de um endereço", b.comandos["ping"])
        self.assertNotIn("link", b.comandos["rota"])

    def test_atencao_nao_culpa_o_destino(self):
        """Sem outro link para comparar, o painel não pode afirmar de quem é o problema."""
        t = (RAIZ / "painel/index.html").read_text(encoding="utf-8")
        self.assertGreater(len(re.findall(r'data-um="[^"]+"', t)), 12)
        for frase in re.findall(r'data-um="([^"]+)"', t):
            self.assertNotRegex(frase, r"cada link|os links|outro link", frase)


    def test_ping_que_nao_voltou_nao_baixa_a_media(self):
        pontos = [(i * 60, 0.0 if i % 10 < 4 else 0.010) for i in range(2000)]
        r = [v for _, v in contas.reduzir(pontos, 100, contas.media_das_respostas)]
        self.assertEqual([0.010], sorted({round(v, 6) for v in r}))
        self.assertEqual(0, contas.media_das_respostas([0.0, 0.0]))


class FaltaAplicar(unittest.TestCase):
    """Mudou o noc.yaml e só reiniciou: o painel tem de avisar. Foi o que deixou um usuário sem teste de velocidade."""
    def setUp(self):
        self.antes = {k: os.environ.get(k) for k in ("NOC_VERSAO", "NOC_CONFIG")}
        self.pasta = tempfile.TemporaryDirectory()
        self.arq = Path(self.pasta.name, "noc.yaml")
        self.arq.write_bytes((RAIZ / "testes/dois-links.yaml").read_bytes())
        os.environ.update(NOC_CONFIG=str(self.arq), NOC_VERSAO=C.resumo_do_arquivo(self.arq))

    def tearDown(self):
        for k, v in self.antes.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        self.pasta.cleanup()

    def avisos(self):
        cfg = C.ler()
        return [x for x in Leitor(cfg, ZabbixDemo(cfg)).saude()["checks"] if x["id"] == "config"]

    def test_avisa_so_quando_falta(self):
        self.assertEqual([], self.avisos())
        self.arq.write_bytes(self.arq.read_bytes() + b"# mudou\n")
        a = self.avisos()
        self.assertEqual(["warn"], [x["state"] for x in a])
        for comando in ("docker compose run --rm preparar", "docker compose up -d --build"):
            self.assertIn(comando, a[0]["detail"])
        os.environ["NOC_VERSAO"] = C.resumo_do_arquivo(self.arq)      # o que o preparar faz
        self.assertEqual([], self.avisos())
        os.environ["NOC_VERSAO"] = ""                                  # demonstração: não há o que comparar
        self.arq.write_bytes(self.arq.read_bytes() + b"# de novo\n")
        self.assertEqual([], self.avisos())


class Resumo(unittest.TestCase):
    def test_texto(self):
        cfg = C.ler(RAIZ / "demo/noc.yaml")
        L = Leitor(cfg, ZabbixDemo(cfg))
        links, vel = L.links(), L.velocidade()
        vel["links"][1].update(download_mbps=None, upload_mbps=None)
        links["links"][2]["status"]["online"] = False
        t = resumo.texto(cfg, links, vel, datetime(2026, 1, 15, 20, 0))
        for l in cfg["links"]:
            self.assertIn(l["nome"], t)
        self.assertEqual((1, 1), (t.count("sem teste recente"), t.count("FORA DO AR")))
        self.assertIn("15/01/2026 20:00", t)
        self.assertEqual(2, t.count("Do contratado"))          # o da Reserva não veio e o Chip não tem plano

    def test_proximo_envio(self):
        cfg = {"telegram": {"resumo_velocidade": ["08:00", "20:00"]}, "medicao": {"velocidade_a_cada": 60}}
        self.assertEqual(3600, resumo.proximo(cfg, datetime(2026, 1, 15, 19, 0)))
        self.assertEqual(12 * 3600, resumo.proximo(cfg, datetime(2026, 1, 15, 20, 0)))
        cfg["telegram"]["resumo_velocidade"] = "sempre"
        self.assertEqual(3480, resumo.proximo(cfg, datetime(2026, 1, 15, 20, 0, tzinfo=timezone.utc)))
        self.assertEqual(3600, resumo.proximo(cfg, datetime(2026, 1, 15, 20, 58, tzinfo=timezone.utc)))

    def test_token_nao_aparece(self):
        with mock.patch.object(resumo.urllib.request, "urlopen", side_effect=OSError("https://api.telegram.org/botSEGREDO/x")), mock.patch("builtins.print") as p:
            self.assertFalse(resumo.mandar("oi", "SEGREDO", "1"))
        self.assertNotIn("SEGREDO", str(p.call_args_list))


def com_modulos(**mudar):
    base = {"roteador": {"endereco": "192.0.2.1", "portas": [{"placa": "igb0", "link": "a"}, {"nome": "Rede local", "placa": "igb1"}]},
            "aparelhos": [{"id": "sw", "nome": "Switch", "tipo": "switch", "endereco": "192.0.2.3"}, {"id": "ap", "nome": "Wi-Fi", "tipo": "wifi", "endereco": "192.0.2.4", "liga_em": "sw"}],
            "proxmox": {"endereco": "192.0.2.10"}, "nobreak": {"endereco": "192.0.2.10"},
            "home_assistant": {"endereco": "http://192.0.2.20:8123", "sensores": [{"nome": "Tomada", "entidade": "sensor.tomada", "unidade": "W"}]}}
    return exemplo(links=[{"id": "a", "nome": "A"}], **dict(base, **mudar))


class Modulos(unittest.TestCase):
    def test_desligados_nao_existem(self):
        cfg = C.validar(exemplo(links=[{"id": "a", "nome": "A"}]))
        self.assertFalse(C.usa_rede_local(cfg))
        self.assertEqual(3, len(provisionar.modelos(cfg)["zabbix_export"]["templates"]))
        self.assertNotIn("zabbix-server", yaml.safe_load(preparar.compose(cfg))["services"])
        self.assertNotIn("nobreak", yaml.safe_load(preparar.compose(cfg))["services"])
        L = Leitor(cfg, ZabbixDemo(cfg))
        self.assertEqual({"trafego": False, "rede": False, "sinais": False, "clima": False, "testar": False}, L.para_a_pagina(False)["modulos"])
        self.assertEqual([], [c for c in L.saude()["checks"] if c["id"] in ("roteador", "proxmox", "nobreak", "home-assistant")])

    def test_ligados(self):
        cfg = C.validar(com_modulos())
        self.assertEqual({C.MODELO_ROTEADOR, C.MODELO_APARELHO, C.MODELO_PROXMOX, C.MODELO_NOBREAK, C.MODELO_CASA}, {m["template"] for m in provisionar.modelos(cfg)["zabbix_export"]["templates"][3:]})
        s = yaml.safe_load(preparar.compose(cfg))["services"]
        self.assertIn("saida", s["zabbix-server"]["networks"])
        self.assertEqual({"interna", "saida"}, set(s["nobreak"]["networks"]))
        self.assertEqual([("proxmox", "PROXMOX_TOKEN")], modulos.faltam_segredos(cfg, {"SNMP_COMUNIDADE": "x", "HOME_ASSISTANT_TOKEN": "y"}))
        env = preparar.env(cfg, "", "1")[0]
        self.assertIn("SNMP_COMUNIDADE=", env)

    def test_erros_de_configuracao(self):
        ap = lambda *xs: {"aparelhos": [dict({"id": "sw", "nome": "S"}, **x) for x in xs]}  # noqa: E731
        for ruim in (ap({"liga_em": "nada"}), ap({"liga_em": "sw"}), ap({"liga_em": "b"}, {"id": "b", "nome": "B", "liga_em": "sw"}), ap({}, {"nome": "Outro"}), ap({"tipo": "geladeira"}), ap({"endereco": "um dois"}),
                     ap({"liga_em": "a"}, {"id": "b", "nome": "B", "liga_em": "a"}), {"roteador": {"endereco": "192.0.2.1", "portas": [{"placa": 'x","y'}]}}, {"roteador": {"endereco": "192.0.2.1", "portas": [{"placa": "x", "link": "z"}]}},
                     {"roteador": {"endereco": "192.0.2.1", "portas": []}}, {"nobreak": {"endereco": "192.0.2.1", "ups": "a b"}}, {"home_assistant": {"endereco": "http://192.0.2.20/x?y", "sensores": [{"nome": "A", "entidade": "sensor.a"}]}},
                     {"home_assistant": {"endereco": "http://192.0.2.20", "sensores": [{"nome": "A", "entidade": "../config"}]}}, {"proxmox": {"endereco": "192.0.2.1", "token": "segredo"}}):
            with self.assertRaises(C.ErroConfig, msg=str(ruim)):
                C.validar(com_modulos(**ruim))

    def test_quem_depende_de_quem(self):
        cfg = C.validar(com_modulos(aparelhos=[{"id": "sw", "nome": "S"}, {"id": "ap", "nome": "W", "endereco": "192.0.2.4", "liga_em": "sw"}, {"id": "cam", "nome": "C", "endereco": "192.0.2.5", "liga_em": "ap"},
                                               {"id": "modem", "nome": "M", "endereco": "192.0.2.6", "liga_em": "a"}]))
        R = C.HOST_ROTEADOR
        self.assertEqual([[R], [R], ["noc-aparelho-ap", R], []], [modulos.acima_dele(cfg, a) for a in cfg["aparelhos"]])
        h = modulos.hosts(cfg, {})
        self.assertEqual(["2", "3", "4", "2"], [h[x]["macros"][0]["value"] for x in (R, "noc-aparelho-ap", "noc-aparelho-cam", "noc-aparelho-modem")])

    def test_volume(self):
        cheia = rede.bytes_por_hora([(0, 8000.0, 60)], [])
        self.assertEqual({0: 3600000.0}, cheia)
        self.assertEqual({0: 3600000.0, 3600: 1800000.0}, rede.bytes_por_hora([(0, 8000.0, 60)], [(3600 + 60 * i, 8000.0) for i in range(30)] + [(10, 1e9)]))
        self.assertEqual(600000.0, rede.bytes_por_hora([(0, 8000.0, 10)], [])[0])          # só 10 minutos medidos: não inventa os outros 50

    def test_nobreak(self):
        texto = 'BEGIN LIST VAR ups\nVAR ups battery.charge "97"\nVAR ups ups.status "OL CHRG"\nVAR ups ups.mfr "Marca \\"X\\""\nVAR ups ups.load ""\nEND LIST VAR ups\n'
        v = nobreak.interpretar(texto, "ups")
        self.assertEqual(("97", "OL CHRG", 'Marca "X"'), (v["battery.charge"], v["ups.status"], v["ups.mfr"]))
        self.assertEqual({C.nut("estado"): "OL CHRG", C.nut("bateria"): "97"}, nobreak.valores(v))
        with self.assertRaisesRegex(nobreak.ErroNut, "não conhece"):
            nobreak.interpretar("ERR UNKNOWN-UPS\n", "ups")

    def test_painel_nao_mostra_endereco(self):
        cfg = C.ler(RAIZ / "demo/noc.yaml")
        L = Leitor(cfg, ZabbixDemo(cfg))
        t = json.dumps([L.modulos.rede(), L.modulos.trafego(), L.saude(), L.para_a_pagina(True)], ensure_ascii=False)
        self.assertNotRegex(t, rotas.IPV4)
        for nao in ("ether1", "sensor.rack", ":8123"):
            self.assertNotIn(nao, t)


def servidor(conversa):
    """Um aparelho de mentira: atende uma conexão, segue a conversa e devolve a porta."""
    s = socket.create_server(("127.0.0.1", 0))

    def atende():
        c, _ = s.accept()
        with c, s:
            try:
                conversa(c)
            except OSError:
                pass
    threading.Thread(target=atende, daemon=True).start()
    return s.getsockname()[1]


def http(respostas):
    """urlopen de mentira: {fim do endereço: objeto}."""
    class R:
        def __init__(self, o):
            self.o = o

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def read(self, *_):
            return json.dumps(self.o).encode()
    return mock.patch("urllib.request.urlopen", lambda pedido, timeout=0: R(next(o for fim, o in respostas.items() if pedido.full_url.endswith(fim))))


class Sinais(unittest.TestCase):
    LINKS = [{"id": x, "nome": x.upper()} for x in ("f", "c", "m", "s")]
    CASA = {"endereco": "http://192.0.2.20:8123", "sensores": [{"nome": "T", "entidade": "sensor.t"}]}
    LISTA = [{"link": "f", "leitor": "onu_realtek", "endereco": "192.0.2.2"}, {"link": "c", "leitor": "sagemcom_f3896", "endereco": "192.0.2.3"},
             {"link": "m", "leitor": "nx620v", "endereco": "192.0.2.4"}, {"link": "s", "leitor": "starlink", "endereco": "192.168.100.1"}]

    def cfg(self, **mudar):
        return C.validar(exemplo(**dict({"links": self.LINKS, "sinais": self.LISTA}, **mudar)))

    def test_configuracao(self):
        cfg = self.cfg(clima={"nome": "Casa", "lat": -23.123456, "lon": -46.987654})
        self.assertEqual((-23.12, -46.99), (cfg["clima"]["lat"], cfg["clima"]["lon"]))        # posição exata não sai daqui
        self.assertFalse(cfg["sinais"][2]["ligar_ssh"])
        i = self.LISTA[0]
        for ruim in ([dict(i, leitor="outro")], [dict(i, link="nada")], [i, i], [dict(i, endereco="")], [dict(i, ligar_ssh=True)], [dict(i, senha="x")], [{"link": "f", "leitor": "home_assistant", "tipo": "fibra", "medidas": {"rx": "sensor.a"}}]):
            with self.assertRaises(C.ErroConfig, msg=str(ruim)):
                self.cfg(sinais=ruim)
        for ruim in ({"tipo": "satelite", "medidas": {"ping": "sensor.a"}}, {"tipo": "fibra", "medidas": {}}, {"tipo": "fibra", "medidas": {"rsrp": "sensor.a"}}, {"tipo": "fibra", "medidas": {"rx": "../config"}}):
            with self.assertRaises(C.ErroConfig, msg=str(ruim)):
                self.cfg(sinais=[dict(ruim, link="f", leitor="home_assistant")], home_assistant=self.CASA)
        for ruim in ({"cidade": "brasil"}, {"cidade": "sao-paulo", "lat": 1}, {"nome": "X", "lat": 100, "lon": 0}):
            with self.assertRaises(C.ErroConfig, msg=str(ruim)):
                self.cfg(clima=ruim)

    def test_nomes_que_o_zabbix_aceita(self):
        ms = provisionar.modelos(self.cfg(clima={"cidade": "brasilia"}, adguard={"endereco": "http://192.0.2.10"}, home_assistant=self.CASA))["zabbix_export"]["templates"]
        self.assertEqual(3 + 4 + 3, len(ms))
        for m in ms:                                                  # o nome técnico não aceita acento
            self.assertRegex(m["template"], r"^[0-9A-Za-z_. -]+$")

    def test_segredo_so_no_programa_que_le(self):
        cfg = self.cfg()
        nomes = ["SINAL_F_USUARIO", "SINAL_F_SENHA", "SINAL_M_SENHA"]
        self.assertEqual(nomes, preparar.segredos_dos_sinais(cfg))
        s = yaml.safe_load(preparar.compose(cfg))["services"]
        self.assertTrue(set(nomes) <= set(s["sinais"]["environment"]))
        self.assertFalse(any(n in json.dumps(v) for k, v in s.items() if k != "sinais" for n in nomes))
        self.assertNotIn("zabbix-server", s)                          # sem outro módulo, o Zabbix continua sem saída para a rede
        self.assertIn("SINAL_M_SENHA=", preparar.env(cfg, "", "1")[0])
        self.assertNotIn("192.0.2.2", json.dumps(provisionar.modelos(cfg)))
        with self.assertRaisesRegex(leitores.ErroSinal, "SINAL_F_USUARIO e SINAL_F_SENHA"):
            sinais.segredos(cfg["sinais"][0], {})

    def test_fibra_por_telnet(self):
        def onu(c):
            def le(n=0):
                t = b""
                while not t.endswith(b"\r"):
                    t += c.recv(1)
                return t.replace(b"\xff\xfe\x01", b"").replace(b"\xff\xfc\x18", b"")[:-1].decode()
            c.sendall(b"\xff\xfb\x01\xff")          # oferta de opção, e outra cortada no meio
            c.sendall(b"\xfd\x18login: ")
            quem = le()
            c.sendall(b"Password: ")
            if (quem, le()) != ("alguem", "certa"):
                c.sendall(b"\r\nLogin incorrect\r\nlogin: ")
                return
            c.sendall(b"\r\nBusyBox\r\nAP# ")
            while True:
                t = le()
                visto.append(t)
                c.sendall({"diag": b"diag\r\nRTK.0> ", "pon get transceiver rx-power": b"\r\nRx Power: -18.75  dBm\r\nRTK.0> ", "pon get transceiver tx-power": b"\r\nTx Power: 2.5  dBm\r\nRTK.0> "}.get(t, b"\r\nAP# "))
        visto = []
        s = {"endereco": "127.0.0.1", "porta": servidor(onu)}
        self.assertEqual({"rx": -18.75, "tx": 2.5}, leitores.onu_realtek(s, {"USUARIO": "alguem", "SENHA": "certa"}))
        self.assertEqual(["diag", "pon get transceiver rx-power", "pon get transceiver tx-power"], visto[:3])
        s["porta"] = servidor(onu)
        with self.assertRaisesRegex(leitores.ErroSinal, "não aceitou"):
            leitores.onu_realtek(s, {"USUARIO": "alguem", "SENHA": "errada"})

    def test_cabo(self):
        desce = [{"channelType": "sc_qam", "power": 4.0, "snr": 38, "rxMer": 380, "uncorrectedErrors": 3, "lockStatus": True}, {"channelType": "sc_qam", "power": 2.0, "snr": 36, "uncorrectedErrors": 0, "lockStatus": True},
                 {"channelType": "ofdm", "power": 30, "rxMer": 410, "uncorrectedErrors": 1, "lockStatus": True}, {"channelType": "sc_qam", "power": -40.0, "snr": 0, "lockStatus": False}]
        with http({"/downstream": {"downstream": {"channels": desce}}, "/upstream": {"upstream": {"channels": [{"channelType": "atdma", "power": 44.5, "lockStatus": True}, {"channelType": "ofdma", "power": 412, "lockStatus": True}]}}}):
            self.assertEqual({"rx": 3.0, "canais": 3, "canais_tx": 2, "erros": 4, "snr": 36, "tx": 44.5}, leitores.sagemcom_f3896({"endereco": "192.0.2.3"}, {}))
        with http({"/downstream": {"outra": 1}, "/upstream": {}}), self.assertRaisesRegex(leitores.ErroSinal, "não é a que"):
            leitores.sagemcom_f3896({"endereco": "192.0.2.3"}, {})

    @staticmethod
    def antena(*campos):
        """Resposta da Starlink montada à mão: [(número, valor)], com float em 4 bytes e bloco como bytes."""
        def num(v):
            saida = b""
            while v > 127:
                saida, v = saida + bytes([v & 127 | 128]), v >> 7
            return saida + bytes([v])

        def msg(cs):
            return b"".join(num(n << 3 | 5) + struct.pack("<f", v) if isinstance(v, float) else num(n << 3) + num(v) if isinstance(v, int) else num(n << 3 | 2) + num(len(b := v if isinstance(v, bytes) else msg(v))) + b for n, v in cs)
        return msg([(2004, list(campos))])

    def test_starlink(self):
        boa = self.antena((1, b"ut01234567"), (2, [(1, 90000)]), (1003, 0.012), (1004, [(1, 0.0025), (5, 0)]), (1009, 28.5))
        self.assertEqual({"estado": "Conectada", "avisos": "nenhum", "perda": 1.2, "ping": 28.5, "obstrucao": 0.25, "ligado": 90000}, leitores.estado_starlink(boa))
        ruim = leitores.estado_starlink(self.antena((1014, [(1, 6)]), (1005, [(3, 1), (6, 1), (9, 1)])))
        self.assertEqual(("Obstruída", "mais lenta por calor, cabo de rede lento"), (ruim["estado"], ruim["avisos"]))
        self.assertNotIn("ping", ruim)
        self.assertEqual("Sem conexão", leitores.estado_starlink(self.antena((1014, [(1, 99)])))["estado"])
        for lixo in (b"", b"\xff\xff", boa[:-3]):
            with self.assertRaises(leitores.ErroSinal):
                leitores.estado_starlink(lixo)

    def test_starlink_pela_rede(self):
        boa = self.antena((1009, 30.0))
        quadro = lambda tipo, marcas, fluxo, d: len(d).to_bytes(3, "big") + bytes([tipo, marcas]) + fluxo.to_bytes(4, "big") + d  # noqa: E731

        def prato(c):
            c.recv(4096)
            corpo = b"\0" + struct.pack(">I", len(boa)) + boa
            tudo = quadro(4, 0, 0, b"") + quadro(6, 0, 0, b"12345678") + quadro(1, 4, 1, b"\x88") + quadro(0, 0, 1, corpo[:7]) + quadro(0, 8, 1, b"\x02" + corpo[7:] + b"\0\0") + quadro(1, 5, 1, b"\x88")
            for i in range(0, len(tudo), 5):
                c.sendall(tudo[i:i + 5])
            while c.recv(4096):                                       # as confirmações do cliente
                pass
        self.assertEqual(30.0, leitores.starlink({"endereco": "127.0.0.1", "porta": servidor(prato)}, {})["ping"])
        with self.assertRaisesRegex(leitores.ErroSinal, "encerrou"):
            leitores.starlink({"endereco": "127.0.0.1", "porta": servidor(lambda c: c.recv(4096))}, {})

    def test_nx620v(self):
        # vetor do FIPS-197, apêndice C.1
        self.assertEqual("69c4e0d86a7b0430d8cdb78070b4c55a", nx620v.aes_cbc(bytes(range(16)), bytes(16), bytes.fromhex("00112233445566778899aabbccddeeff"))[:16].hex())
        x = 65535
        lte, nr = [7, 1, 1, x, x, x, 60, 20, -368, -44, x, 11, x, x, 1300], [11, 1, 1, x, x, x, 70, 64, x, x, x, 80, x, x, 630000]
        texto = "\r\n".join(["@@LIGADO@@", "93784.11 1.0", "@@CELULA@@", "+ECELL: 2," + ",".join(map(str, lte + nr)), "OK", "@@BANDAS@@", '+EDMFAPP: 6,4,"LTE PCC",3,1,2', '+EDMFAPP: 6,4,"LTE SCC0",1,0,7,2',
                              '+EDMFAPP: 6,4,"LTE SCC1",0,0,28,2', '+EDMFAPP: 6,4,"NR PCC",78,1', "@@CALOR@@", '+QTEMP: "soc_max","51"', "@@FIM@@", ""])
        certo = {"rsrp_4g": -92.0, "rsrq_4g": -11.0, "sinr_4g": 11, "banda_4g": "B3+B7", "rsrp": -86, "rsrq": -11.0, "sinr": 17.0, "banda": "n78", "ligado": 93784, "temperatura": 51.0}
        self.assertEqual(certo, nx620v.decifrar(texto))
        self.assertEqual({}, nx620v.celulas("+ECELL: 1," + ",".join(["7"] + ["65535"] * 14)))          # não mediu: não vira número
        s, senha = {"endereco": "192.0.2.4", "ligar_ssh": False}, {"SENHA": "x"}
        with mock.patch.object(nx620v, "_ssh", return_value="Connection refused"), mock.patch.object(nx620v._Pagina, "ligar_ssh") as liga:
            with self.assertRaisesRegex(leitores.ErroSinal, "ligar_ssh"):
                nx620v.nx620v(s, senha)
            liga.assert_not_called()                                    # sem o "true" no noc.yaml ninguém mexe no modem
        with mock.patch.object(nx620v, "_ssh", side_effect=["Connection refused", texto]), mock.patch.object(nx620v._Pagina, "ligar_ssh") as liga, mock.patch("time.sleep"):
            self.assertEqual(certo, nx620v.nx620v(dict(s, ligar_ssh=True), senha))
            liga.assert_called_once()
        with mock.patch.object(nx620v, "_ssh", return_value="Permission denied"), mock.patch.object(nx620v._Pagina, "ligar_ssh") as liga:
            with self.assertRaisesRegex(leitores.ErroSinal, "senha"):
                nx620v.nx620v(dict(s, ligar_ssh=True), senha)
            liga.assert_not_called()

    def test_so_ha_consulta_no_modem(self):
        for _, c in nx620v.COMANDOS:
            self.assertRegex(c, r"^(cat /proc/uptime|/usr/sbin/mobile_cli send_at_cmd 'AT\+(ECELL|EDMFAPP=6,4|QTEMP)' 2>&1)$")

    def test_falha_vira_motivo(self):
        s = {"link": "f", "leitor": "starlink", "endereco": "192.0.2.9"}
        for erro, diz in ((leitores.ErroSinal("porque sim"), "porque sim"), (OSError("192.0.2.9 recusou"), "sem conexão com o aparelho (OSError)"), (KeyError("x"), "a leitura falhou (KeyError)")):
            with mock.patch.dict(sinais.LER, starlink=mock.Mock(side_effect=erro)):
                self.assertEqual({C.SITUACAO: diz}, sinais.uma_leitura(s))

    def test_home_assistant(self):
        s = {"tipo": "movel", "casa": "http://192.0.2.20:8123", "medidas": {"rsrp": "sensor.a", "banda": "sensor.b", "sinr": "sensor.c"}}
        with http({"sensor.a": {"state": "-91.5"}, "sensor.b": {"state": "n78"}, "sensor.c": {"state": "unavailable"}}):
            self.assertEqual({"rsrp": -91.5, "banda": "n78"}, leitores.home_assistant(s, {"TOKEN": "x"}))

    def test_notas(self):
        self.assertEqual(["ruim", "atencao", "ok", "ok", "ruim"], [rede.nota("fibra", "rx", v) for v in (-31, -28, -27, -8, -7)])
        self.assertEqual(["ok", "atencao", "ruim"], [rede.nota("satelite", "obstrucao", v) for v in (0, 3, 6)])
        self.assertIsNone(rede.nota("cabo", "canais", 3))
        for tipo, ms in C.ALERTA_SINAL.items():                     # um alerta nunca dispara com a tela verde
            for m, (menor, maior) in ms.items():
                for v in ([menor - 1] if menor is not None else []) + ([maior + 1] if maior is not None else []):
                    self.assertEqual("ruim", rede.nota(tipo, m, v), (tipo, m, v))

    def test_painel(self):
        cfg = C.ler(RAIZ / "demo/noc.yaml")
        r = Leitor(cfg, ZabbixDemo(cfg)).modulos.sinais()
        self.assertEqual(["fibra", "cabo", "movel"], [s["tipo"] for s in r["links"]])
        self.assertTrue(all(s["estado"] in ("ok", "atencao") and s["medidas"] for s in r["links"]))
        self.assertGreater(next(m["valor"] for m in r["links"][1]["medidas"] if m["id"] == "erros"), 100)       # soma do dia, não a última leitura
        self.assertEqual(24, len(r["clima"]["proximas"]))
        self.assertNotRegex(json.dumps(r), r"sensor\.|192\.0")

        class Mudo(ZabbixDemo):
            def _ultimo(self, item):
                return (0, "") if item["key_"].startswith("noc.sinal") and item["key_"] != C.SITUACAO else (int(self.agora()), "o aparelho não aceitou o usuário e a senha") if item["key_"] == C.SITUACAO else super()._ultimo(item)
        s = Leitor(cfg, Mudo(cfg)).modulos.sinais()["links"][0]
        self.assertEqual(("sem_leitura", []), (s["estado"], s["medidas"]))
        self.assertIn("não aceitou", s["motivo"])

    def test_adguard_so_guarda_totais(self):
        cfg = self.cfg(sinais=None, adguard={"endereco": "http://192.0.2.10:3000"})
        m = provisionar.modelos(cfg)["zabbix_export"]["templates"][3]
        js = m["items"][0]["preprocessing"][0]["parameters"][0]
        self.assertNotRegex(js, "top_")
        self.assertNotIn("192.0.2.10", json.dumps(m))
        self.assertEqual([("adguard", "ADGUARD_USUARIO"), ("adguard", "ADGUARD_SENHA")], modulos.faltam_segredos(cfg, {}))


def ip(*n):
    """Endereço de rede interna só dentro do teste: escrito por extenso, a trava reclamaria, e com razão."""
    return ".".join(map(str, n))


TRES = [{"id": "a", "nome": "A"}, {"id": "b", "nome": "B"}, {"id": "c", "nome": "C"}]


class LookingGlass(unittest.TestCase):
    def test_so_internet(self):
        for certo, sai in ((" 1.1.1.1 ", "1.1.1.1"), ("https://WWW.Exemplo.com/pagina?x=1", "www.exemplo.com"), ("a-b.example.com.", "a-b.example.com"), ("cdn_1.exemplo.com.br", "cdn_1.exemplo.com.br")):
            self.assertEqual(sai, consultas.alvo(certo))
        for ruim in ("", None, ip(10, 0, 0, 1), ip(192, 168, 0, 1), ip(172, 16, 1, 1), ip(127, 0, 0, 1), ip(169, 254, 169, 254), ip(100, 64, 0, 1), ip(0, 0, 0, 0), ip(224, 0, 0, 1), ip(255, 255, 255, 255), "192.0.2.1", "1.1.1", "1.1.1.1.1", "2130706433", "0177.0.0.1", "::1",
                     "localhost", "zabbix-server", "postgres", "roteador.local", "nas.lan", "x.home.arpa", "-c.exemplo.com", "a b.com", "a;reboot.com", "$(id).com", "a.com:22", "a" + "@b.com", "x" * 250 + ".com", "exemplo.com\n" + ip(10, 0, 0, 1)):
            with self.assertRaises(consultas.ErroConsulta, msg=repr(ruim)):
                consultas.alvo(ruim)

    def test_nome_que_aponta_para_dentro(self):
        """O nome é da internet, mas o endereço dele não: quem decide é o endereço."""
        def dns(*ips):
            return mock.patch.object(medir.socket, "getaddrinfo", return_value=[(2, 2, 0, "", (ip, 0)) for ip in ips])
        for ips in ((ip(10, 0, 0, 5),), ("1.1.1.1", ip(192, 168, 0, 1)), (ip(127, 0, 0, 1),), (ip(169, 254, 169, 254),)):
            with dns(*ips), mock.patch.object(medir.subprocess, "run") as roda:
                self.assertEqual("erro", medir.fazer({"alvo": "exemplo.com", "tipo": "ping"}, {})["estado"])
                roda.assert_not_called()
        with dns("1.1.1.1"), mock.patch.object(medir.subprocess, "run", return_value=mock.Mock(stdout="5 packets transmitted, 4 packets received, 20% packet loss\nround-trip min/avg/max = 1.5/2.5/9.0 ms")) as roda:
            self.assertEqual({"estado": "pronto", "perda": 20, "min": 1.5, "media": 2.5, "max": 9.0}, medir.fazer({"alvo": "exemplo.com", "tipo": "ping"}, {}))
        self.assertEqual("1.1.1.1", roda.call_args[0][0][-1])     # vai o endereço conferido, não o nome
        self.assertEqual({"estado": "pronto", "perda": 100}, medir.ler_ping("5 packets transmitted, 0 packets received, 100% packet loss"))

    def test_rota_nao_mostra_a_rede_de_casa(self):
        nomes = {"1.1.1.1": "um.exemplo", "8.8.8.8": "8-8-8-8.dinamico.exemplo"}
        r = medir.ler_rota([[1, ip(192, 168, 0, 1), 0, 0.5], [2, "???", 100, 0], [3, "8.8.8.8", 0, 4], [4, "1.1.1.1", 0, 5], [5, "???", 100, 0]], nomes, "sao-paulo")
        self.assertEqual((False, 4, "interno", "mudo"), (r["chegou"], len(r["saltos"]), r["saltos"][0]["situacao"], r["saltos"][1]["situacao"]))
        self.assertNotIn(ip(192, 168), json.dumps(r))
        f = consultas.Fila(TRES[:1])
        for de in ("painel", "bot"):
            i = f.pedir("rota", "1.1.1.1", None, de)
            f.proximo("a", 0)
            f.entregar(i, "a", r)
            texto = json.dumps(f.resultado(i, de))
            self.assertEqual(de == "bot", "8.8.8.8" in texto)
            self.assertEqual(de == "bot", "8-8-8-8" in texto)
            self.assertIn("um.exemplo", texto)
        for nome, sai in (("187-0-2-1.exemplo.net", ""), (ip(187, 0, 2, 1) + ".exemplo.net", ""), ("c8000201.exemplo.net", "c8000201.exemplo.net"), ("187000002001.exemplo.net", ""), ("ae-1-2.gru.exemplo.net", "ae-1-2.gru.exemplo.net"), (None, "")):
            self.assertEqual(sai, consultas.sem_endereco(nome))

    def test_fila(self):
        hora = [1000.0]
        f = consultas.Fila(TRES, lambda: hora[0])
        i = f.pedir("ping", "1.1.1.1", ["a", "b"], "painel")
        self.assertIsNone(f.proximo("c", 0))
        self.assertEqual({"id": i, "tipo": "ping", "alvo": "1.1.1.1"}, f.proximo("a", 0))
        self.assertIsNone(f.proximo("a", 0))                      # o mesmo pedido não sai duas vezes
        f.entregar(i, "b", {"estado": "pronto", "media": 1})      # b nem tinha pegado
        f.entregar(i, "a", {"estado": "pronto", "media": 7})
        f.entregar(i, "a", {"estado": "pronto", "media": 9})
        self.assertIsNone(f.resultado(i, "bot"))                  # um lado não lê o pedido do outro
        r = f.resultado(i, "painel")
        self.assertEqual((False, 7, "esperando"), (r["pronto"], r["links"][0]["media"], r["links"][1]["estado"]))
        hora[0] += consultas.VALE + 1
        r = f.resultado(i, "painel")
        self.assertEqual((True, "erro"), (r["pronto"], r["links"][1]["estado"]))
        hora[0] += consultas.GUARDA
        self.assertIsNone(f.resultado(i, "painel"))
        for ruim in (("nmap", "1.1.1.1", None, "bot"), ("ping", "1.1.1.1", ["z"], "bot"), ("ping", "1.1.1.1", None, "eu"), ("ping", ip(10, 0, 0, 1), None, "bot")):
            with self.assertRaises(consultas.ErroConsulta):
                f.pedir(*ruim)

    def test_limite_de_pedidos(self):
        hora = [1000.0]
        f = consultas.Fila(TRES, lambda: hora[0])
        for _ in range(consultas.POR_MINUTO["painel"]):
            f.pedir("ping", "1.1.1.1", None, "painel")
        with self.assertRaisesRegex(consultas.ErroConsulta, "espere"):
            f.pedir("ping", "1.1.1.1", None, "painel")
        f.pedir("ping", "1.1.1.1", None, "bot")                   # o bot não paga pelo painel
        hora[0] += 61
        f.pedir("ping", "1.1.1.1", None, "painel")

    def test_pela_rede_e_com_chave(self):
        classe = type("P", (consultas.Pedido,), {"fila": consultas.Fila(TRES[:1]), "chave": "k" * 48})
        s = consultas.Servidor(("127.0.0.1", 0), classe)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        try:
            url = "http://127.0.0.1:%d" % s.server_port
            c = lambda de, chave="k" * 48: consultas.Cliente(de, chave, url)  # noqa: E731
            with self.assertRaisesRegex(consultas.ErroConsulta, "sem permissão"):
                c("bot", "outra").pedir("ping", "1.1.1.1")
            i = c("bot").pedir("ping", "1.1.1.1")
            p = c("coletor").proximo("a")
            c("coletor").entregar(p["id"], "a", {"estado": "pronto", "media": 3})
            self.assertEqual(3, c("bot").resultado(i)["links"][0]["media"])
            with self.assertRaisesRegex(consultas.ErroConsulta, "não existe mais"):
                c("painel").resultado(i)
            with self.assertRaisesRegex(consultas.ErroConsulta, "só vale"):
                c("bot").pedir("ping", ip(10, 0, 0, 1))
        finally:
            s.shutdown()
            s.server_close()

    def test_painel(self):
        """Desligado, o endereço nem existe. Ligado, pede cabeçalho próprio, que outro site não consegue mandar."""
        def pedir(cfg, dados, cabecalhos):
            classe = type("P", (srv.Pedido,), {"app": srv.Aplicacao(cfg, ZabbixDemo(cfg), True)})
            s = srv.Servidor(("127.0.0.1", 0), classe)
            threading.Thread(target=s.serve_forever, daemon=True).start()
            try:
                r = servidor_pede("http://127.0.0.1:%d/api/testar" % s.server_port, dados, cabecalhos)
                return r + (servidor_pede("http://127.0.0.1:%d/api/testar?id=0" % s.server_port, None, {})[0],)
            finally:
                s.shutdown()
                s.server_close()
        bom, certo = {"tipo": "ping", "alvo": "1.1.1.1"}, {"X-NOC": "testar"}
        fechado, aberto = C.ler(RAIZ / "testes/dois-links.yaml"), C.ler(RAIZ / "demo/noc.yaml")
        self.assertEqual((404, 404), pedir(fechado, bom, certo)[::2])
        self.assertEqual((200, {"id": "0"}, 200), pedir(aberto, bom, certo))
        for dados, cab in ((bom, {}), (dict(bom, alvo=ip(10, 0, 0, 1)), certo), (dict(bom, tipo="x"), certo), ([1], certo), (dict(bom, lixo="x" * 2000), certo)):
            self.assertEqual(400, pedir(aberto, dados, cab)[0])

    def test_demonstracao_nao_testa_nada(self):
        cfg, hora = C.ler(RAIZ / "demo/noc.yaml"), [1000.0]
        d = ConsultasDemo(cfg, lambda: hora[0])
        with mock.patch.object(socket, "getaddrinfo", side_effect=AssertionError("a demonstração foi à rede")):
            for tipo in consultas.TIPOS:
                i = d.pedir(tipo, "www.exemplo.com")
                self.assertFalse(d.resultado(i)["pronto"])
                hora[0] += 60
                self.assertTrue(d.resultado(i)["pronto"])

    def test_onde_a_chave_chega(self):
        def servicos(**t):
            return yaml.safe_load(preparar.compose(C.validar(exemplo(links=TRES[:2], **t))))["services"]
        com_chave = lambda s: {n for n, x in s.items() if "NOC_CHAVE_CONSULTAS" in x.get("environment", {})}  # noqa: E731
        self.assertEqual(set(), com_chave(servicos()))
        s = servicos(looking_glass={"ligado": True})
        self.assertEqual({"consultas", "coletor-a", "coletor-b"}, com_chave(s))
        self.assertEqual({"interna": {}}, s["consultas"]["networks"])
        self.assertIn("painel", com_chave(servicos(looking_glass={"ligado": True, "na_tela": True})))


def servidor_pede(url, dados, cabecalhos):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, None if dados is None else json.dumps(dados).encode(), cabecalhos), timeout=10) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


class TelegramDeTeste:
    def __init__(self):
        self.idas = []

    def chamar(self, metodo, **dados):
        self.idas.append((metodo, dados))
        return {"message_id": 500 + len(self.idas)}

    def ultima(self):
        return next(d for m, d in reversed(self.idas) if m != "answerCallbackQuery")


class ConversaDoBot(unittest.TestCase):
    EU, OUTRO = 111222333, 999888777

    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        p = Path(self.pasta.name)
        self.arquivo, base = p / "destinos.json", exemplo(links=TRES, telegram={"ligado": True, "comandos": True}, destinos=[{"nome": "Um", "endereco": "um.example.com"}, {"nome": "Dois", "endereco": "dois.example.com"}])
        (p / "noc.yaml").write_text(yaml.safe_dump(base, allow_unicode=True), encoding="utf-8")
        ambiente = mock.patch.dict("os.environ", {"NOC_DESTINOS": str(self.arquivo), "NOC_CONFIG": str(p / "noc.yaml")})
        ambiente.start()
        self.addCleanup(ambiente.stop)
        self.hora, self.tg, self.fila = [1000.0], TelegramDeTeste(), consultas.Fila(TRES)
        cliente = mock.Mock(pedir=lambda t, a, l=None: self.fila.pedir(t, a, l, "bot"), resultado=lambda i: self.fila.resultado(i, "bot"))
        self.bot = bot.Bot(C.ler(), self.tg, {self.EU}, bot.Lista(self.arquivo), cliente, p / "aplicado.json", lambda: self.hora[0])
        self.fios = []
        self.bot.em_fio = lambda f, *a: self.fios.append((f, a))

    def diz(self, texto, quem=EU, tipo="private", date=None):
        with mock.patch("builtins.print") as self.registro:
            self.bot.atender({"update_id": 1, "message": {"message_id": 1, "date": self.hora[0] if date is None else date, "from": {"id": quem}, "chat": {"id": quem, "type": tipo}, "text": texto}})
        return self.tg.ultima()["text"] if self.tg.idas else None

    def toca(self, rotulo, quem=EU):
        dado = next(b["callback_data"] for l in self.tg.ultima()["reply_markup"]["inline_keyboard"] for b in l if b["text"] == rotulo)
        self.assertLessEqual(len(dado.encode()), 64)
        return self.toca_dado(dado, quem)

    def toca_dado(self, dado, quem=EU):
        with mock.patch("builtins.print"):
            self.bot.atender({"update_id": 2, "callback_query": {"id": "9", "from": {"id": quem}, "data": dado, "message": {"message_id": 70, "chat": {"id": quem, "type": "private"}}}})
        return self.tg.ultima()["text"]

    def nomes(self):
        return [d["nome"] for d in C.ler()["destinos"]]

    def test_so_atende_quem_esta_na_lista(self):
        for quem, tipo in ((self.OUTRO, "private"), (self.EU, "group"), (self.EU, "supergroup")):
            self.assertIsNone(self.diz("/destinos", quem, tipo))
        self.assertIsNone(self.diz("/acrescentar 1.1.1.1", self.OUTRO))
        self.assertEqual([], self.tg.idas)                      # nem uma palavra
        self.diz("/ajuda")
        self.tg.idas.clear()
        self.bot.atender({"update_id": 3, "edited_message": {}})
        self.assertEqual([], self.tg.idas)
        self.assertEqual({1234, 56789}, bot.quem_pode("1234, 56789"))
        self.assertEqual(set(), bot.quem_pode(""))
        for ruim in ("@fulano", "1234 fulano", "-100123456"):
            with self.assertRaises(C.ErroConfig):
                bot.quem_pode(ruim)

    def test_botao_de_outro_nao_vale(self):
        self.diz("/tirar")
        dado = self.tg.ultima()["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
        self.tg.idas.clear()
        with mock.patch("builtins.print"):
            self.bot.atender({"update_id": 2, "callback_query": {"id": "9", "from": {"id": self.OUTRO}, "data": dado, "message": {"message_id": 70, "chat": {"id": self.EU, "type": "private"}}}})
        self.assertEqual([], self.tg.idas)

    def test_acrescentar(self):
        self.diz("/acrescentar")
        self.assertIn("Só vale endereço da internet", self.diz(ip(192, 168, 0, 10)))
        self.assertIn("Que nome", self.diz("novo.example.com"))
        self.assertIn("Já existe", self.diz("um"))
        self.assertIn("os 3 links", self.diz("Exemplo__Um São Paulo"))
        self.assertEqual(["Um", "Dois"], self.nomes())          # nada muda antes do sim
        ok = self.tg.ultima()["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
        self.toca("Pôr")
        self.assertEqual(["Um", "Dois", "Exemplo__Um São Paulo"], self.nomes())
        self.assertEqual("sao-paulo", C.ler()["destinos"][2]["lugar"])
        self.assertIn("já não vale", self.toca_dado(ok))         # segundo toque
        self.assertEqual(3, len(self.nomes()))
        f, a = self.fios.pop()
        self.bot.estado.write_text(json.dumps({"marca": C.do_bot()[1], "erro": ""}), encoding="utf-8")
        f(*a)
        self.assertIn("entrou no ping dos 3 links", self.tg.ultima()["text"])

    def test_tirar_e_devolver(self):
        self.diz("/tirar")
        self.assertIn("Tirar Um", self.toca("Um"))
        self.toca("Tirar")
        self.assertEqual(["Dois"], self.nomes())
        self.diz("/tirar")
        self.toca("Dois")
        self.assertIn("É o último destino", self.toca("Tirar"))
        self.assertEqual(["Dois"], self.nomes())
        self.diz("/acrescentar outro.example.com")
        self.diz("Um")                                           # volta com o nome de antes, em outro endereço
        self.toca("Pôr")
        self.assertEqual({"Um": "outro.example.com", "Dois": "dois.example.com"}, {d["nome"]: d["endereco"] for d in C.ler()["destinos"]})
        self.diz("/tirar")
        self.toca("Um")
        self.toca("Tirar")
        self.assertEqual(["Dois"], self.nomes())
        self.diz("/acrescentar um.example.com")
        self.diz("Um")                                           # volta igual ao noc.yaml: sem cópia na lista do bot
        self.toca("Pôr")
        self.assertEqual((["Um", "Dois"], {"novos": [], "fora": []}), (self.nomes(), C.do_bot()[0]))

    def test_telegram_fora_na_hora_de_contar(self):
        idas = []
        self.bot.tg = mock.Mock(chamar=lambda *a, **k: idas.append(1) or (_ for _ in ()).throw(bot.ErroTelegram("fora")) if len(idas) < 2 else idas.append(k["text"]))
        self.bot.insistir(1, "feito", 2, pausa=0)
        self.assertEqual([1, 1, "feito"], idas)

    def test_cancelar_e_vencer(self):
        self.diz("/tirar")
        self.assertEqual("Nada mudou.", self.toca("Cancelar"))
        self.diz("/tirar")
        self.hora[0] += bot.VALE_CONVERSA + 1
        self.assertIn("já não vale", self.toca("Um"))
        antes = len(self.tg.idas)
        self.diz("/destinos", date=self.hora[0] - bot.VALE_MENSAGEM - 1)          # mandada com o bot desligado
        self.assertEqual(antes, len(self.tg.idas))

    def test_lista_estragada_nao_derruba(self):
        with mock.patch("builtins.print"):
            for texto in ("{", "[]", '{"novos": 1, "fora": []}', '{"novos": [{"nome": "X"}], "fora": []}', '{"novos": [], "fora": ["um", "dois"]}', '{"novos": [7], "fora": []}'):
                self.arquivo.write_text(texto, encoding="utf-8")
                self.assertEqual(["Um", "Dois"], self.nomes(), texto)

    def test_ping_e_rota(self):
        self.diz("/ping 1.1.1.1")
        f, a = self.fios.pop()
        for l, r in (("a", {"estado": "pronto", "perda": 20, "min": 1.0, "media": 12.34, "max": 130.0}), ("b", {"estado": "pronto", "perda": 100}), ("c", {"estado": "erro", "erro": "ocupado"})):
            self.fila.entregar(self.fila.proximo(l, 0)["id"], l, r)
        f(*a, pausa=0)
        self.assertEqual("Ping de 1.1.1.1\n\nA: 12,3 ms (de 1,0 ms a 130 ms), 20% de perda\nB: sem resposta\nC: ocupado", self.tg.ultima()["text"])
        self.diz("/rota exemplo.com")
        self.toca("B")
        self.assertIsNone(self.fila.proximo("a", 0))
        self.fila.entregar(self.fila.proximo("b", 0)["id"], "b", {"estado": "pronto", "chegou": True, "media": 9.0, "saltos": [{"n": 1, "situacao": "interno", "ms": 0.4}, {"n": 2, "situacao": "mudo"}, {"n": 3, "nome": "", "ip": "1.1.1.1", "ms": 9.0}]})
        f, a = self.fios.pop()
        f(*a, pausa=0)
        self.assertIn("1. rede interna - 0,4 ms\n2. não respondeu\n3. 1.1.1.1 - 9,0 ms\n\nChegou em 9,0 ms", self.tg.ultima()["text"])

    def test_aplicador(self):
        """Só aplica o que mudou, tenta de novo o que falhou e não dá por feito o que deu erro antes de reiniciar."""
        class Chega(Exception):
            pass

        def rodar(voltas, *respostas):
            relogio, vezes = [0.0], []
            dorme = lambda _: relogio.__setitem__(0, relogio[0] + 31) or vezes.append(1) or (_ for _ in ()).throw(Chega()) if len(vezes) >= voltas - 1 else (relogio.__setitem__(0, relogio[0] + 31), vezes.append(1))  # noqa: E731
            with mock.patch.object(provisionar, "provisionar", side_effect=respostas) as p, mock.patch.object(provisionar.time, "sleep", dorme), \
                    mock.patch.object(provisionar.time, "monotonic", lambda: relogio[0]), mock.patch("builtins.print"), self.assertRaises(Chega):
                provisionar.vigiar(self.arquivo.parent)
            return p.call_count
        lista = bot.Lista(self.arquivo)
        self.assertEqual(0, rodar(3))                             # o bot nunca mudou nada
        marca = lista.tirar("um")
        self.assertEqual(1, rodar(1, "Zabbix: fora"))
        self.assertTrue(bot.aplicado(self.bot.estado, marca, 1, 0))
        self.assertEqual(2, rodar(6, "Zabbix: fora", ""))         # reiniciou: tenta, espera um minuto e tenta de novo
        self.assertEqual("", bot.aplicado(self.bot.estado, marca, 1, 0))
        self.assertEqual(0, rodar(3))
        self.arquivo.unlink()                                      # apagar o arquivo volta ao noc.yaml
        self.assertEqual(1, rodar(2, ""))

    def test_sem_looking_glass_nao_oferece(self):
        b = bot.Bot(C.ler(), self.tg, {self.EU}, None, relogio=lambda: self.hora[0])
        self.assertNotIn("ping", b.comandos)
        self.bot = b
        self.assertIn("O que eu faço", self.diz("/ping 1.1.1.1"))

    def test_token_nao_aparece(self):
        for erro in (OSError("https://api.telegram.org/botSEGREDO/x"), urllib.error.HTTPError("https://api.telegram.org/botSEGREDO/x", 401, "SEGREDO", {}, None)):
            with mock.patch.object(bot.urllib.request, "urlopen", side_effect=erro), self.assertRaises(bot.ErroTelegram) as e:
                bot.Telegram("SEGREDO").chamar("getMe")
            self.assertNotIn("SEGREDO", str(e.exception))

    def test_quem_tem_o_que(self):
        """O bot fala com a internet e não tem senha do Zabbix; o aplicador tem a senha e não tem internet."""
        s = yaml.safe_load(preparar.compose(C.ler()))["services"]
        self.assertNotIn("SENHA", json.dumps(s["bot"]))
        self.assertIn("saida", s["bot"]["networks"])
        self.assertNotIn("networks", s["aplicador"])            # herda a do provisionar, que é a interna
        self.assertEqual(["interna"], yaml.safe_load((RAIZ / "compose.noc.yml").read_text(encoding="utf-8"))["services"]["provisionar"]["networks"])
        for n in ("painel", "provisionar", "coletor-a"):
            self.assertIn("./bot:/bot:ro", s[n]["volumes"])
        self.assertIn("TELEGRAM_QUEM_PODE=", preparar.env(C.ler(), "", "a")[0])
        self.assertNotIn("bot", yaml.safe_load(preparar.compose(C.validar(exemplo())))["services"])


class Pagina(unittest.TestCase):
    def test_idioma_nao_perde_numero(self):
        """Cada {0} da frase em português volta na inglesa."""
        t = (RAIZ / "painel/idioma-en.js").read_text(encoding="utf-8")
        pares = [x for l in t.splitlines() if l.startswith('    "') for x in json.loads("{%s}" % l.strip().rstrip(",")).items()]
        self.assertGreater(len(pares), 500)
        for a, b in pares:
            self.assertEqual(sorted(set(re.findall(r"\{\d+\}", a))), sorted(set(re.findall(r"\{\d+\}", b))), a)


if __name__ == "__main__":
    unittest.main()
