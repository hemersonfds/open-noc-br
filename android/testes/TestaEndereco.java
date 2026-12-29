package io.github.hemersonfds.opennoc;

/** Roda antes de montar: java, sem Android. */
public class TestaEndereco {
    private static final String FD = "fd00" + "::1";
    private static int erros;

    private static void igual(Object quero, Object veio, String caso) {
        if (quero == null ? veio != null : !quero.equals(veio)) {
            erros++;
            System.out.println("ERRO " + caso + ": quero " + quero + ", veio " + veio);
        }
    }

    /** Escrito por partes para a trava não confundir exemplo com endereço de alguém. */
    private static String ip(int a, int b, int c, int d) {
        return a + "." + b + "." + c + "." + d;
    }

    public static void main(String[] a) {
        String casa = ip(192, 168, 0, 10);
        String[][] casos = {
            {casa + ":8080", "http://" + casa + ":8080/"}, {"  " + casa + "  ", "http://" + casa + "/"}, {"noc.example.com", "https://noc.example.com/"}, {"NOC.Example.com/painel?x=1#wan", "https://noc.example.com/"},
            {"http://noc.example.com", "http://noc.example.com/"}, {"HTTPS://noc.example.com:443/", "https://noc.example.com/"}, {"https://" + casa + ":8443", "https://" + casa + ":8443/"}, {"servidor:8080", "http://servidor:8080/"},
            {"noc.local", "http://noc.local/"}, {"noc.home.arpa:8080", "http://noc.home.arpa:8080/"}, {"[" + FD + "]:8080", "http://[" + FD + "]:8080/"}, {"[2001:db8::1]", "https://[2001:db8::1]/"}, {ip(100, 64, 1, 2) + ":8080", "http://" + ip(100, 64, 1, 2) + ":8080/"},
            {"192.0.2.10", "https://192.0.2.10/"},
            {"", null}, {"   ", null}, {null, null}, {"javascript:alert(1)", null}, {"file:///etc/hosts", null}, {"ftp://noc.example.com", null}, {"usuario:senha@noc.example.com", null}, {"noc exemplo", null}, {"300.1.1.1", null}, {"1.2.3", null},
            {"http://", null}, {"noc.example.com:99999", null}, {"noc.example.com:0", null}, {"intent://x#Intent;end", null},
        };
        for (String[] c : casos) igual(c[1], Endereco.arrumar(c[0]), "arrumar " + c[0]);
        String[] dentro = {ip(10, 1, 2, 3), ip(172, 16, 0, 1), ip(172, 31, 9, 9), ip(127, 0, 0, 1), "localhost", "nas.lan", "[fe80" + "::1]", "[::1]", "[fc00" + "::5]"};
        String[] fora = {ip(172, 32, 0, 1), ip(100, 128, 0, 1), ip(11, 0, 0, 1), "example.com", "local.example.com", "10.example.com", "[2001:db8::1]"};
        for (String c : dentro) igual(true, Endereco.local(c), "local " + c);
        for (String c : fora) igual(false, Endereco.local(c), "local " + c);
        igual("noc.example.com", Endereco.casa("https://NOC.example.com:8443/x"), "casa");
        igual("", Endereco.casa(null), "casa vazia");
        igual("", Endereco.casa("blob:nada aqui"), "casa ruim");
        if (erros > 0) System.exit(1);
        System.out.println("endereços: " + (casos.length + dentro.length + fora.length + 3) + " casos certos");
    }
}
