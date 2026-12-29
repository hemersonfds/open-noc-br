# Programas de terceiros

O código deste projeto é [AGPL-3.0](LICENSE). O que está nesta página é de outras pessoas e continua com a licença de cada um.

Conferido na origem de cada um em 27/12/2026.

## Vão dentro deste repositório

| O quê | Versão | Licença | Onde |
|---|---|---|---|
| [Apache ECharts](https://echarts.apache.org), com ZRender e trechos do d3 | 5.6.0 | Apache-2.0 (ZRender e d3: BSD de 3 cláusulas) | `painel/echarts.min.js` |
| [world-atlas](https://github.com/topojson/world-atlas) | 2.0.2 | ISC; os contornos são do [Natural Earth](https://www.naturalearthdata.com), domínio público | `painel/mundo.json`, simplificado |

Os textos completos estão em [painel/licencas.txt](painel/licencas.txt), que o painel também mostra.

## São baixados na instalação, da origem oficial

Este repositório só aponta para eles; nenhum código deles foi copiado para cá.

| O quê | Versão | Licença |
|---|---|---|
| [Zabbix](https://www.zabbix.com) (servidor, tela e proxy, pelas [imagens oficiais](https://github.com/zabbix/zabbix-docker)) | 7.0.33 | AGPL-3.0 |
| [PostgreSQL](https://www.postgresql.org) | 17.12 | PostgreSQL License |
| Programas de cliente do PostgreSQL, para a cópia de segurança | os 17.x do Alpine 3.25 | PostgreSQL License |
| [Python](https://www.python.org) | 3.13.18 | PSF License |
| [PyYAML](https://pyyaml.org) | 6.0.3 | MIT |
| [tzdata](https://github.com/python/tzdata) | 2026.6 | Apache-2.0 |
| [Speedtest CLI](https://www.speedtest.net/apps/cli), da Ookla | 1.3.0 | proprietária; só depois do seu aceite |
| [librespeed-cli](https://github.com/librespeed/speedtest-cli), se você o escolher | 1.0.15 | LGPL-3.0 |
| [mtr](https://github.com/traviscross/mtr) | a do Alpine 3.25 | GPL-2.0 |
| [OpenSSH](https://www.openssh.com), só no contêiner que lê sinais | a do Alpine 3.25 | BSD e outras parecidas |
| [Alpine Linux](https://alpinelinux.org) | 3.25 | várias, por pacote |

Quem publicar as imagens prontas (`open-noc-br-nucleo`, `open-noc-br-coletor-...`) passa a redistribuir esses programas e assume as obrigações das licenças deles. Aqui cada um constrói a sua. A `open-noc-br-coletor-ookla` não pode ser publicada.

## Speedtest da Ookla

É proprietário e **não** está neste repositório. O computador de quem instala baixa o programa do site da Ookla, e só depois que a pessoa aceita os termos no `noc.yaml`. O uso permitido é pessoal e não comercial: [docs/velocidade.md](docs/velocidade.md). "Speedtest" e "Ookla" são marcas da Ookla, que não tem vínculo com este projeto.

## Dados do tempo

O módulo `clima`, desligado de fábrica, usa a API gratuita do [Open-Meteo](https://open-meteo.com): só para uso não comercial, com dados sob a licença [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). O crédito aparece no quadro. Nada dele está neste repositório.

## Nomes e marcas

Os nomes de serviços e empresas nos destinos de exemplo só identificam o que é testado. Nenhum logotipo é usado e não há vínculo com nenhum deles.

## Inspiração

O bloco de ping por lugar no mapa foi inspirado no [noc-cafesc.com.br](https://noc-cafesc.com.br); nenhum código veio de lá.

## De onde vem a leitura dos sinais

- **TP-Link NX620v:** `noc/nx620v.py` é adaptado do [nx620v-suite](https://github.com/londresarthur/nx620v-suite), de londresarthur, e continua sob a [GPL-3.0](licencas/GPL-3.0.txt). O cabeçalho do arquivo diz o que veio de lá e o que mudou.
- **Starlink:** o programa é nosso. Os números dos campos são os que a própria antena publica, conferidos no [go-starlink](https://github.com/b0ch3nski/go-starlink).
- **Sagemcom F@ST 3896:** o programa é nosso. O formato da resposta foi conferido no [modem-stats](https://github.com/msh100/modem-stats).

Nenhum código dos dois últimos foi copiado para cá.
