# Quando algo não funciona

Comece pela saúde do NOC, no topo do painel: ela diz qual parte parou. Depois:

```
docker compose ps -a
```
```
docker compose logs --tail 50 provisionar
```

**"rode antes: docker compose run --rm preparar"**
Falta o `.env`. Rode a linha.

**O painel abre, mas tudo está "sem leitura"**
Na primeira vez, espere cinco minutos. Se continuar, olhe o `provisionar`: ele tem de terminar em "Zabbix pronto". Depois, `docker compose logs --tail 50 proxy-ID`, com o `id` do link.

**O coletor diz "esperando o proxy terminar de subir"**
Na primeira subida o proxy cria o próprio banco, comando por comando. Em disco lento já vimos levar quatro minutos. Só acontece uma vez.

**"o Zabbix não aceitou a senha do .env nem a de fábrica"**
A senha do `Admin` foi trocada na tela. Ponha a nova em `ZABBIX_ADMIN_SENHA` e rode `docker compose up -d`. Se você apagou o `.env` e ficou com o banco antigo, a senha certa era a do arquivo apagado.

**"Cada link sai por si" em alerta**
Dois medidores usam a mesma internet. Veja [saida-por-link.md](saida-por-link.md).

**Com `tipo: rede`, o link fica "Fora do ar" e a internet está boa**
Quase sempre é a rede, não o NOC: endereço em uso por outro aparelho, `placa` errada, máquina virtual bloqueando endereço físico novo, ou regra faltando no roteador. Teste:

```
docker compose exec proxy-ID fping -4 -c 3 IP-DO-ROTEADOR 1.1.1.1
```

Se o roteador não responde, o problema está antes dele. Se só `1.1.1.1` não responde, é regra ou NAT.

**"Pool overlaps" ou "network ... is already using parent interface"**
Outra rede do Docker já usa essa faixa ou essa placa. `docker network ls` mostra quais.

**Um site aparece "sem ping", mas abre no navegador**
Muitos sites não respondem a ping. Tire-o de `destinos` ou use outro endereço dele.

**As rotas não aparecem**
No Docker Desktop é assim mesmo: ele esconde o caminho, e o coletor prefere não enviar nada. Num Linux, veja `docker compose logs coletor-ID`; se menos de 40% dos destinos responderem, ele também não envia.

**A velocidade não aparece**
Ela nasce desligada até você decidir sobre os termos da Ookla. Veja [velocidade.md](velocidade.md).

Se você já mudou `aceito_os_termos_da_ookla` para `true` e só reiniciou os contêineres, ainda falta aplicar. O programa do teste é instalado quando a imagem do coletor é construída, e reiniciar não reconstrói:

```
docker compose run --rm preparar
docker compose up -d --build
```

O primeiro teste começa cerca de um minuto e meio depois. Se ainda assim não vier, veja `docker compose logs coletor-ID`.

**A velocidade está muito abaixo do que o navegador mostra**
Com LibreSpeed, o servidor do teste está longe. Com a Ookla, veja se a placa de rede ou o processador do servidor dão conta do link.

**"Ping sem leitura: o nome do destino pode ter deixado de existir"**
O endereço em `destinos` não resolve mais. Troque por outro no `noc.yaml`, ou tire e ponha de novo [pelo bot](bot.md) se foi por lá que ele entrou. Se acontecer com todos, o problema é o DNS que os medidores usam.

**A porta 8080 já está em uso**
Troque `porta` em `painel` no `noc.yaml` e rode `preparar` e `up -d`. A da demonstração muda com `DEMO_PORTA=9000` no ambiente.

**Reiniciei um proxy na mão e o coletor dele parou**
Os dois dividem a rede. O coletor percebe e reinicia sozinho em até cinco minutos; para não esperar, `docker compose restart proxy-ID coletor-ID`.

**"compose.links.yml: no such file"**
O arquivo gerado foi apagado, mas o `.env` ainda conta com ele. Rode `docker compose -f compose.yml run --rm preparar`.
