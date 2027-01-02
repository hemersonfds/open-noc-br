# Instalação

## Do que precisa

- **Um Linux** com Docker e Compose 2.23.1 ou mais novo, ligado por cabo. Pode ser um mini PC, uma máquina virtual ou um servidor. Windows e Mac servem para experimentar.
- **Memória:** com 2 links, os contêineres usaram cerca de 500 MB; cada link soma uns 65 MB. Reserve 2 GB.
- **Disco:** 20 GB dão folga. SSD ajuda bastante na primeira subida.
- **Processador** x86 ou ARM de 64 bits. Em ARM, o programa e os testes automáticos rodaram por emulação; numa placa de verdade ainda não.
- **Com mais de um link, um roteador ou firewall que consiga mandar cada endereço por um deles** (OPNsense, pfSense, MikroTik, OpenWrt, Linux). Roteador de operadora em geral não faz isso.

## Passo a passo

1. Baixe o projeto e entre na pasta.

2. Crie a configuração e as senhas:

   ```
   docker compose run --rm --build preparar
   ```

3. Edite o `noc.yaml`. O mínimo: `origem` (sua cidade, ou a mais perto entre as de `noc/lugares.json`) e a lista `links`. O `id` do link é para sempre: é ele que liga o histórico ao link. Nome e cor podem mudar. Tem um link só? Apague o bloco do segundo: o painel tira as comparações entre links e mostra o histórico do seu.

   O teste de velocidade nasce desligado. Para ligar, leia [velocidade.md](velocidade.md): são dois minutos e uma decisão sua.

4. Decida a saída de cada link seguindo [saida-por-link.md](saida-por-link.md). Para só experimentar, deixe `comum`.

5. Aplique:

   ```
   docker compose run --rm preparar
   ```

   Se algo no arquivo estiver errado, ele diz o quê e não muda nada.

6. Suba:

   ```
   docker compose up -d --build
   ```

7. Acompanhe a configuração do Zabbix, que termina com "Zabbix pronto":

   ```
   docker compose logs -f provisionar
   ```

8. Abra http://localhost:8080. Ping aparece em um ou dois minutos, a primeira velocidade em uns três, as rotas em uns cinco.

Instalou num servidor sem tela? Abra um túnel a partir do seu computador e use os mesmos endereços:

```
ssh -L 8080:localhost:8080 -L 8081:localhost:8081 usuario@servidor
```

## Mudar depois

Edite o `noc.yaml` e repita os passos 5 e 6. Pode repetir quantas vezes quiser: só muda o que está diferente.

Reiniciar os contêineres (`docker compose restart`) não substitui esses passos. Enquanto a mudança não for aplicada, o painel mostra um aviso no alto com os dois comandos.

Link ou destino que sai do arquivo é **desativado** no Zabbix, não apagado. O histórico fica, e volta a valer se você puser o mesmo `id` de volta. Para apagar de vez, use a tela do Zabbix.

Os modelos `NOC - Link de internet` e `NOC - Destino do ping` pertencem ao projeto: mudança feita neles pela tela é desfeita na próxima vez. Para monitorar outras coisas, crie seus próprios hosts e modelos; eles não são tocados e os alertas deles aparecem no painel. O painel não mostra endereços IP.

## Avisos no Telegram (opcional)

1. No Telegram, fale com o `@BotFather`, crie um bot e guarde o token. Mande uma mensagem ao bot e abra `https://api.telegram.org/botTOKEN/getUpdates` no navegador, com o seu token no lugar de `TOKEN`: o número da conversa está em `"chat":{"id":`. O de grupo começa com `-`.
2. No `.env`, preencha `TELEGRAM_TOKEN` e `TELEGRAM_CHAT`.
3. No `noc.yaml`, ponha `ligado: true` em `telegram`. `gravidade_minima` vai de 0 a 5; 3 é "média".
4. Repita os passos 5 e 6.
5. Para testar sem esperar um problema: na tela do Zabbix, *Alerts, Media types*, linha *Telegram*, *Test*.

**Resumo da velocidade.** Em `telegram`, no `noc.yaml`, `resumo_velocidade: ["08:00", "20:00"]` manda a velocidade de cada link nessas horas; `"sempre"` manda depois de cada rodada de testes. Precisa do teste de velocidade ligado. Para ver uma agora:

```
docker compose exec resumo python -m noc.resumo --uma-vez
```

Só com o Telegram ligado o servidor do Zabbix ganha acesso à internet.

**Comandos.** O mesmo bot pode acrescentar e tirar destinos e testar um endereço por cada link: [bot.md](bot.md). Descubra o número da conversa (passo 1) antes de ligá-los, porque depois disso é o NOC que lê as mensagens e o `getUpdates` do navegador para de funcionar.

## Desinstalar

`docker compose down` para tudo e guarda os dados. `docker compose down -v` apaga também o banco e todo o histórico, sem volta.
