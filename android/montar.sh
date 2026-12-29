#!/bin/sh
# Monta o APK sem Gradle: o projeto não tem dependências. Roda dentro do contêiner (docs/aplicativo.md).
# Entra: esta pasta em /android. Sai: /android/saida. A chave que assina fica em /chave.
set -eu
F=$ANDROID_HOME/build-tools/36.0.0 KIT=$ANDROID_HOME/platforms/android-36/android.jar T=$(mktemp -d)
cd /android
VERSAO=$(sed -n 's/.*versionName="\([^"]*\)".*/\1/p' AndroidManifest.xml)

mkdir "$T/teste"
javac -encoding UTF-8 -d "$T/teste" codigo/io/github/hemersonfds/opennoc/Endereco.java testes/TestaEndereco.java
java -cp "$T/teste" io.github.hemersonfds.opennoc.TestaEndereco

"$F/aapt2" compile --dir res -o "$T/res.zip"
"$F/aapt2" link -o "$T/base.apk" -I "$KIT" --manifest AndroidManifest.xml --java "$T/gerado" "$T/res.zip"
mkdir "$T/classes" "$T/dex"
javac -encoding UTF-8 -Xlint:deprecation -Xlint:-options -source 8 -target 8 -bootclasspath "$KIT:$F/core-lambda-stubs.jar" -d "$T/classes" $(find codigo "$T/gerado" -name '*.java')
"$F/d8" --release --min-api 26 --lib "$KIT" --output "$T/dex" $(find "$T/classes" -name '*.class')
(cd "$T/dex" && jar --update --no-manifest --file "$T/base.apk" classes.dex)
"$F/zipalign" -f 4 "$T/base.apk" "$T/alinhado.apk"

# O Android só atualiza um aplicativo por outro assinado com a mesma chave. Perdeu a chave, cada pessoa terá de desinstalar e instalar de novo.
if [ ! -s /chave/open-noc-br.p12 ]; then
  umask 077
  head -c 24 /dev/urandom | base64 | tr -d '/+=\n' > /chave/senha.txt
  keytool -genkeypair -keystore /chave/open-noc-br.p12 -storetype PKCS12 -storepass:file /chave/senha.txt -alias noc -keyalg RSA -keysize 4096 -validity 12000 -dname "CN=open-noc-br" 2>/dev/null
  echo "criei a chave que assina o aplicativo. Guarde uma cópia da pasta dela em lugar seguro, fora do Git."
fi
umask 022
mkdir -p saida
APK=saida/open-noc-br-$VERSAO.apk
"$F/apksigner" sign --ks /chave/open-noc-br.p12 --ks-key-alias noc --ks-pass file:/chave/senha.txt --v4-signing-enabled false --out "$APK" "$T/alinhado.apk"
"$F/apksigner" verify --min-sdk-version 26 "$APK"
rm -rf "$T"
chown -R "$(stat -c %u:%g /android)" saida /chave 2>/dev/null || true      # no Linux, para não sobrar arquivo do root
echo "pronto: android/$APK ($(du -k "$APK" | cut -f1) KB)"
sha256sum "$APK" | cut -d' ' -f1 | sed 's/^/sha256: /'
