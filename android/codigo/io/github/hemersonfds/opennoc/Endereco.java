package io.github.hemersonfds.opennoc;

import java.net.URI;
import java.net.URISyntaxException;
import java.util.Locale;

/** O endereço do NOC: arruma o que a pessoa escreveu e diz se é da rede local. Sem nada do Android, para poder ser testado no computador. */
final class Endereco {
    private Endereco() { }

    /** "192.0.2.10:8080" vira "http://192.0.2.10:8080/". Devolve null se não der para entender. */
    static String arrumar(String texto) {
        String t = texto == null ? "" : texto.trim();
        if (t.isEmpty() || t.length() > 300) return null;
        boolean disse = t.contains("://");
        URI u;
        try {
            u = new URI(disse ? t : "http://" + t);
        } catch (URISyntaxException e) {
            return null;
        }
        String esquema = u.getScheme().toLowerCase(Locale.ROOT), casa = u.getHost();
        if (casa == null || u.getUserInfo() != null || u.getPort() > 65535 || u.getPort() == 0 || !(esquema.equals("http") || esquema.equals("https"))) return null;
        casa = casa.toLowerCase(Locale.ROOT);
        if (casa.matches("[0-9.]+") && !ipv4(casa)) return null;
        if (!disse && !local(casa)) esquema = "https";      // na internet, só sem criptografia se a pessoa pedir
        int porta = u.getPort();
        if (porta == (esquema.equals("https") ? 443 : 80)) porta = -1;
        return esquema + "://" + casa + (porta < 0 ? "" : ":" + porta) + "/";
    }

    /** Rede de casa, do trabalho ou de uma VPN como a Tailscale, que usa de 100.64 a 100.127. */
    static boolean local(String casa) {
        String c = casa.toLowerCase(Locale.ROOT);
        if (c.startsWith("[")) return c.equals("[::1]") || c.matches("\\[f[cd][0-9a-f]{2}:.*|\\[fe[89ab][0-9a-f]:.*");
        if (ipv4(c)) {
            String[] p = c.split("\\.");
            int a = Integer.parseInt(p[0]), b = Integer.parseInt(p[1]);
            return a == 10 || a == 127 || (a == 192 && b == 168) || (a == 172 && b >= 16 && b <= 31) || (a == 169 && b == 254) || (a == 100 && b >= 64 && b <= 127);
        }
        return !c.contains(".") || c.matches(".*\\.(local|lan|home|internal|localdomain|home\\.arpa)");
    }

    static String casa(String url) {
        try {
            String h = url == null ? null : new URI(url).getHost();
            return h == null ? "" : h.toLowerCase(Locale.ROOT);
        } catch (URISyntaxException e) {
            return "";
        }
    }

    private static boolean ipv4(String c) {
        return c.matches("((25[0-5]|2[0-4]\\d|1?\\d?\\d)(\\.(?!$)|$)){4}");
    }
}
