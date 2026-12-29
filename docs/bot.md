# Comandos do bot e looking glass

Duas funções opcionais que mudam a natureza do NOC: sem elas ele só lê; com elas, alguém pode mandá-lo fazer algo. Por isso as duas nascem desligadas.

| No `noc.yaml` | O que passa a existir |
|---|---|
| `telegram: comandos: true` | o bot acrescenta e tira destinos do ping, só para quem estiver na sua lista |
| `looking_glass: ligado: true` | ping e rota de um endereço qualquer, medidos na hora por cada link, pelo bot |
| `looking_glass: na_tela: true` | o mesmo, também pelo painel |

## Ligar os comandos do bot

Antes, deixe os [avisos no Telegram](instalacao.md#avisos-no-telegram-opcional) funcionando: o bot é o mesmo.

1. No `noc.yaml`:

   ```yaml
   telegram:
     ligado: true
     comandos: true
   looking_glass:
     ligado: true        # opcional: acrescenta /ping e /rota
   ```
2. Rode `docker compose run --rm preparar` e `docker compose up -d --build`.
3. Mande qualquer mensagem ao bot. Ele não responde, porque ainda não conhece você. O seu número aparece neste computador:

   ```
   docker compose logs bot
   ```
4. Ponha o número em `TELEGRAM_QUEM_PODE` no `.env` (mais de um, separados por vírgula) e rode `docker compose up -d`.

É o número que vale, não o nome de usuário: o nome pode trocar de dono.

## O que ele entende

| Comando | O que faz |
|---|---|
| `/destinos` | mostra o que é testado com ping |
| `/acrescentar` | pergunta o endereço e o nome, mostra como vai ficar e só muda depois que você toca em *Pôr* |
| `/tirar` | mostra a lista; também só muda depois do toque de confirmação |
| `/ping www.example.com` | ping do endereço por todos os links |
| `/rota www.example.com` | o caminho até o endereço pelo link que você escolher |
| `/cancelar`, `/ajuda` | |

Um destino entra ou sai de **todos os links de uma vez**, senão a comparação entre eles perde o sentido. O que sai é desativado, não apagado: se voltar com o mesmo nome, o histórico volta junto.

**O seu `noc.yaml` não é alterado.** As mudanças do bot ficam em `bot/destinos.json` e somam-se a ele. Leve essa pasta junto na [cópia de segurança](copias-e-atualizacao.md). Para desfazer tudo o que foi feito pelo bot, apague `bot/destinos.json`: em segundos o NOC volta à lista do `noc.yaml`. Com `comandos: false`, valem só os destinos do `noc.yaml`.

O bot não mede a [rota diária](metodologia.md) do destino que ele acrescenta, nem escolhe grupo. Para isso, escreva o destino no `noc.yaml`.

## Limites

- Só endereço da internet, em IPv4. Aparelho da sua rede vai no `noc.yaml`.
- Até 12 testes por minuto pelo bot e 6 pelo painel. Um teste por vez em cada link.
- Se o link estiver no meio do teste de velocidade ou de rotas, ele avisa e não mede: um estragaria o outro.
- Até 100 destinos acrescentados pelo bot, e nunca menos de um na lista.
- Pedido feito há mais de 5 minutos, com o bot desligado, é ignorado.
- No Docker Desktop (Windows e Mac) a rota mostra só o destino, não o caminho.
- Um mesmo bot não pode ser lido por dois programas. Se o seu já responde a outra coisa, crie um só para o NOC.

## Segurança

- **Quem não está na lista não recebe resposta nenhuma,** nem a de que o bot existe. Grupo também não: só conversa particular, porque num grupo todos veriam as respostas.
- **Se tomarem a sua conta do Telegram,** o que dá para fazer é ver, pôr e tirar destinos e mandar testes. Nada mais: o bot não conhece a senha do Zabbix, nem a do banco. Ligue a verificação em duas etapas no Telegram.
- O bot fala com a internet e não tem senha do Zabbix. O contêiner `aplicador` tem a senha e não tem internet. Entre os dois há só um arquivo com nomes e endereços, conferido de novo por quem lê.
- **O teste não serve para vasculhar a sua rede.** Endereço interno é recusado, e nome da internet que aponta para dentro também: quem é conferido é o IP, e é ele que vai para o ping.
- As respostas do bot mostram o IP dos roteadores do caminho, inclusive os da sua operadora. As do painel, não.
- A fila de testes só é alcançada pelos contêineres do NOC, com uma chave sorteada na instalação (`NOC_CHAVE_CONSULTAS`).

**Sobre `na_tela: true`.** O painel não tem senha. Com isto ligado, qualquer pessoa que o abra manda a sua internet testar endereços, dentro do limite acima. Use se só você ou a sua equipe abrem o painel. Se ele estiver na internet, deixe desligado ou ponha [uma senha na frente](seguranca.md#abrir-o-painel).

## Se não funcionar

**O bot não responde.** `docker compose logs bot`. "Não atendi o usuário" é falta do número em `TELEGRAM_QUEM_PODE`; "outro programa já está lendo" é o mesmo token em uso em outro lugar.

**"O pedido ficou gravado, mas ainda não foi aplicado".** `docker compose logs aplicador`. Ele tenta de novo sozinho.

**"O coletor deste link não respondeu a tempo".** `docker compose logs coletor-ID` e `docker compose logs consultas`.
