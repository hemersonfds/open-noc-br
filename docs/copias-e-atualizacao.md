# Cópia de segurança e atualização

## O que copiar

1. `noc.yaml` e `.env`. Sem o `.env` a cópia do banco perde a senha que a abre.
2. O banco, com tudo o que o Zabbix sabe.

O resto se refaz.

## Copiar o banco

Pode ser com tudo ligado. As linhas funcionam igual no Linux e no Windows:

```
docker compose exec postgres pg_dump -U zabbix -Fc -f /tmp/noc.copia zabbix
```
```
docker compose cp postgres:/tmp/noc.copia noc.copia
```
```
docker compose exec postgres rm /tmp/noc.copia
```

Guarde o `noc.copia` fora deste computador. Ele contém seus endereços e senhas embaralhadas: trate como segredo.

## Voltar uma cópia

Com o mesmo `.env` e o mesmo `noc.yaml` na pasta. **Isto apaga o banco atual.**

```
docker compose stop zabbix-server zabbix-web painel
```
```
docker compose cp noc.copia postgres:/tmp/noc.copia
```
```
docker compose exec postgres pg_restore -U zabbix -d postgres --clean --if-exists --create /tmp/noc.copia
```
```
docker compose up -d
```

## Atualizar

1. Faça a cópia acima.
2. Baixe a versão nova do projeto.
3. `docker compose run --rm --build preparar`
4. `docker compose up -d --build`

As versões do Zabbix, do banco e do Python são fixas no projeto, de propósito: nada muda sem alguém ter escolhido.

- **Zabbix 7.0.x para outro 7.0.x:** troque a versão em `compose.noc.yml` e em `noc/preparar.py`, sempre juntas.
- **Zabbix para 7.2 ou mais:** o provisionamento recusa. Precisa ser adaptado e testado.
- **PostgreSQL para outra versão principal:** só trocar o número não funciona. Copie, apague o volume, suba a nova e volte a cópia.
