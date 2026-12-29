# Aplicativo para Android

Abre o painel do seu NOC pelo ícone na tela do celular, numa janela própria. Feito para o Android 8 ou mais novo; até agora, [testado só no 16](../README.md#o-que-ainda-não-foi-testado).

Ele é uma janela para o painel, e não outro painel: mostra o mesmo que o navegador, e nada quando não alcança o NOC. Não manda notificação; para avisos no celular, use o [Telegram](instalacao.md#avisos-no-telegram-opcional).

## Antes: o celular precisa alcançar o NOC

O painel nasce aberto só para o próprio computador. Escolha um caminho:

- **Só em casa:** `abrir_na_rede: true` no `noc.yaml`, e o celular no mesmo Wi-Fi. No aplicativo, escreva o IP do computador e a porta, como `192.0.2.10:8080`.
- **De qualquer lugar, por VPN:** ligue a VPN no celular e use o endereço que o computador tem nela. Também precisa do `abrir_na_rede: true`.
- **De qualquer lugar, pela internet:** um endereço `https` com senha na frente do painel. O aplicativo mostra o pedido de senha. Se a porta de entrada for uma página de login, como a do Cloudflare Access, prefira o código por e-mail: o Google não aceita o login dele dentro de aplicativos.

O que cada um expõe está em [segurança](seguranca.md#abrir-o-painel).

## Baixar pronto

O APK está na [página de versões](https://github.com/hemersonfds/open-noc-br/releases), com o SHA-256 dele ao lado. Baixe só dali: um APK vindo de outro lugar pode ter sido alterado. Depois siga para [instalar](#instalar).

## Ou montar o seu

Para não depender da assinatura de ninguém, ou para mudar o aplicativo. Precisa do Docker, de uns 2 GB de disco e de alguns minutos. O que você montar não atualiza o baixado pronto, nem o contrário: a assinatura é outra, e é preciso desinstalar um para pôr o outro.

O kit do Android é do Google e tem [licença própria](https://developer.android.com/studio/terms). Se você a aceita:

```
docker build --build-arg LICENCA_DO_ANDROID=aceito -t open-noc-br-apk android
```

Crie uma pasta **fora do projeto** para a chave que assina o aplicativo e monte. No Linux e no macOS:

```
mkdir -p ~/.open-noc-br-chave
docker run --rm -v "$PWD/android:/android" -v "$HOME/.open-noc-br-chave:/chave" open-noc-br-apk
```

No Windows, pelo PowerShell:

```
mkdir "$HOME\.open-noc-br-chave"
docker run --rm -v "${PWD}\android:/android" -v "$HOME\.open-noc-br-chave:/chave" open-noc-br-apk
```

O arquivo sai em `android/saida/`.

**Guarde uma cópia da pasta da chave.** O Android só aceita uma versão nova assinada com a mesma chave. Sem ela, será preciso desinstalar o aplicativo e instalar de novo. Quem tiver a chave consegue fazer uma atualização falsa do seu aplicativo: não a mande a ninguém nem a ponha no Git.

## Instalar

Baixe o APK no próprio celular, ou mande-o para lá, e toque nele. O Android pede para liberar a instalação por aquele aplicativo, porque ele não veio da loja. O Play Protect também pode avisar que não conhece quem fez.

Na primeira vez, escreva o endereço do NOC. Daí em diante ele abre direto.

- **Trocar de endereço:** segure o ícone e toque em "Trocar de NOC", ou use o botão voltar na tela inicial do painel.
- **Tela cheia:** o modo TV do painel, que também não deixa a tela apagar.

## O que ele pode e o que guarda

- A única permissão é a internet. Ele não lê contatos, arquivos nem localização.
- Guarda no celular o endereço do NOC e o que o painel já guarda no navegador, como o tema. Não há servidor no meio nem coleta de uso.
- A senha pedida pelo servidor não é gravada pelo aplicativo.
- Certificado que o celular não reconhece é recusado, sem opção de seguir. Se a autoridade é sua, instale-a no Android.
- Endereço `http` fora da rede local só abre depois de um aviso.
- Link para outro site abre no navegador.

## Mudar o aplicativo

O código está em `android/`, em Java e sem bibliotecas de fora. Para publicar o seu com outro nome, troque `io.github.hemersonfds.opennoc` em todos os arquivos da pasta e o nome em `res/values/strings.xml` e `res/values-en/strings.xml`. A cada versão, aumente `versionCode` e `versionName` no `AndroidManifest.xml`.
