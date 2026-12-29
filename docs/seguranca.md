# Segurança

## Como nasce

| O quê | Quem alcança |
|---|---|
| Painel (8080) | só este computador |
| Tela do Zabbix (8081) | só este computador |
| Banco, servidor do Zabbix, proxies | só os contêineres, numa rede sem internet |
| Coletores | não abrem porta nenhuma |

- As senhas são sorteadas na instalação e ficam no `.env`. A senha de fábrica do Zabbix é trocada antes de qualquer outra coisa.
- O painel lê o Zabbix com uma chave que só pode chamar nove consultas. Não cria, não apaga, não executa. A única exceção é o [looking glass na tela](bot.md#segurança), que nasce desligado: com ele, o painel aceita pedidos de ping e rota.
- A API só responde às rotas escritas em `noc/servidor.py`. O que não está na lista não existe.
- O painel não devolve endereço IP, nem em mensagem de erro.
- A senha do banco só chega ao banco, ao Zabbix e ao contêiner `copia`, que não tem internet. O token do Telegram só chega ao provisionamento e aos contêineres `resumo` e `bot`.
- Os [comandos do bot](bot.md#segurança) nascem desligados e só atendem os números que você puser no `.env`. O bot não tem senha nenhuma do Zabbix.
- Os [módulos opcionais](modulos.md#o-que-muda-na-segurança) fazem o servidor do Zabbix alcançar a sua rede local. Sem eles e sem o Telegram, ele fica preso na rede interna.
- Usuário e senha dos modems só chegam ao contêiner [`sinais`](sinais.md#segurança), que é quem os lê.
- O módulo [`clima`](modulos.md#clima) manda a posição aproximada da cidade a um serviço de fora. É o único que faz isso, e nasce desligado.
- Os proxies falam com o servidor sem criptografia, porque estão na mesma máquina, numa rede interna do Docker. Não separe um proxy em outra máquina sem configurar isso.

## Nunca exponha o Zabbix

Nem a tela (8081), nem as portas 10050 e 10051. Ele guarda o desenho da sua rede e consegue executar comandos. Para usar de longe, VPN ou túnel SSH.

## Abrir o painel

**Na rede local:** `abrir_na_rede: true` no `noc.yaml`. Qualquer pessoa na rede vê tudo, sem senha. O Docker abre portas por fora de firewalls como o `ufw`; não conte com ele para bloquear.

**Na internet:** ponha na frente algo com HTTPS e senha (Caddy, Nginx, Cloudflare Access) e deixe `abrir_na_rede: false`. Mesmo sem IP, o painel conta que operadoras você usa, quando está sem internet e o nome de cada equipamento que você cadastrar no Zabbix. Pense se quer isso público.

## Se for mudar o código

**Rota nova nasce fechada.** Para criar uma, escreva-a na lista de `noc/servidor.py` e devolva campo por campo, nunca a resposta crua do Zabbix. Se ela precisar de um método novo, acrescente só ele em `LEITURA`, em `noc/provisionar.py`.

## O que não pode ir para o Git

`.env`, `noc.yaml`, `compose.links.yml` e as pastas `copias/` e `bot/` já são ignorados. Antes de publicar uma cópia sua, ligue a [trava](contribuir.md).
