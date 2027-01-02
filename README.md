# open-noc-br

Um painel que mostra, ao vivo, como está cada link de internet que você tem: se está no ar, quanto demora, quanto perde, que velocidade entrega e por onde passa. Serve para um link, para dois ou para sete, em casa ou na empresa.

Vem com tudo: o Zabbix completo, um medidor separado para cada link, o painel e a configuração automática. Você só precisa do Docker e edita um arquivo só.

![O painel com dados de demonstração](imagens/painel.png)

![O mapa com o caminho de cada link](imagens/mapa.png)

## Ver funcionando agora

Precisa do [Docker](https://docs.docker.com/get-docker/) com o Compose 2.23.1 ou mais novo. Dentro da pasta do projeto:

```
docker compose --profile demo up --build
```

Abra http://localhost:8088. São quatro links inventados, sem Zabbix e sem medir nada; a tela avisa que os dados são fictícios. Para sair, `Ctrl+C`.

## Instalar de verdade

```
docker compose run --rm --build preparar
```

Isso cria o `noc.yaml` (a sua configuração) e o `.env` (senhas sorteadas no seu computador). Abra o `noc.yaml`, ponha os seus links e rode a mesma linha de novo. Depois:

```
docker compose up -d --build
```

Na primeira vez o Zabbix cria o banco de dados, o que leva de um a cinco minutos. O painel fica em http://localhost:8080 e o Zabbix em http://localhost:8081 (usuário `Admin`, senha em `ZABBIX_ADMIN_SENHA` no `.env`).

**Atenção:** o exemplo mede tudo pela internet deste computador. Para medir cada link de verdade falta um passo, que é o coração do projeto: [fazer cada medidor sair só pelo link dele](docs/saida-por-link.md).

## O que ele mede

| O quê | De quanto em quanto tempo |
|---|---|
| Se o link está no ar, resposta e perda | 1 minuto |
| Ping de 29 destinos (serviços do dia a dia e cidades do mundo) por cada link | 1 minuto |
| Quanto uma página demora para começar a abrir, parte por parte | 1 minuto |
| Velocidade de download e upload (depois que você [liga](docs/velocidade.md)) | 1 hora |
| Por quais cidades cada link passa até cada destino | 1 vez por dia |
| Se dois links estão saindo pelo mesmo lugar | 30 minutos |

E o que ele faz com isso:

- **Mapa dos caminhos:** por onde cada link chega em cada cidade, quem chega primeiro e a disputa entre dois links.
- **Auditoria:** velocidade, resposta, perda e tempo no ar contra metas de qualidade, pronta para imprimir. [De onde vêm as metas](docs/metodologia.md#auditoria).
- **Avisos no Telegram,** com a opção de receber a [velocidade de cada link](docs/instalacao.md#avisos-no-telegram-opcional) nos horários que você escolher.
- **Cópia do banco** todo dia, conferida, com [alerta se falhar](docs/copias-e-atualizacao.md).
- **Painel em português e inglês.**

E, se você tiver os equipamentos, os [módulos opcionais](docs/modulos.md): tráfego e volume de cada link pelo roteador, mapa da rede com o ping de cada aparelho e ponto de Wi-Fi, Proxmox, nobreak, AdGuard, sensores do Home Assistant, o tempo lá fora e o [sinal da fibra, do cabo, do 4G/5G ou da Starlink](docs/sinais.md). Todos nascem desligados.

Também desligados de fábrica: um [bot do Telegram](docs/bot.md) que acrescenta e tira destinos do ping, só para quem você autorizar, e o looking glass, que mede na hora o ping e a rota de um endereço por cada link.

Para abrir o painel pelo ícone na tela do celular, há um [aplicativo para Android](docs/aplicativo.md), para baixar pronto ou montar você mesmo.

Tudo isso, inclusive os destinos, muda no `noc.yaml`.

## Documentação

- [Como a medição funciona e quando vira alerta](docs/metodologia.md)
- [Instalação passo a passo e requisitos](docs/instalacao.md)
- [Fazer cada link sair pelo lugar certo](docs/saida-por-link.md)
- [Módulos opcionais: roteador, rede local, Proxmox, nobreak, Home Assistant, AdGuard e clima](docs/modulos.md)
- [Sinal das conexões: aparelhos aceitos e limites](docs/sinais.md)
- [Comandos do bot e looking glass](docs/bot.md)
- [Aplicativo para Android](docs/aplicativo.md)
- [Teste de velocidade: opções e limites](docs/velocidade.md)
- [Segurança: o que fica aberto e o que não pode ficar](docs/seguranca.md)
- [Cópia de segurança e atualização](docs/copias-e-atualizacao.md)
- [O que mudou em cada versão](CHANGELOG.md)
- [Quando algo não funciona](docs/problemas.md)
- [Contribuir, e a trava contra dados pessoais](docs/contribuir.md)

## O que tem em cada pasta

| Pasta | O que é |
|---|---|
| `noc/` | O programa: configuração, provisionamento do Zabbix, medições, API |
| `painel/` | A página |
| `demo/` | Configuração da demonstração |
| `ferramentas/`, `.githooks/` | A trava contra dados pessoais |
| `testes/` | Testes automáticos |

## Limites conhecidos

- No Docker Desktop (Windows e Mac) dá para ver a demonstração e medir a internet do computador, mas não separar os links nem ver as rotas. Para isso, use um Linux.
- O teste de velocidade usa o Speedtest da Ookla, que é só para uso pessoal e não comercial, e nasce desligado até você aceitar os termos dela. Em empresa, use a [opção livre](docs/velocidade.md).
- O sinal só é lido nos [aparelhos da lista](docs/sinais.md), ou pelo Home Assistant.
- O módulo de clima usa o Open-Meteo, que é grátis só para uso não comercial.
- Só IPv4.
- Os documentos estão só em português. Os nomes de alertas e itens dentro do Zabbix também.
- O painel não tem senha. Ele nasce aberto só para o próprio computador; leia [segurança](docs/seguranca.md) antes de mudar isso.

## O que ainda não foi testado

O projeto é novo. Até aqui ele rodou em computador, máquinas virtuais e simulações. Falta provar:

- **Servidor e roteador físicos, com links de operadora de verdade.** A separação dos links foi testada em máquinas virtuais, com provedores simulados.
- **pfSense e OpenWrt.** Os roteadores testados foram OPNsense, MikroTik e Linux. No OPNsense, as regras foram gravadas direto na configuração, não clicadas na tela.
- **Telegram com um bot de verdade.** O aviso, a volta ao normal, o resumo da velocidade e os comandos foram testados contra um Telegram simulado.
- **Placa ARM, como o Raspberry Pi.** O coletor e os testes automáticos rodaram em ARM só por emulação.
- **Os módulos opcionais com equipamento de verdade.** Roteador, Proxmox, nobreak, Home Assistant, AdGuard e os leitores de sinal foram testados contra programas que imitam cada um. O jeito de ligar o SNMP, o token e o NUT em [modulos.md](docs/modulos.md) segue a documentação de cada produto, mas ninguém ainda rodou esses passos num equipamento.
- **A rota pelo looking glass num Linux com links de verdade.** O ping foi medido na internet; a rota, só no Docker Desktop, que esconde o caminho.
- **O aplicativo num celular de verdade.** Ele foi testado num Android 16 simulado. Falta ver num aparelho físico, em versões mais antigas do Android e atrás de um serviço de login como o Cloudflare Access.
- **Uso contínuo.** Ninguém deixou esta versão ligada por semanas.
- **Firefox e Safari.** O painel só foi visto no Edge e no Chromium.

Depois de instalar, faça a [conferência do cabo](docs/saida-por-link.md#3-conferir): ela mostra se uma queda aparece mesmo na sua rede. Testou algum destes? Conte numa [issue](../../issues), sem pôr seus endereços IP.

## Licença

Copyright (C) 2026 @hemersonfds

Este projeto é software livre, sob a [GNU Affero GPL versão 3](LICENSE) (`AGPL-3.0-only`). Na prática:

- Você pode usar, estudar, mudar e distribuir, inclusive em empresa.
- Se distribuir o projeto, mudado ou não, entregue junto o código-fonte, sob esta mesma licença, e mantenha os avisos de autoria.
- Se mudar o projeto e outras pessoas usarem a sua versão pela rede, ofereça a elas o código-fonte dela. É para isso que serve o link "Código-fonte" no rodapé do painel: aponte-o para o seu código.
- Usar sem mudar nada, ou só para você, não obriga a publicar nada.
- Não há garantia nenhuma.

Até a versão 0.6.0 a licença era a GPL-3.0, e aquelas versões continuam sob ela. A leitura do modem TP-Link NX620v (`noc/nx620v.py`) vem de outro projeto e segue na [GPL-3.0](licencas/GPL-3.0.txt), que permite essa combinação.

Isto é um resumo; o que vale é o texto da licença. Os programas que o projeto usa têm as licenças deles, listadas em [TERCEIROS.md](TERCEIROS.md).
