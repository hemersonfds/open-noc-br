# Contribuir

Sugestões e correções são bem-vindas. Só pedimos que nada pessoal entre junto, nem seu nem de outra pessoa.

## Ligue a trava

Precisa do Python 3.9 ou mais novo. Uma vez por cópia do projeto:

```
git config core.hooksPath .githooks
```

A cada commit ela recusa endereço IP que não seja de documentação, endereço MAC, e-mail, senha, chave, token, foto com localização e arquivos como `.env`. Ela diz onde está, nunca o que achou.

**Seus próprios termos.** Seu domínio, seu nome, o nome dos seus servidores: ponha um por linha em `.noc-termos-proibidos.txt`, na sua pasta pessoal, fora do projeto. Se uma palavra pública contém um termo seu, como o nome da sua conta, libere só ela com um `+` na frente: `+minhaconta`. Para outro lugar, `git config noc.termos CAMINHO`.

**Seu e-mail.** Todo commit leva um e-mail para sempre, visível a qualquer um. O GitHub dá um endereço que não revela o seu, em *Settings, Emails, Keep my email addresses private*:

```
git config user.email NUMERO+CONTA@users.noreply.github.com
```

Sem isso a trava não deixa gravar.

**Falso alarme?** Se o valor é mesmo público e necessário, ponha-o em `ferramentas/trava-liberados.txt` com o motivo. Para exemplo, use as faixas de documentação: `192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`, `2001:db8::/32`, e e-mails em `example.com`.

A trava ajuda, não garante: ela não lê o texto de uma foto de tela, nem adivinha um nome que você não listou. Olhe o que está enviando.

O GitHub roda a mesma trava a cada envio, também sobre o histórico. Mas ali já é tarde: o que chegou lá foi publicado, e a senha que vazou tem de ser trocada.

## Conte o que mudou

Mudança que quem usa vai notar entra no [CHANGELOG.md](../CHANGELOG.md), no alto, com o que fazer ao atualizar.

## Testes

```
python -m pip install pyyaml tzdata
```
```
python -m unittest discover -s testes -p "testa_*.py"
```

Para mexer na página, a demonstração basta:

```
python -m noc.servidor --demo
```

## Licença do que você envia

O projeto é [AGPL-3.0](../LICENSE), e o que você enviar entra sob a mesma licença. Envie só o que é seu ou o que tem licença compatível, dizendo de onde veio.

## Regras da casa

- Tudo em português: tela, documentos e comentários.
- Leitura que falta aparece como "sem leitura", nunca como normal nem como queda.
- Nada de cor que dependa de saber qual link é: funciona com um link e com vinte.
- Rota nova na API nasce fechada: veja [seguranca.md](seguranca.md).
