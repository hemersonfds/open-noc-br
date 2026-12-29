package io.github.hemersonfds.opennoc;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.Insets;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.print.PrintAttributes;
import android.print.PrintManager;
import android.text.InputType;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.view.inputmethod.InputMethodManager;
import android.webkit.HttpAuthHandler;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.SslErrorHandler;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import org.json.JSONArray;
import org.json.JSONException;

/**
 * O painel do NOC numa janela própria. A pessoa diz o endereço uma vez; daí em diante o aplicativo abre direto nele.
 * Não há servidor no meio nem coleta de dados: ele só fala com o endereço escrito.
 */
public class Principal extends Activity {
    private static final String TROCAR = "io.github.hemersonfds.opennoc.TROCAR", IMPRIMIR = "noc-app:imprimir";
    private static final int SALVAR = 1;
    /** Duas coisas que o navegador faz e o WebView não: imprimir a auditoria e entregar o arquivo de alertas. */
    private static final String PONTE = "(function(){if(window.__noc)return;window.__noc=1;window.print=function(){location.href='" + IMPRIMIR + "'};"
            + "var o=URL.createObjectURL;URL.createObjectURL=function(b){window.__nocArquivo=null;if(b&&b.text&&/csv/.test(b.type))b.text().then(function(t){window.__nocArquivo=t});return o.call(URL,b)}})()";

    private WebView pagina;
    private View tela, cheia;
    private TextView titulo, texto, ajuda;
    private EditText campo;
    private Button principal, outro;
    private ProgressBar progresso;
    private FrameLayout raiz;
    private WebChromeClient.CustomViewCallback fecharCheia;
    private SharedPreferences guardado;
    private String arquivo;
    private boolean falhou, limparHistorico;

    @Override
    protected void onCreate(Bundle estado) {
        super.onCreate(estado);
        setContentView(R.layout.principal);
        guardado = getSharedPreferences("noc", MODE_PRIVATE);
        raiz = findViewById(R.id.raiz);
        pagina = findViewById(R.id.pagina);
        tela = findViewById(R.id.tela);
        titulo = findViewById(R.id.titulo);
        texto = findViewById(R.id.texto);
        ajuda = findViewById(R.id.ajuda);
        campo = findViewById(R.id.endereco);
        principal = findViewById(R.id.principal);
        outro = findViewById(R.id.outro);
        progresso = findViewById(R.id.progresso);
        campo.setOnEditorActionListener((v, acao, tecla) -> {
            // o Enter de um teclado de verdade chega duas vezes: ao apertar e ao soltar
            if (tecla == null || tecla.getAction() == KeyEvent.ACTION_DOWN) principal.performClick();
            return true;
        });
        outro.setOnClickListener(v -> pedirEndereco());
        if (Build.VERSION.SDK_INT >= 30) {
            // do Android 15 em diante a janela vai até a borda: o painel fica fora da barra de cima, do recorte e do teclado
            raiz.setOnApplyWindowInsetsListener((v, i) -> {
                Insets b = i.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                v.setPadding(b.left, b.top, b.right, b.bottom);
                return WindowInsets.CONSUMED;
            });
        }
        if (Build.VERSION.SDK_INT >= 33) getOnBackInvokedDispatcher().registerOnBackInvokedCallback(0, this::voltar);
        prepararPagina();
        if (TROCAR.equals(getIntent().getAction()) || endereco() == null) pedirEndereco();
        else abrir();
    }

