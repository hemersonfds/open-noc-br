# Como a medição funciona

## A ideia

Um único computador testando "a internet" só enxerga o link que o roteador escolheu para ele. Se esse link cair, o roteador troca e o teste continua verde.

Aqui há **um medidor para cada link**, e cada medidor só consegue sair pelo link dele. Se o link cai, o medidor fica sem internet, e é isso que se quer ver. Todos testam os mesmos destinos do mesmo jeito, então dá para comparar um link com outro e separar "o link está ruim" de "o site está ruim".

```
link A ── roteador ── proxy A + coletor A ┐
link B ── roteador ── proxy B + coletor B ┼── Zabbix ── API ── painel
link C ── roteador ── proxy C + coletor C ┘
```

- **Proxy:** um [proxy do Zabbix](https://www.zabbix.com/documentation/7.0/en/manual/concepts/proxy). Faz os pings e, se perder o contato com o servidor, guarda as leituras por até 72 horas e entrega depois.
- **Coletor:** faz o que o Zabbix não faz sozinho: velocidade, tempo de página, rotas. Usa a mesma rede do proxy, então sai pelo mesmo link.
- **Zabbix:** guarda tudo e decide o que é alerta. Leituras ficam 31 dias; médias por hora, 1 ano.
- **API:** lê o Zabbix com uma chave que só sabe ler e entrega à página apenas o que ela precisa.

## O que é medido

**Link no ar.** O medidor testa três endereços de referência. O link só conta como fora quando nenhum responde; perda e resposta são sempre as da melhor referência. Assim um deles com problema não vira problema do seu link. Leitura velha não vale como leitura: se a medição para, o painel mostra "sem leitura", nunca "normal".

**Ping dos destinos.** Três pacotes por minuto para cada destino, por cada link. Sites grandes respondem do ponto mais perto de você, então servem para "este serviço está bom?". Os endereços de cidades servem para "como este link chega à Europa?".

**Tempo até o primeiro byte.** Abre uma página mínima e separa onde o tempo foi gasto: achar o endereço, conectar, combinar a criptografia, esperar o servidor.

**Velocidade.** De hora em hora, cada link num minuto diferente, para um teste não atrapalhar o outro. Leia os [limites](velocidade.md).

**Rotas.** Uma vez por dia, com o `mtr`. A cidade de cada roteador vem do código no nome dele (`mia`, `lhr`, `fra`) e só é aceita se o tempo permitir: na fibra a luz anda 200 km por milissegundo, então nada responde de Londres em 20 ms de São Paulo. Trecho que não dá para afirmar aparece com `?`. Os endereços dos roteadores não são guardados.

**Por onde o link sai.** O coletor vê o próprio endereço público e guarda só um resumo embaralhado com um segredo da sua instalação. Se dois links têm o mesmo resumo, o painel avisa que estão medindo a mesma internet, que é o erro mais comum de montagem.

## A nota do link

Começa em 100 e perde pontos:

| Motivo | Pontos |
|---|---|
| Perda de 1% a 5% / de 5% a 20% / acima de 20% | 10 / 25 / 45 |
| Resposta acima de 1,5 vez o normal e mais de 20 ms acima dele | 15 |
| Resposta acima de 3 vezes o normal e mais de 60 ms acima dele | 30 |
| Download abaixo de 70% / de 40% do contratado | 15 / 30 |
| Upload abaixo de 70% / de 40% do contratado | 10 / 20 |

"Normal" é o costume do próprio link nos últimos 7 dias, não um número fixo: 600 ms é normal num satélite geoestacionário e péssimo numa fibra. A velocidade não entra na nota se o link tem `avaliar_velocidade: false` ou se o servidor do teste estava a mais de 40 ms.

## Auditoria

A página **Auditoria** compara cada link com metas fixas, em 12 horas, 24 horas ou 7 dias:

| Indicador | Meta | De onde sai |
|---|---|---|
| Cada teste de velocidade | 40% do contratado, em 95% dos testes | teste de velocidade |
| Média da velocidade | 80% do contratado | teste de velocidade |
| Resposta | até 80 ms em 95% das medições (900 ms em satélite) | ping contínuo |
| Variação da resposta | até 50 ms em 95% das medições | teste de velocidade |
| Perda de pacotes | até 2% em 95% das medições | ping contínuo |
| No ar | 99% do tempo | ping contínuo |

São as metas finais da [Resolução Anatel 574/2011](https://www.legisweb.com.br/legislacao/?id=114619), que media das 10h às 22h; por isso a página abre nesse horário. **Essa resolução foi revogada** pela [717/2019](https://informacoes.anatel.gov.br/legislacao/resolucoes/2019/1371-resolucao-717), que trocou as metas por índices calculados pela própria Anatel. As antigas ficaram aqui por serem públicas e simples de conferir.

Três diferenças para uma medição oficial: aqui há poucos testes de velocidade por dia; o ping vai até as suas referências, não até os pontos que a Anatel escolhia; e o "no ar" é do período na tela, enquanto a meta antiga era por mês. Serve para acompanhar e para conversar com a operadora, não como prova.

A velocidade aparece sem julgamento quando o link não tem plano no `noc.yaml`, tem `avaliar_velocidade: false` ou foi testado contra um servidor a mais de 40 ms. Manutenção marcada no Zabbix para o link (de uma vez só, não as que se repetem) sai da conta.

## Quando vira alerta

| Alerta | Regra | Gravidade |
|---|---|---|
| Link de internet fora do ar | 2 leituras seguidas sem nenhuma referência responder; fecha com 2 boas | Desastre |
| Medição do link parou | 10 min sem leitura | Alta |
| Sem resposta ao ping | 3 leituras seguidas sem resposta de um destino; fecha com 2 | Alta |
| Perda de pacotes no link | 5 min seguidos com 20% ou mais | Média |
| Coletor do link parou | 15 min sem sinal | Média |
| Ping sem leitura | 5 min sem medida de um destino, em geral porque o nome dele deixou de existir | Atenção |
| Perda de pacotes no ping | 5 min seguidos acima de 20% num destino | Atenção |
| Ping alto | média de 5 min acima de 400 ms num destino | Atenção |
| Cópia de segurança falhou | a última cópia do banco deu erro | Média |
| Cópia de segurança atrasada | 27 h sem uma cópia boa | Atenção |

Com o link fora, os destinos dele também somem; esses alertas ficam suspensos e chega um só, o do link. Os números 2, 20% e 400 ms estão em `alertas` no `noc.yaml`.

Os [módulos opcionais](modulos.md#quando-vira-alerta) têm os seus próprios alertas.

O painel tem ainda uma régua própria para "ping alto": 1,5 vez o normal daquele destino, e pelo menos 20 ms acima. Ela só pinta a tela; não gera alerta.
