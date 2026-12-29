# Módulos opcionais: roteador, rede local, servidores e energia

Tudo aqui nasce desligado. Um módulo só existe depois que você escreve o bloco dele no `noc.yaml`: antes disso não há nada dele no Zabbix nem na tela. Use só os que servem para você.

![A rede local com dados de demonstração](../imagens/rede.png)

| Bloco no `noc.yaml` | O que aparece | O que você precisa ter |
|---|---|---|
| `roteador` | tráfego e volume de cada link, processador, memória, portas e erros | um roteador com SNMP |
| `aparelhos` | o mapa da rede, com o ping de cada aparelho e ponto de Wi-Fi | aparelhos que respondem a ping |
| `proxmox` | servidores, máquinas e armazenamento | Proxmox VE |
| `nobreak` | bateria, autonomia, carga e falta de energia | um nobreak ligado ao [NUT](https://networkupstools.org/) |
| `home_assistant` | os sensores que você escolher | Home Assistant |

Depois de mudar o `noc.yaml`, os mesmos dois passos de sempre:

```
docker compose run --rm preparar
docker compose up -d
```

O primeiro acrescenta ao `.env` a linha do segredo que o módulo pede e avisa se ela está vazia. Preencha antes do segundo. Evite `$`, `#`, espaços e aspas nesses segredos.

Para desligar um módulo, apague o bloco dele e repita os dois passos, com `--remove-orphans` no segundo. Ele sai da tela e fica desativado no Zabbix, com o histórico guardado.

Os endereços abaixo são exemplos. Troque pelos seus.

## Roteador: tráfego, volume e saúde

```yaml
roteador:
  nome: Roteador
  endereco: 192.0.2.1
  portas:
    - {placa: igb0, link: fibra}
    - {placa: igb1, link: reserva}
    - {nome: Rede local, placa: igb2}
```

- `placa` é o nome que o roteador dá à porta. Tem de ser igual, com maiúsculas e tudo.
- `link` é o `id` de um dos seus links. É o que liga a porta ao quadro de tráfego: o que entra por ela conta como download.
- No `.env`: `SNMP_COMUNIDADE=` a palavra que você escolheu no roteador.

**No roteador,** ligue o SNMP versão 2c, só leitura, só para a rede de dentro, com uma comunidade que não seja `public`:

- **pfSense:** Services > SNMP. Marque também o módulo `PF`, para ver as conexões abertas.
- **OPNsense:** instale o plugin `os-net-snmp`, saia e entre de novo na tela, e configure em Services > Net-SNMP. Não use junto com o `bsnmpd`: os dois disputam a mesma porta.
- **MikroTik:** `/snmp community set [find name=public] name=PALAVRA addresses=192.0.2.0/24` e `/snmp set enabled=yes`.
- **OpenWrt e Linux:** pacote `snmpd`, com `rocommunity PALAVRA 192.0.2.0/24` no `snmpd.conf`.

Para ver os nomes das placas, num Linux com o pacote `snmp`:

```
snmpwalk -v2c -c PALAVRA 192.0.2.1 1.3.6.1.2.1.31.1.1.1.1
```

**O volume do mês** é a soma do que passou pela porta desde o dia 1º. Ele não é a conta da operadora: hora em que o NOC ficou desligado não entra, e o painel não inventa o que faltou. Se a medição começou no meio do mês, o quadro diz desde quando.

Conexão PPPoE costuma ter duas placas, a física e a `pppoe`. Use a `pppoe`: é a que leva só a internet.

## Aparelhos: o mapa da rede

```yaml
aparelhos:
  - {id: modem, nome: Modem da fibra, tipo: modem, endereco: 192.0.2.2, liga_em: fibra}
  - {id: switch, nome: Switch, tipo: switch, endereco: 192.0.2.3, por: 1 Gbps}
  - {id: sala, nome: Wi-Fi da sala, tipo: wifi, endereco: 192.0.2.4, liga_em: switch, por: 1 Gbps}
  - {id: quintal, nome: Wi-Fi do quintal, tipo: wifi, endereco: 192.0.2.5, liga_em: sala, sem_fio: true}
```

- `liga_em` é o `id` de quem está acima: outro aparelho, um link (é o caso do modem) ou `roteador`. Sem ele, o aparelho liga no roteador.
- `tipo`: `modem`, `switch`, `wifi`, `servidor` ou `outro`. Só muda o desenho.
- `por` é um texto curto sobre a ligação. Quem escreve é você; o NOC não mede a velocidade do cabo.
- `sem_fio: true` desenha a linha tracejada.
- Sem `endereco`, o aparelho aparece no mapa e não é vigiado.

O mapa se desenha sozinho. Quando um switch cai, o que está abaixo dele também some; chega um alerta só, o do switch.

O ping diz se o ponto de Wi-Fi está no ar e se a ligação até ele está boa. Ele não mede o sinal que chega no seu celular.

## Proxmox

```yaml
proxmox: {endereco: 192.0.2.10}
```

Crie um usuário só para isso, que só pode ler. No terminal do Proxmox:

```
pveum user add noc@pve
pveum acl modify / --users noc@pve --roles PVEAuditor
pveum user token add noc@pve noc --privsep 0
```

O último comando mostra o valor do token uma vez só. No `.env`, tudo junto:

```
PROXMOX_TOKEN=noc@pve!noc=VALOR
```

Num cluster, o endereço de um servidor basta: ele conta dos outros. Mas se for ele que cair, a leitura para.

O Zabbix não confere o certificado do Proxmox, que de fábrica é assinado por ele mesmo. Por isso, só use pela rede local.

## Nobreak

```yaml
nobreak: {endereco: 192.0.2.10, ups: ups}
```

O endereço é o do computador onde o nobreak está ligado por USB, com o NUT instalado. `ups` é o nome entre colchetes no `ups.conf`. Esse computador precisa aceitar a rede: `LISTEN 0.0.0.0 3493` no `upsd.conf` e `MODE=netserver` no `nut.conf`.

O NOC só lê. Ele não tem como desligar nem testar o nobreak, e não desliga os seus servidores quando a bateria acaba: isso é trabalho do próprio NUT.

Cada nobreak informa uma parte dos números. O que o seu não informa, não aparece.

## Home Assistant

```yaml
home_assistant:
  endereco: http://192.0.2.20:8123
  sensores:
    - {nome: Tomada do rack, entidade: sensor.rack_potencia, unidade: W}
    - {nome: Temperatura, entidade: sensor.rack_temperatura, unidade: °C}
```

No Home Assistant, abra o seu perfil, aba Segurança, e crie um token de acesso de longa duração. No `.env`: `HOME_ASSISTANT_TOKEN=`.

Esse token vale pelo usuário inteiro: quem o tiver pode mexer na casa. O Home Assistant não oferece um que só leia. Crie um usuário separado, sem ser administrador, e gere o token nele.

Só sensores de número. Quando o sensor diz `unavailable`, o painel mostra "sem leitura", e não zero.

## Quando vira alerta

| Alerta | Regra | Gravidade |
|---|---|---|
| Aparelho não responde ao ping | 2 leituras seguidas no roteador, 3 em quem liga nele e mais uma a cada degrau abaixo, para o alerta de cima chegar antes; fecha com 2 boas | Alta no roteador, média nos outros |
| Aparelho com perda de pacotes | 5 min seguidos acima do `perda_pct` do `noc.yaml` | Atenção |
| Aparelho sem leitura de ping | 10 min sem medida, em geral porque o nome dele deixou de existir | Atenção |
| Roteador não responde por SNMP | 10 min sem leitura | Atenção |
| Porta do roteador sem ligação | 3 leituras seguidas | Média |
| Processador do roteador no limite | média de 15 min acima de 90% | Atenção |
| Proxmox sem resposta | 10 min sem leitura | Média |
| Servidor do Proxmox fora do ar | 2 leituras seguidas | Alta |
| Memória do Proxmox no limite | 15 min acima de 95% | Atenção |
| Armazenamento do Proxmox quase cheio | 3 leituras acima de 90% | Atenção |
| Faltou energia | o nobreak passou para a bateria | Alta |
| Bateria do nobreak no fim | o nobreak avisou | Desastre |
| O nobreak pede bateria nova | o nobreak avisou | Atenção |
| Nobreak sem leitura | 10 min | Média |

Os sensores do Home Assistant não geram alerta: crie os seus lá mesmo.

## O que muda na segurança

Com qualquer módulo ligado, o servidor do Zabbix deixa de ficar preso na rede interna do Docker: ele precisa alcançar os seus aparelhos. Ele continua sem abrir porta nenhuma para fora.

Os segredos ficam no `.env` e, dentro do Zabbix, em macros secretas, que a tela não mostra. O SNMP versão 2c passa pela rede sem criptografia; por isso a regra é só leitura e só na rede de dentro.

O painel continua sem mostrar endereço IP, nome de placa nem entidade do Home Assistant. Mas mostra os nomes que você der, os das máquinas do Proxmox e se elas estão ligadas. Pense nisso antes de abrir o painel para alguém.

## Se não aparecer

O estado de cada módulo está em Monitoramento, no quadro "O monitor está bem?".

- **"Ainda não entregou nada":** o segredo está errado ou o aparelho não aceita este computador. No Zabbix (http://localhost:8081), em Monitoramento > Dados recentes, o item com problema mostra o motivo num ícone vermelho.
- **Falta só uma porta do roteador:** o nome em `placa` não é igual ao do roteador. Confira com o `snmpwalk` acima.
- **Conexões, memória ou processador não aparecem:** o seu roteador não informa. O resto continua valendo.
- **Nobreak:** `docker compose logs nobreak` diz o que o NUT respondeu.
