# pr-reviewer

Revisa os PRs dos repos da `bernacamargo-labs` com o Claude e publica o resultado como um GitHub App. O bot nunca faz merge.

## Como decide

Vale a primeira linha que se aplica:

| Situação | Resultado |
|---|---|
| Achado grave | pede mudanças |
| Toca um caminho de `red.paths` ou `.github/**` | só comentário |
| O Claude marca uma categoria vermelha (segurança alta, exclusão de dados, API pública) | só comentário |
| Repo sem `.github/auto-merge-policy.yml` na branch padrão | só comentário |
| Revisão incompleta ou com dúvida séria, ou lista de arquivos incompleta | só comentário |
| Nenhum dos casos acima | aprova |

Se o repo informa `ci-workflow`, o bot só revisa depois que esse CI passa. Um commit novo derruba a aprovação anterior quando o workflow roda de novo, não no instante do push.

Um repo pode listar o que o bot pode aprovar, em `green.paths`. Com essa lista, um PR que toca qualquer outro caminho só recebe comentário. `red.paths` passa a ser opcional e, se existir, vence a lista verde:

```yaml
green:
  paths:
    - README.md
    - "docs/**/*.md"
```

Sem `green.paths`, a aprovação ignora `green` e `default: red` da política: esses campos descrevem auto-merge, não aprovação.

## Enquanto revisa

O bot reage ao PR com 👀 quando a revisão começa e tira a reação quando termina, mesmo se a revisão falhar. Se a execução for cancelada, a reação fica até a próxima revisão terminar. Uma falha ao reagir não impede a revisão.

## O texto da revisão

A primeira linha diz o resultado: `Aprovado`, `Precisa de correção`, `Nada grave`, `Nenhum achado` ou `Revisão incompleta`, com a quantidade de achados por gravidade. Depois vêm os títulos dos achados graves, um resumo de até 2 frases e, se houver, o que ficou sem verificar. O rodapé diz por que o bot não aprovou e qual commit ele leu.

## Onde ficam os achados

Um achado em linha que o diff mostra vira comentário nessa linha. Os demais ficam no texto da revisão, com link para o arquivo. Se o GitHub recusar os comentários de linha, todos vão para o texto.

O bot não resolve comentários antigos: uma revisão nova pode repetir um achado que continua no código.

## Segurança

- O Claude só tem ferramentas de leitura, presas às pastas do PR (`--restricted --safe-mode`), e não recebe token do GitHub.
- O token do App só existe nos jobs `start`, que reage ao PR, e `publish`, que valida a resposta e aplica a regra em `src/decide.py`. Nenhum dos dois roda o Claude.
- A política é lida da branch padrão, nunca do PR.
- PRs de fork são ignorados.

## Ligar em um repo

1. Instale o App no repo.
2. Cadastre os secrets `CLAUDE_CODE_OAUTH_TOKEN`, `REVIEWER_CLIENT_ID` e `REVIEWER_PRIVATE_KEY` no repo. No plano free, secrets da org não chegam a repos privados.
3. Adicione um workflow que chame `bernacamargo-labs/pr-reviewer/.github/workflows/review.yml@main`.

O App precisa só de **Pull requests: Read and write**.

## Testes

```bash
uv run --no-project --with pyyaml==6.0.2 --with pytest==8.4.2 pytest -q
```
