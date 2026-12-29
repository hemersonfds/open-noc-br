# Uma base, três usos: preparar/provisionar/painel ("nucleo") e as medições de cada link ("coletor").
FROM python:3.13.18-alpine3.25 AS nucleo
RUN pip install --no-cache-dir --disable-pip-version-check --root-user-action=ignore pyyaml==6.0.3 tzdata==2026.6
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY noc/ noc/
COPY demo/ demo/
COPY testes/dois-links.yaml testes/sete-links.yaml testes/
COPY painel/ painel/

FROM nucleo AS coletor
RUN apk add --no-cache mtr
# O programa de velocidade vem da página oficial de quem o faz e só entra se for exatamente o arquivo conferido.
# "ookla" só chega aqui depois que a pessoa aceita os termos no noc.yaml (noc/preparar.py). O programa dela é proprietário:
# cada um baixa o seu ao construir, e a imagem pronta com ele não pode ser publicada.
ARG PROGRAMA=nenhum
RUN set -e; case "$PROGRAMA-$(uname -m)" in \
      ookla-x86_64) n=speedtest u=https://install.speedtest.net/app/cli/ookla-speedtest-1.3.0-linux-x86_64.tgz s=e0ab79b62393c1d8950ac35cbf49385544b7bc515b6d2c354475dbccca055a7d ;; \
      ookla-aarch64) n=speedtest u=https://install.speedtest.net/app/cli/ookla-speedtest-1.3.0-linux-aarch64.tgz s=ef97c6f3c3717744e71ea986452599251c2f66105b84186fe7a364ebcb2279a6 ;; \
      librespeed-x86_64) n=librespeed-cli u=https://github.com/librespeed/speedtest-cli/releases/download/v1.0.15/librespeed-cli_1.0.15_linux_amd64.tar.gz s=78c94e6e9cdd69bc4c3fb393ef12a132363a0e9b3f725c5cfd193de5b66e11de ;; \
      librespeed-aarch64) n=librespeed-cli u=https://github.com/librespeed/speedtest-cli/releases/download/v1.0.15/librespeed-cli_1.0.15_linux_arm64.tar.gz s=ebba182d9bc9cda28f2e1c3be829d71acd2440d4794b7aa7998ce4e40e8a2f0f ;; \
      nenhum-*) exit 0 ;; \
      *) echo "sem programa de velocidade para $PROGRAMA em $(uname -m)"; exit 1 ;; esac; \
    wget -qO /tmp/v.tgz "$u"; echo "$s  /tmp/v.tgz" | sha256sum -c -; tar -xzf /tmp/v.tgz -C /usr/local/bin "$n"; chown root:root "/usr/local/bin/$n"; rm /tmp/v.tgz

# Lê o sinal dos modems. O SSH é para o NX620v; ele só funciona com um usuário que exista na imagem.
FROM nucleo AS sinais
RUN apk add --no-cache openssh-client-default && adduser -D -H -u 1000 noc

# Só ela conhece a senha do banco: faz a cópia de segurança diária.
FROM nucleo AS copia
RUN apk add --no-cache postgresql17-client
