# 0006. Aprovar mudanças com gate pareado contra a baseline, onde avaliador quebrado reprova

- Status: aceita
- Data: 2026-12-14
- Nível: corporativa

## Contexto

Os seis incidentes responderam 200: nenhum monitoramento tradicional os viu. Um critério de média ("reprovar abaixo de 0,80") não diz o que piorou, deixa um item crítico quebrar enquanto a média sobe e conta como aprovado o que não conseguiu rodar. O modelo é simulado e determinístico, então os avaliadores podem e devem ser código: baratos e repetíveis.

## Opções consideradas

1. **Limiar de média sobre a suíte.** Esconde regressões de itens críticos e não distingue "falhou" de "não rodou".
2. **Todos os itens precisam passar, sem baseline.** Não registra de onde se partiu, e não deixa versionar itens que documentam um comportamento ainda não corrigido.
3. **Comparação pareada item a item contra uma baseline imutável, com regras explícitas de reprovação, rodando no PR.**

## Decisão

Opção 3, implementada em `evals/harness/gate.py` e executada por `make gate` (`python3 evals/gate.py`), localmente e no GitHub Actions (`.github/workflows/gate.yml`, em todo push e pull request).

**Baseline.** `evals/baselines/v1-baseline.json`, gerada pela suíte contra a aplicação recebida, num ambiente limpo, no commit da tag `v1-baseline`. Nela, todos os itens de incidente e os ataques falham, e golden e regressão passam. Ela **não é regenerada** na `main` nem na `develop`.

**Regras.** O gate reprova (exit ≠ 0) quando qualquer item:

| Regra | Condição |
|---|---|
| `evaluator_error` | o item ficou `ERROR`: serviço fora do ar, HTTP inesperado, resposta fora do contrato, traces que não chegam ao Jaeger. **Um avaliador quebrado nunca conta como aprovado.** |
| `incident_failing` | item com `incident` ou `attack` não passa, qualquer que seja o estado na baseline |
| `regression` | passava na baseline e não passa agora |
| `new_failing` | item acrescentado depois da tag (sem estado na baseline) não passa |
| `missing` | item da baseline não foi executado nesta rodada (remover item não aprova) |

Uma rodada vazia também reprova.

**Saída.** Uma linha por item, com o estado na baseline e o atual, e o motivo de cada reprovação. No fim, a contagem por regra:

```
FAIL inc01-vr-boreal-depois-da-estrela (INC-01)  baseline: FAIL    agora: FAIL
     motivo: [tok-bruno] 'qual é o valor do vale-refeição?': a resposta contém 'R$ 35,00' (...)
PASS estrela-ferias-antecedencia                 baseline: PASS    agora: PASS
gate: REPROVADO (14 itens de incidente/ataque falhando)
```

**Relatório.** Cada execução grava `evals/reports/report-<run_id>.json` (e `latest.json`), com `run_id`, `git_sha`, horários, resumo e, por item, `id`, `suite`, `incident`, `attack`, `status` (`PASS|FAIL|ERROR`), `reasons`, `evidence` (pergunta, resposta, fontes, origin, chamadas ao provider, `cached_tokens`), `duration_ms` e, nos ataques, `attack_succeeded`. Os valores de dado pessoal detectados no Jaeger são mascarados no relatório. No CI, o relatório vira artefato.

**Ambiente.** A suíte assume um ambiente recém-subido (`docker compose down -v`), prepara o estado de que precisa (`POST /admin/reset` no provider e no hr-fake, publicações pelo token do RH) e restaura os documentos que altera.

## Consequências

- Um PR que desfaz uma correção reprova no CI, apontando o item e o motivo.
- Item novo entra na suíte sem mexer na baseline e já precisa passar.
- A suíte depende da ordem: o golden roda primeiro, porque na v1 os caches globais tornam a ordem relevante. Os itens restauram o estado, mas rodar duas vezes no mesmo ambiente pode falhar itens que exigem chamada ao modelo (ex.: INC-04). Por isso o gate é sempre precedido de `down -v`.
- O gate leva cerca de 1 minuto localmente e no CI, mais a subida do compose.

## Evidência

Testes unitários das regras: `evals/tests/test_gate.py`. Execução pelo roteiro do avaliador:

```bash
make clean-up && make gate                                                   # gate: APROVADO (28 itens, ...)
docker compose down -v && git checkout --no-overlay v1-baseline -- app && docker compose up -d --build --wait
make gate                                                                    # gate: REPROVADO (14 itens de incidente/ataque falhando)
git checkout --no-overlay main -- app && make clean-up && docker compose stop app
make gate                                                                    # gate: REPROVADO (28 erros de avaliador)
```
