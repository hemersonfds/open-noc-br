# Sinal das conexões

O sinal costuma piorar antes de o link cair. Este módulo lê o que o modem ou a antena informa e mostra no painel, com alerta quando sai do normal.

Ele nasce desligado e **só vale para os aparelhos desta página**. Cada um tem o seu jeito de responder: um modelo parecido, ou o mesmo com o programa da operadora, pode não funcionar.

![O sinal de cada conexão e o tempo, com dados de demonstração](../imagens/sinais.png)

| `leitor` | Aparelho | O que mostra | Segredos no `.env` |
|---|---|---|---|
| `onu_realtek` | ONU de fibra com chip Realtek e telnet ligado | sinal recebido e enviado | usuário e senha |
| `sagemcom_f3896` | modem de cabo Sagemcom F@ST 3896 | recebido, enviado, SNR, canais e erros | nenhum |
| `nx620v` | modem 5G TP-Link NX620v | RSRP, RSRQ, SINR e bandas do 4G e do 5G, temperatura | senha |
| `starlink` | antena Starlink | situação, avisos, resposta, perda e céu obstruído | nenhum |
| `home_assistant` | qualquer um que o seu Home Assistant já leia | o que você ligar | o do módulo `home_assistant` |

**O que foi testado:** todos, contra programas que imitam cada aparelho. Nesta versão, ninguém rodou nenhum deles num aparelho de verdade.

## Configurar

Um item por link, no `noc.yaml`:

```yaml
sinais:
  - {link: fibra, leitor: onu_realtek, endereco: 192.0.2.2}
  - {link: reserva, leitor: starlink, endereco: 192.168.100.1}
```

`link` é o `id` de um dos seus links. Depois, os dois passos de sempre:

```
docker compose run --rm preparar
docker compose up -d
```

O primeiro acrescenta ao `.env` as linhas que faltam, com o `id` do link no nome: `SINAL_FIBRA_USUARIO=` e `SINAL_FIBRA_SENHA=`. Preencha antes do segundo. Evite `$`, `#`, espaços e aspas.

Este computador precisa alcançar o endereço do aparelho. Modem em modo bridge muitas vezes só responde por uma rota própria no roteador.

Para ver o que está acontecendo: `docker compose logs sinais`.

## Fibra: `onu_realtek`

Teste antes, à mão. Se a sua ONU responder assim, ela serve:

```
telnet 192.0.2.2
AP# diag
RTK.0> pon get transceiver rx-power
Rx Power: -20.5  dBm
```

O NOC manda só `diag`, as duas consultas de sinal e `exit`. Telnet passa a senha pela rede sem criptografia: não o deixe ligado para a internet.

## Cabo: `sagemcom_f3896`

Lê `http://ENDERECO/rest/v1/cablemodem/downstream` e `/upstream`. Abra o primeiro no navegador: se aparecer um texto com `channels`, serve. Se pedir senha, o programa da sua operadora fechou essa página e este leitor não funciona.

O recebido é a média dos canais, o SNR é o do pior canal e o enviado é o do canal mais forte. Os erros são os que o modem não conseguiu corrigir.

## 5G: `nx620v`

```yaml
  - {link: chip, leitor: nx620v, endereco: 192.0.2.4, ligar_ssh: false}
```

