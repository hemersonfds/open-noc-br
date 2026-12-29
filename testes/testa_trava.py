"""A trava tem de recusar um caso plantado de cada tipo e deixar passar o que é inocente. Os casos são montados em pedaços
para este arquivo não ser, ele mesmo, recusado."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ferramentas"))
import trava  # noqa: E402

J = "".join
RUINS = {
    "endereço IP interno": [J(["host 192.168", ".7.20"]), J(["10.", "1.2.3"]), J(["http://172.16", ".0.9:8080"]), J(["100.64", ".3.4"]), J(["fd12:3456", ":789a::1"])],
    "endereço IP público": [J(["45.33", ".32.156"]), J(["2606:4700", ":4700::1234"])],
    "endereço MAC": [J(["3c:52:82", ":aa:0b:1f"]), J(["3C-52-82", "-AA-0B-1F"]), J(["3c52.82", "aa.0b1f"])],
    "e-mail": [J(["fulana.silva", "@", "provedor.com.br"])],
    "chave privada": [J(["-----BEGIN RSA ", "PRIVATE KEY-----"])],
    "token do Telegram": [J(["123456789", ":", "AAE", "x9" * 16])],
    "token do GitHub": [J(["ghp", "_", "a1B2" * 9]), J(["github", "_pat_", "a1B2" * 9])],
    "chave da AWS": [J(["AKIA", "ABCD1234" * 2])],
    "chave de serviço": [J(["sk", "-", "ab12" * 8]), J(["xoxb", "-", "1234567890-abc"])],
    "token de sessão": [J(["eyJ", "hbGciOiJIUzI1", ".eyJ", "zdWIiOiIxMjM0", ".abc", "DEF123"])],
    "sequência que parece chave": ["0123456789abcdef" * 4],
    "senha ou token escrito": [J(["sen", "ha: abacate2024"]), J(['"pass', 'word": "hunter2hunter"']), J(["TOK", "EN=abc123def"])],
    "termo proibido nº 1 da sua lista": ["painel da MinhaÉmpresa", "minhaempresa.example"],
}
BONS = ["192.0.2.11 e 198.51.100.7 e 203.0.113.9", "referencias: [1.1.1.1, 8.8.8.8]", "2001:db8::1", "a::before { content: 'x' }", "versão 7.0.33 e 5.6.0", "fulana@example.com",
        "1234567+conta@users.noreply.github.com", "senha: ${ZABBIX_ADMIN_SENHA}", "token = arquivo.read_text()", "00:00:5e:00:53:01", "12:30:45", "color: #a855f7", "POSTGRES_PASSWORD=...", "faixa 127.0.0.1:8080"]


class Trava(unittest.TestCase):
    def test_recusa_um_de_cada(self):
        for tipo, casos in RUINS.items():
            for c in casos:
                with self.subTest(tipo=tipo, caso=c[:6]):
                    self.assertIn(tipo, trava.achados(c, ["minhaempresa"]))

    def test_deixa_passar_o_inocente(self):
        for c in BONS:
            with self.subTest(caso=c):
                self.assertEqual([], trava.achados(c, ["minhaempresa"]))

    def test_palavra_liberada_na_lista(self):
        lista = ["fulana", "+fulanadev"]
        for certo in ("github.com/fulanadev/projeto", "io.github.fulanadev.app", "@FulanaDev"):
            self.assertEqual([], trava.batem(certo, lista), certo)
        for errado in ("fulana", "fulanadevsouza", "fulana/fulanadev", "xfulanadev"):
            self.assertEqual([1], trava.batem(errado, lista), errado)

    def test_arquivos(self):
        for n in (".env", ".env.local", "noc.yaml", "compose.links.yml", "copia/banco.sql", "noc.copia", "a/id_ed25519", "x.pem", "captura.pcap"):
            self.assertTrue(trava.do_arquivo(n, b"", [], set()), n)
        for n in ("demo/noc.yaml", "noc.exemplo.yaml", "compose.yml", ".env.exemplo", "docs/seguranca.md"):
            self.assertFalse(trava.do_arquivo(n, b"", [], set()), n)

    def test_foto_com_lugar(self):
        self.assertTrue(trava.do_arquivo("foto.jpg", b"\xff\xd8\xff\xe1\0\x10Exif\0\0GPS", [], set()))

    def test_nao_mostra_o_valor(self):
        r = trava.do_arquivo("a.txt", J(["192.168", ".7.20"]).encode(), [], set())
        self.assertNotIn("192", str(r))

    def test_autor(self):
        self.assertTrue(trava.autor_ruim(J(["fulana", "@", "provedor.com.br"])))
        self.assertFalse(trava.autor_ruim("1234567+conta@users.noreply.github.com"))


if __name__ == "__main__":
    unittest.main()
