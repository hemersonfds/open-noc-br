# Cópia de segurança e atualização

## A cópia de todo dia

Às 03:30 o contêiner `copia` grava o banco inteiro em `copias/`, lê o arquivo de volta para conferir e guarda as 7 últimas. A primeira sai uns dez minutos depois da instalação. Hora, quantidade e o liga-desliga ficam em `copia`, no `noc.yaml`.

Dois alertas no Zabbix (e no Telegram, se ligado) avisam: **Cópia de segurança falhou** e **Cópia de segurança atrasada**, quando passam 27 horas sem uma boa. O motivo aparece em:

```
docker compose logs copia
```

Para fazer uma agora:

```
docker compose exec copia python -m noc.copia --uma-vez
```

**Falta a sua parte: levar para fora deste computador.** Se o disco morrer, a pasta `copias/` morre junto. Copie para outro lugar:

1. a pasta `copias/`, sempre;
2. `noc.yaml`, `.env` e a pasta `bot/` (se existir), uma vez e quando mudarem. Sem o `.env` a cópia do banco perde a senha que a abre.

As cópias têm seus endereços e senhas embaralhadas: trate como segredo.

## Voltar uma cópia

Com o mesmo `.env` e o mesmo `noc.yaml` na pasta. **Isto apaga o banco atual.** Troque o nome do arquivo pelo da cópia que você quer:

```
docker compose stop zabbix-server zabbix-web painel copia
```
```
docker compose cp copias/noc-2026-12-28-0330.copia postgres:/tmp/noc.copia
```
```
docker compose exec postgres pg_restore -U zabbix -d postgres --clean --if-exists --create /tmp/noc.copia
```
```
docker compose exec postgres rm /tmp/noc.copia
```
```
docker compose up -d
```

Quando o painel voltar, faça uma cópia nova com a linha lá de cima. O banco que voltou lembra a situação de quando foi copiado, inclusive um alerta de cópia que estivesse aberto.

## Atualizar

1. Faça uma cópia agora, com a linha acima.
2. Baixe a versão nova do projeto e leia, em [o que mudou](../CHANGELOG.md), as partes "Ao atualizar" desde a sua.
3. `docker compose run --rm --build preparar`
4. `docker compose up -d --build`

As versões do Zabbix, do banco e do Python são fixas no projeto, de propósito: nada muda sem alguém ter escolhido.

- **Zabbix 7.0.x para outro 7.0.x:** troque a versão em `compose.noc.yml` e em `noc/preparar.py`, sempre juntas.
- **Zabbix para 7.2 ou mais:** o provisionamento recusa. Precisa ser adaptado e testado.
- **PostgreSQL para outra versão principal:** só trocar o número não funciona. Copie, apague o volume, suba a nova e volte a cópia.
