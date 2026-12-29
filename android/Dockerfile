# As ferramentas que montam o APK. O kit do Android é do Google e tem licença própria: só entra se quem está montando disser que aceita.
FROM eclipse-temurin:21.0.13_9-jdk-noble
ARG LICENCA_DO_ANDROID=nao
RUN if [ "$LICENCA_DO_ANDROID" != aceito ]; then echo "Leia https://developer.android.com/studio/terms e, se aceitar, repita com LICENCA_DO_ANDROID=aceito"; exit 1; fi
ENV ANDROID_HOME=/sdk
RUN set -e; apt-get update -q; apt-get install -qy --no-install-recommends unzip curl; rm -rf /var/lib/apt/lists/*; \
    curl -fsSo /tmp/f.zip https://dl.google.com/android/repository/commandlinetools-linux-17093898_latest.zip; \
    echo "c71a5ad028f8cd0ed744b0876beb0007f93d082a7ba3e215685bb2b6420da9d3  /tmp/f.zip" | sha256sum -c -; \
    unzip -q /tmp/f.zip -d /tmp; mkdir -p /sdk/cmdline-tools; mv /tmp/cmdline-tools /sdk/cmdline-tools/latest; rm /tmp/f.zip
RUN yes | /sdk/cmdline-tools/latest/bin/sdkmanager --licenses >/dev/null; /sdk/cmdline-tools/latest/bin/sdkmanager "platforms;android-36" "build-tools;36.0.0" >/dev/null
COPY montar.sh /montar.sh
ENTRYPOINT ["sh", "/montar.sh"]