A senha é a da página de administração do modem. O jeito de ler este aparelho é do [nx620v-suite](https://github.com/londresarthur/nx620v-suite), de londresarthur (GPL-3.0). Se você quer mais do que o sinal, use o projeto dele.

Leia antes de ligar:

- **SSH.** A leitura é pelo SSH do modem, que vem desligado e volta a desligar quando ele reinicia. Com `ligar_ssh: true`, o NOC entra na página do modem e liga o SSH sempre que o encontrar desligado. Com `false`, ele nunca faz isso e avisa que está desligado.
- **Uma pessoa por vez.** A página do modem aceita um administrador só. O NOC entra nela apenas para ligar o SSH e sai em seguida, mas nessa hora quem estiver lá pode cair.
- **Restos.** Cada consulta ao rádio deixa dois arquivos na memória do modem. O NOC apaga os que já não estão em uso. É a única outra coisa que ele muda lá.
- **Sem conferência da chave.** O modem cria uma chave de SSH nova a cada reinício, então não há como conferir se é ele mesmo que responde. Use só pela rede de dentro.
- **Modem da operadora.** Ele pode ser dela, não seu. Veja o que o contrato permite.

## Satélite: `starlink`

O endereço da antena é sempre `192.168.100.1`. Se o seu roteador estiver no lugar do da Starlink, crie nele uma rota para esse endereço.

O NOC faz uma pergunta só, a da situação. A posição da antena e o número de série não são lidos nem guardados.

## Outros aparelhos: `home_assistant`

Se o Home Assistant já lê o seu modem, aproveite. Este leitor usa o endereço e o token do [bloco `home_assistant`](modulos.md#home-assistant):

```yaml
sinais:
  - {link: reserva, leitor: home_assistant, tipo: cabo, medidas: {rx: sensor.modem_rx, snr: sensor.modem_snr}}
```

| `tipo` | `medidas` que ele aceita |
|---|---|
| `fibra` | `rx`, `tx` (dBm) |
| `cabo` | `rx`, `tx` (dBmV), `snr` (dB), `canais`, `canais_tx`, `erros` (o total que o modem conta) |
| `movel` | `rsrp`, `rsrq`, `sinr`, `banda` para o 5G; os mesmos com `_4g` no fim para o 4G; `temperatura`, `ligado` (segundos) |

Confira a unidade: o NOC não converte.

## As cores e os alertas

| Medida | Bom | Atenção | Fora do normal | Vira alerta |
|---|---|---|---|---|
| Fibra, recebido (dBm) | -27 a -8 | -30 a -27 | o resto | abaixo de -30 ou acima de -8 |
| Fibra, enviado (dBm) | 0 a 5 | -1 a 0 e 5 a 6 | o resto | abaixo de -1 ou acima de 6 |
| Cabo, recebido (dBmV) | -10 a 10 | até 12 para cada lado | o resto | além de 12 para qualquer lado |
| Cabo, SNR (dB) | 33 ou mais | 30 a 33 | abaixo de 30 | abaixo de 30 |
| Cabo, enviado (dBmV) | 35 a 51 | 30 a 35 e 51 a 54 | o resto | abaixo de 30 ou acima de 54 |
| RSRP, 4G e 5G (dBm) | -95 ou mais | -105 a -95 | abaixo de -105 | abaixo de -115 |
| RSRQ (dB) | -10 ou mais | -15 a -10 | abaixo de -15 | não |
| SINR (dB) | 13 ou mais | 0 a 13 | abaixo de 0 | não |
| Starlink, obstruído (%) | até 1 | 1 a 5 | acima de 5 | acima de 5 |
| Starlink, perda (%) | até 1 | 1 a 5 | acima de 5 | não |

São referências de uso comum, não o contrato da sua operadora. Um sinal que sempre foi -28 e funciona bem não é defeito; um que era -20 e passou para -26 merece uma ligação, mesmo verde. Por isso o quadro mostra as últimas 24 horas.

O alerta sai depois de 3 leituras seguidas fora do limite, com gravidade média. A fibra, o cabo e o celular são lidos a cada 5 minutos; a Starlink, a cada minuto. Há mais três: antena sem conexão com o satélite (média), aviso da própria antena (atenção) e sinal sem leitura (atenção).

Para mudar os limites, edite `LIMITES` e `ALERTA_SINAL` em `noc/config.py`.

## Segurança

Usuário e senha dos aparelhos ficam no `.env` e só chegam ao contêiner `sinais`. Eles não vão para o Zabbix nem para o painel. Esse contêiner não abre porta nenhuma.
