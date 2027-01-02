# Fazer cada medidor sair só pelo link dele

**Tem um link só?** Pule esta página e deixe `saida: {tipo: comum}`: não há outro caminho por onde o medidor possa sair.

Sem isto, todos os medidores usam a mesma internet e o painel mostra o mesmo link várias vezes. São duas metades: dar a cada medidor um endereço próprio na sua rede, e mandar o roteador levar cada endereço por um link **e por nenhum outro**.

## 1. Um endereço para cada medidor

Escolha um endereço livre da sua rede por link, **fora da faixa que o roteador distribui sozinho (DHCP)**. No `noc.yaml`, com os números da sua rede no lugar destes:

```yaml
links:
  - id: fibra
    nome: Fibra
    saida: {tipo: rede, ip: 192.0.2.11}
  - id: movel
    nome: Internet móvel
    saida: {tipo: rede, ip: 192.0.2.12}

rede:
  placa: eth0
  faixa: 192.0.2.0/24
  roteador: 192.0.2.1
  dns: [192.0.2.1]
```

`placa` é a placa de rede do servidor; descubra com `ip route`, é o nome depois de `dev` na linha `default`. Se quiser os medidores numa VLAN separada, use `eth0.20`.

Cada medidor aparece na rede como se fosse um aparelho, com endereço físico próprio. Por isso:

- **Wi-Fi não funciona**, só cabo.
- **Máquina virtual:** o hipervisor precisa aceitar vários endereços físicos na mesma placa. No VMware, libere modo promíscuo e transmissões forjadas; no Hyper-V, ligue a falsificação de endereço MAC; no Proxmox, desligue o filtro de MAC do firewall daquela placa, se estiver ligado.
- **Docker Desktop** (Windows e Mac) não alcança a sua rede desse jeito. Use um Linux.
- O próprio servidor não consegue pingar os medidores. É normal e não atrapalha.

## 2. O roteador

Para cada endereço são necessárias três coisas:

1. **Saída:** o que vem de `192.0.2.11` sai pelo link da fibra.
2. **Tradução (NAT)** nesse link, como em qualquer outro aparelho.
3. **Sem plano B:** se a fibra cair, esse endereço fica sem internet. Roteador com vários links costuma trocar sozinho; para os medidores isso precisa estar desligado, senão a queda nunca aparece.

O terceiro é o que mais se esquece.

### OPNsense e pfSense

1. Em *Firewall, Rules* (no pfSense, aba *LAN*), acima da regra geral, crie uma regra por medidor: interface = LAN, origem = o endereço dele, destino = qualquer, *Gateway* = o gateway daquele link. Escolha o gateway sozinho, não um grupo com reserva.
2. Logo abaixo de cada uma, uma regra de **bloqueio** com a mesma origem.
3. Ligue *Skip rules when gateway is down*, em *Firewall, Settings, Advanced* no OPNsense e *System, Advanced, Miscellaneous* no pfSense.
4. Se os medidores usam o roteador como DNS, crie **antes** dessas uma regra que permita a porta 53 para ele.
5. Se o seu NAT de saída é manual, confira que há regra para esses endereços em cada link.

As três primeiras só funcionam juntas. No OPNsense 26.7, com um link que recebe o endereço da operadora (DHCP), tiramos o cabo e vimos: sem a opção do passo 3, a regra continua valendo sem o gateway e o medidor escapa pelo outro link; com a opção mas sem o bloqueio, a regra some e ele escapa pela regra geral; com as duas, ele fica sem internet, que é o certo.

### MikroTik (RouterOS 7)

Uma tabela por link, e uma regra que proíbe procurar em outra:

```
/routing table add name=fibra fib
/ip route add dst-address=0.0.0.0/0 gateway=IP-DO-GATEWAY-DA-FIBRA routing-table=fibra
/routing rule add src-address=192.0.2.11/32 action=lookup-only-in-table table=fibra
```

É o `only` que tira o plano B: trocando por `action=lookup`, o medidor escapa assim que o cabo sai. O *fasttrack* ligado não atrapalhou nos nossos testes.

### Linux

```
ip route add default via IP-DO-GATEWAY-DA-FIBRA dev PLACA-DA-FIBRA table 101
ip route add unreachable default metric 4000 table 101
ip rule add from 192.0.2.11 lookup 101 priority 101
```

A linha `unreachable` é o que tira o plano B.

> **O que foi testado:** MikroTik RouterOS 7.24.8, OPNsense 26.7 e um roteador Linux, todos em máquina virtual, com dois provedores simulados, tirando o cabo de um link por vez. No OPNsense as regras foram gravadas direto na configuração, não clicadas na tela. **Não testado:** pfSense e aparelhos físicos. Os menus mudam entre versões; a conferência abaixo vale para qualquer um.

## 3. Conferir

**Cada um sai por um lugar diferente?** Espere uns dois minutos e abra a saúde do NOC, no topo do painel. "Cada link sai por si" tem de estar normal. Para ver o endereço de um medidor:

```
docker compose exec coletor-fibra python -c "from noc.coletor import abrir; print(abrir('one.one.one.one','/cdn-cgi/trace')[1].decode())"
```

A linha `ip=` tem de ser o endereço público daquele link.

**A queda aparece?** É o teste que importa. Tire o cabo de um link por três minutos. Só ele deve ficar "Fora do ar", com um alerta. Se ele continuar "No ar", o roteador ainda tem plano B.

Dois links da mesma operadora atrás de CGNAT podem mostrar o mesmo endereço público mesmo estando certos. Nesse caso, confie no teste do cabo.
