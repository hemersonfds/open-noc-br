"""Testes do programa, sem Docker e sem rede: python -m unittest discover -s testes -p "testa_*.py" """
import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

import yaml

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from noc import coletor, config as C, contas, leitura, preparar, provisionar, rotas  # noqa: E402
from noc.demo import ZabbixDemo  # noqa: E402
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
            {"medicao": {"velocidade_a_cada": 5}}, {"medicao": {"programa_velocidade": "outro"}}, {"medicao": {"aceito_os_termos_da_ookla": "sim"}}, {"medicao": {"servidor_velocidade": "ftp://x"}}, {"palavra_errada": 1},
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


class Preparar(unittest.TestCase):
    def test_um_proxy_e_um_coletor_por_link(self):
        for n in (1, 7, 20):
            cfg = C.validar(exemplo(links=[{"id": "l%d" % i, "nome": "L%d" % i, "saida": {"tipo": "rede", "ip": "192.0.2.%d" % (10 + i)}} for i in range(n)], rede=REDE))
            d = yaml.safe_load(preparar.compose(cfg))
            self.assertEqual(2 * n, len(d["services"]))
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
            for f in (L.visao, L.links, L.velocidade, L.navegacao, L.ping, L.rotas, L.saude):
                self.assertNotRegex(json.dumps(f(), ensure_ascii=False), rotas.IPV4, f.__name__)
            self.assertEqual(len(cfg["links"]), len(L.links()["links"]))


if __name__ == "__main__":
    unittest.main()