    @Override
    protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        if (TROCAR.equals(i.getAction())) pedirEndereco();
    }

    private String endereco() {
        return guardado.getString("endereco", null);
    }

    private String casaDoNoc() {
        return Endereco.casa(endereco());
    }

    private boolean noNoc() {
        String c = casaDoNoc();
        return !c.isEmpty() && c.equals(Endereco.casa(pagina.getUrl()));
    }

    // ---------------------------------------------------------------- telas
    private void pedirEndereco() {
        String atual = endereco();
        titulo.setText(R.string.boas_vindas);
        texto.setText(R.string.explica);
        campo.setText(atual == null ? "" : atual.replaceFirst("^http://", "").replaceFirst("/$", ""));
        campo.setVisibility(View.VISIBLE);
        ajuda.setVisibility(View.VISIBLE);
        outro.setVisibility(View.GONE);
        principal.setText(R.string.abrir);
        principal.setOnClickListener(v -> usar(campo.getText().toString()));
        mostrarTela(true);
        campo.requestFocus();
        campo.selectAll();
    }

    private void mostrarErro(int frase) {
        falhou = true;
        titulo.setText(R.string.erro_titulo);
        texto.setText(getString(frase, endereco().replaceFirst("^https?://", "").replaceFirst("/$", "")));
        campo.setVisibility(View.GONE);
        ajuda.setVisibility(View.GONE);
        outro.setVisibility(View.VISIBLE);
        principal.setText(R.string.tentar);
        principal.setOnClickListener(v -> abrir());
        mostrarTela(true);
    }

    private void mostrarTela(boolean sim) {
        tela.setVisibility(sim ? View.VISIBLE : View.GONE);
        pagina.setVisibility(sim ? View.INVISIBLE : View.VISIBLE);
        if (sim) progresso.setVisibility(View.GONE);
        else ((InputMethodManager) getSystemService(INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(raiz.getWindowToken(), 0);
    }

    private void usar(String escrito) {
        String novo = Endereco.arrumar(escrito);
        if (novo == null) {
            campo.setError(getString(R.string.endereco_ruim));
            return;
        }
        if (novo.startsWith("http://") && !Endereco.local(Endereco.casa(novo))) {
            new AlertDialog.Builder(this).setTitle(R.string.sem_cripto_titulo).setMessage(R.string.sem_cripto)
                    .setPositiveButton(R.string.abrir_assim, (d, b) -> guardarEAbrir(novo)).setNegativeButton(R.string.corrigir, null).show();
            return;
        }
        guardarEAbrir(novo);
    }

    private void guardarEAbrir(String novo) {
        guardado.edit().putString("endereco", novo).apply();
        limparHistorico = true;
        abrir();
    }

    private void abrir() {
        falhou = false;
        mostrarTela(false);
        pagina.loadUrl(endereco());
    }

    // ---------------------------------------------------------------- a página
    private void prepararPagina() {
        WebSettings s = pagina.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        pagina.setBackgroundColor(getColor(R.color.fundo));
        pagina.setWebViewClient(new Navegacao());
        pagina.setWebChromeClient(new Moldura());
        pagina.setDownloadListener((url, agente, nome, tipo, tamanho) -> {
            if (url.startsWith("blob:") && noNoc()) pegarArquivo(12);
        });
    }

    private final class Navegacao extends WebViewClient {
        /** O NOC e a página de senha que ele chamar ficam aqui; link para outro site vai para o navegador. */
        @Override
        public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
            if (!r.isForMainFrame()) return false;
            Uri u = r.getUrl();
            if (IMPRIMIR.equals(u.toString())) {
                if (noNoc()) imprimir();
                return true;
            }
            boolean web = "https".equals(u.getScheme()) || "http".equals(u.getScheme());
            if (web && (!noNoc() || r.isRedirect() || !r.hasGesture() || casaDoNoc().equals(Endereco.casa(u.toString())))) return false;
            if (web || ("mailto".equals(u.getScheme()) && r.hasGesture())) {
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, u).addCategory(Intent.CATEGORY_BROWSABLE));
                } catch (ActivityNotFoundException e) {
                    avisar(R.string.sem_app);
                }
            }
            return true;
        }

        @Override
        public void onPageStarted(WebView v, String url, Bitmap icone) {
            if (!falhou) progresso.setVisibility(View.VISIBLE);
        }

        @Override
        public void onPageFinished(WebView v, String url) {
            progresso.setVisibility(View.GONE);
            if (limparHistorico && !falhou) {
                limparHistorico = false;
                v.clearHistory();
            }
            if (noNoc()) v.evaluateJavascript(PONTE, null);
        }

        @Override
        public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
            if (r.isForMainFrame()) mostrarErro(e.getErrorCode() == ERROR_HOST_LOOKUP ? R.string.erro_nome : e.getErrorCode() == ERROR_FAILED_SSL_HANDSHAKE ? R.string.erro_certificado : R.string.erro_rede);
        }

        /** Senha cancelada: sem isto sobraria a página vazia que o servidor manda. */
        @Override
        public void onReceivedHttpError(WebView v, WebResourceRequest r, WebResourceResponse e) {
            if (r.isForMainFrame() && e.getStatusCode() == 401 && casaDoNoc().equals(Endereco.casa(r.getUrl().toString()))) mostrarErro(R.string.erro_senha);
        }

        @Override
        public void onReceivedSslError(WebView v, SslErrorHandler h, SslError e) {
            h.cancel();                                  // nunca segue com certificado ruim
            if (casaDoNoc().equals(Endereco.casa(e.getUrl()))) mostrarErro(R.string.erro_certificado);
        }

        @Override
        public void onReceivedHttpAuthRequest(WebView v, HttpAuthHandler h, String casa, String reino) {
            if (!casaDoNoc().equals(casa.toLowerCase(Locale.ROOT))) {
                h.cancel();
                return;
            }
            pedirSenha(h, casa);
        }

        @Override
        public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail d) {
            raiz.removeView(v);
            v.destroy();
            recreate();
            return true;
        }
    }

    /** O modo TV do painel usa a tela cheia; nele a tela do celular não apaga. */
    private final class Moldura extends WebChromeClient {
        @Override
        public void onProgressChanged(WebView v, int quanto) {
            progresso.setProgress(quanto);
        }

        @Override
        public void onShowCustomView(View v, CustomViewCallback fechar) {
            if (cheia != null) {
                fechar.onCustomViewHidden();
                return;
            }
            cheia = v;
            fecharCheia = fechar;
            raiz.addView(v, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
            telaCheia(true);
        }

        @Override
        public void onHideCustomView() {
            if (cheia == null) return;
            raiz.removeView(cheia);
            cheia = null;
            fecharCheia = null;
            telaCheia(false);
        }
    }

    @SuppressWarnings("deprecation")
    private void telaCheia(boolean sim) {
        if (sim) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if (Build.VERSION.SDK_INT >= 30) {
            WindowInsetsController c = getWindow().getInsetsController();
            if (c == null) return;
            c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            if (sim) c.hide(WindowInsets.Type.systemBars());
            else c.show(WindowInsets.Type.systemBars());
        } else {
            getWindow().getDecorView().setSystemUiVisibility(sim ? View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY : 0);
        }
    }

    /** Senha pedida pelo servidor na frente do painel (Caddy, Nginx). Fica só na memória: ao fechar o aplicativo, pede de novo. */
    private void pedirSenha(HttpAuthHandler h, String casa) {
        LinearLayout l = new LinearLayout(this);
        int m = (int) (24 * getResources().getDisplayMetrics().density);
        l.setPadding(m, m / 3, m, 0);
        l.setOrientation(LinearLayout.VERTICAL);
        EditText usuario = new EditText(this), senha = new EditText(this);
        usuario.setHint(R.string.usuario);
        usuario.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);
        usuario.setAutofillHints(View.AUTOFILL_HINT_USERNAME);
        senha.setHint(R.string.senha);
        senha.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        senha.setAutofillHints(View.AUTOFILL_HINT_PASSWORD);
        l.addView(usuario);
        l.addView(senha);
        new AlertDialog.Builder(this).setTitle(getString(R.string.senha_titulo, casa)).setView(l)
                .setPositiveButton(R.string.entrar, (d, b) -> h.proceed(usuario.getText().toString(), senha.getText().toString()))
                .setNegativeButton(R.string.cancelar, (d, b) -> h.cancel()).setOnCancelListener(d -> h.cancel()).show();
    }

    // ---------------------------------------------------------------- imprimir e salvar
    private void imprimir() {
        String nome = getString(R.string.nome);
        getSystemService(PrintManager.class).print(nome, pagina.createPrintDocumentAdapter(nome), new PrintAttributes.Builder().build());
    }

    private void pegarArquivo(int vezes) {
        pagina.evaluateJavascript("window.__nocArquivo", v -> {
            if ("null".equals(v) && vezes > 0) {
                pagina.postDelayed(() -> pegarArquivo(vezes - 1), 150);
                return;
            }
            try {
                arquivo = new JSONArray("[" + v + "]").getString(0);
                if ("null".equals(v)) throw new JSONException("vazio");
                startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("text/csv")
                        .putExtra(Intent.EXTRA_TITLE, "noc-alertas-" + new SimpleDateFormat("yyyyMMdd-HHmm", Locale.ROOT).format(new Date()) + ".csv"), SALVAR);
            } catch (JSONException | ActivityNotFoundException e) {
                avisar(R.string.nao_salvo);
            }
        });
    }

    @Override
    protected void onActivityResult(int pedido, int resposta, Intent dados) {
        super.onActivityResult(pedido, resposta, dados);
        if (pedido != SALVAR || resposta != RESULT_OK || dados == null || arquivo == null) return;
        try (OutputStream s = getContentResolver().openOutputStream(dados.getData())) {
            s.write(("\uFEFF" + arquivo).getBytes(StandardCharsets.UTF_8));      // a marca que faz o Excel ler os acentos
            avisar(R.string.salvo);
        } catch (IOException | RuntimeException e) {
            avisar(R.string.nao_salvo);
        }
        arquivo = null;
    }

    private void avisar(int frase) {
        Toast.makeText(this, frase, Toast.LENGTH_LONG).show();
    }

    // ---------------------------------------------------------------- voltar, pausar
    private void voltar() {
        if (cheia != null) {
            fecharCheia.onCustomViewHidden();
        } else if (tela.getVisibility() == View.VISIBLE) {
            if (campo.getVisibility() == View.VISIBLE && endereco() != null && pagina.getUrl() != null && !falhou) mostrarTela(false);
            else finish();
        } else if (pagina.canGoBack()) {
            pagina.goBack();
        } else {
            CharSequence[] opcoes = {getString(R.string.atualizar), getString(R.string.trocar), getString(R.string.sair)};
            new AlertDialog.Builder(this).setItems(opcoes, (d, n) -> {
                if (n == 0) abrir();
                else if (n == 1) pedirEndereco();
                else finish();
            }).show();
        }
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        voltar();
    }

    @Override
    protected void onPause() {
        super.onPause();
        pagina.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        pagina.onResume();
    }
}
