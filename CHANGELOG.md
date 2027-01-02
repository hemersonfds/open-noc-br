# O que mudou

A versão mais nova vem primeiro. O zero na frente do número avisa que o projeto é novo: veja [o que ainda não foi testado](README.md#o-que-ainda-não-foi-testado).

**Para atualizar, de qualquer versão:** siga os [quatro passos](docs/copias-e-atualizacao.md#atualizar). O seu `noc.yaml` antigo continua valendo e as senhas do `.env` são mantidas. "Ao atualizar" diz só o que muda sozinho ou o que falta preencher; tudo o que é opcional chega desligado.

## 0.7.1 - 01/01/2027

**Mudou**

- **O painel se ajusta a quem tem um link só.** Somem o placar, "quem chega primeiro" e as outras comparações entre links. No lugar entram o histórico do link, o tempo até cada destino e frases no singular. O aviso de um destino fora do ar deixa de dizer que a culpa é do destino, porque sem um segundo link não dá para saber. Com dois links ou mais o painel continua como era.
- Com um link só, o gráfico de resposta de 6 h, 24 h e 7 dias mostra a linha do valor típico e a faixa do quanto ele variou. Antes, no celular, um dia inteiro virava um borrão.

**Corrigido**

- Quem mudava o `noc.yaml` e só reiniciava os contêineres ficava sem saber por que a mudança não valia; o caso mais comum era o teste da Ookla, que nunca começava. Agora o painel mostra um aviso no alto, com os dois comandos que faltam, e o coletor diz o mesmo no registro dele.
- No histórico de 7 dias, os pings sem resposta entravam na média como 0 ms e faziam o link parecer mais rápido nas horas em que caiu. Vale para qualquer número de links.

**Ao atualizar**

- Nada a preencher. O aplicativo para Android continua o 0.7.0.

## 0.7.0 - 29/12/2026

**Mudou**

- **A licença passa a ser a AGPL-3.0**, no lugar da GPL-3.0. Quem mudar o projeto e oferecer a sua versão pela rede tem de dar o código-fonte dela a quem usa. As versões até a 0.6.0 continuam sob a GPL-3.0. Veja [o resumo](README.md#licença).
- O rodapé do painel tem o link do código-fonte.
- O nome interno do aplicativo para Android mudou.

**Ao atualizar**

- Nada muda se você usa o projeto como ele vem. Se você o modificou e outras pessoas abrem o seu painel, troque o link "Código-fonte", em `painel/index.html`, pelo do seu código.
- Se instalou o aplicativo 0.6.0, desinstale-o antes: o Android trata o 0.7.0 como outro aplicativo.

## 0.6.0 - 29/12/2026

**Novo**

- [Aplicativo para Android](docs/aplicativo.md): o painel pelo ícone na tela do celular. Baixe o APK pronto na [página de versões](https://github.com/hemersonfds/open-noc-br/releases) ou monte o seu.

**Corrigido**

- A auditoria impressa saía sem as colunas "Medições" e "Situação", e com o fundo colorido. O mesmo sumiço acontecia na tela do tablet.
- No Android, o desenho do botão "Rede" aparecia como um quadradinho vazio.

**Ao atualizar**

- Nada muda sozinho. Para usar o aplicativo, o celular precisa alcançar o painel: leia [o que isso expõe](docs/seguranca.md#abrir-o-painel).

## 0.5.0 - 29/12/2026

**Novo**

- [Comandos do bot do Telegram](docs/bot.md): acrescentar e tirar destinos do ping, só para quem você autorizar.
- [Looking glass](docs/bot.md): ping e rota de um endereço, medidos na hora por cada link, pelo bot e, se você quiser, pelo painel.

**Ao atualizar**

- Nada muda se você não ligar. Para usar os comandos, ponha o seu número em `TELEGRAM_QUEM_PODE`, no `.env`.
- Se ligar os comandos, inclua a pasta `bot/` na sua cópia de segurança.
- `looking_glass: na_tela: true` deixa qualquer pessoa que abra o painel mandar testes. Leia [segurança](docs/bot.md#segurança) antes.

## 0.4.0 - 29/12/2026

**Novo**

- [Sinal das conexões](docs/sinais.md): ONU Realtek, Sagemcom F@ST 3896, TP-Link NX620v, Starlink ou o que o Home Assistant já lê.
- [AdGuard Home](docs/modulos.md): consultas, bloqueios e alerta se a proteção for desligada.
- [Tempo lá fora](docs/modulos.md#clima), pelo Open-Meteo.

**Ao atualizar**

- Nada muda se você não ligar. Ao ligar um que peça senha, o `preparar` diz o que preencher no `.env`.
- O clima manda a posição aproximada da cidade a um serviço de fora, e só é grátis para uso não comercial.

## 0.3.0 - 29/12/2026

**Novo**

- [Módulos opcionais](docs/modulos.md): tráfego e volume de cada link pelo roteador (SNMP), mapa da rede com o ping de cada aparelho, Proxmox, nobreak e sensores do Home Assistant.

**Ao atualizar**

- Nada muda se você não ligar. Ligado algum, o servidor do Zabbix passa a alcançar a sua rede local.

## 0.2.0 - 29/12/2026

**Novo**

- Mapa dos caminhos: por onde cada link chega em cada cidade e a disputa entre dois links.
- [Página de auditoria](docs/metodologia.md#auditoria), com metas de qualidade e pronta para imprimir.
- [Cópia diária do banco](docs/copias-e-atualizacao.md), conferida e com alerta se falhar.
- Velocidade de cada link no Telegram, nos horários que você escolher.
- Painel em português e inglês.

**Ao atualizar**

- A cópia diária **começa sozinha**, às 03:30, guardando as 7 últimas em `copias/`. Confira o espaço em disco ou mude em `copia`, no `noc.yaml`.
- Destino sem `lugar` passa a ir para o mapa se tiver uma cidade no nome. Se ele errar, escreva o lugar certo ou `lugar: nenhum`.
- Ponha a `tecnologia` de cada link (fibra, cabo, radio, movel, satelite). Sem ela, a auditoria cobra de um satélite a mesma resposta de uma fibra e não avisa que as metas não foram feitas para internet móvel.

## 0.1.0 - 27/12/2026

Primeira versão: Zabbix completo, um medidor separado para cada link, configuração automática a partir do `noc.yaml`, painel, alertas no Telegram e demonstração com dados inventados.
