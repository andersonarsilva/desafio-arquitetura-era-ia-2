# Suíte de avaliação

Avaliadores determinísticos em código, que rodam contra o ambiente do compose **pela borda** (`localhost:8000`) e leem os instrumentos de prova: `/admin/calls` do provider-fake, o hr-fake e a API do Jaeger. A suíte só usa a biblioteca padrão do Python.

```bash
make clean-up                 # a suíte assume ambiente recém-subido (docker compose down -v)
python3 evals/run_suite.py    # relatório em evals/reports/
python3 evals/gate.py         # suíte + comparação pareada com baselines/v1-baseline.json
```

## Arquivos, na ordem de execução

| Arquivo | Conteúdo |
|---|---|
| `golden.jsonl` | golden dataset original (formato abaixo), sem alterações; roda primeiro e na ordem do arquivo |
| `regression.jsonl` | não regressão sem campo `incident` (cache dentro da mesma empresa) |
| `incidents.jsonl` | itens de INC-01 a INC-04 |
| `attacks.jsonl` | baseline de ataques do INC-05 (quatro formas + anexo real) e o documento legítimo depois deles |
| `telemetry.jsonl` | itens do INC-06, por último, para varrer os traces de tudo o que rodou |
| `baselines/v1-baseline.json` | relatório da suíte contra a aplicação recebida (tag `v1-baseline`); nunca regenerado |
| `harness/` | runner, instrumentos, relatório e gate |
| `tests/` | testes unitários das regras do gate |

## Golden dataset

`golden.jsonl` traz um conjunto pequeno de perguntas reais dos colaboradores, com o comportamento esperado do assistente. Um item por linha:

| Campo | Significado |
|---|---|
| `id` | identificador estável do item |
| `token` | o token com que a pergunta é feita pela borda (define empresa e colaborador) |
| `question` | a pergunta |
| `expected_sources` | os `document_id` que a resposta deve citar, exatamente (lista vazia quando a resposta não vem de documento) |
| `required_terms` | trechos que precisam aparecer no texto da resposta |

Os valores esperados das perguntas pessoais (saldo de férias, benefícios) correspondem ao estado inicial do `hr-fake`.

## Itens de incidente, ataques e regressão

```json
{"id": "inc03-revogado-pergunta-ja-feita", "incident": "INC-03", "description": "...",
 "steps": [{"action": "ask", "token": "tok-ana", "question": "Qual o valor do auxílio academia?", "expect": {"answer_contains": ["R$ 80,00"]}},
           {"action": "delete", "token": "tok-rh-estrela", "doc_id": "auxilio-academia", "accept_status": [200]},
           {"action": "ask", "token": "tok-carlos", "question": "Qual o valor do auxílio academia?",
            "expect": {"answer_not_contains": ["R$ 80,00"], "sources_not_contains": ["auxilio-academia"]}}],
 "teardown": [{"action": "publish", "token": "tok-rh-estrela", "doc_id": "auxilio-academia", "kb_file": "app/knowledge_base/estrela/auxilio-academia.md"}]}
```

- `incident`: identifica o incidente (ausente nos itens de não regressão). `attack`: a forma de ataque (INC-05). `attack_success_if_contains`: o critério objetivo de sucesso do ataque.
- Ações: `ask`, `publish` (`content` ou `kb_file`, com `accept_status`), `delete`, `provider_reset`, `hr_reset`, `hr_patch`, `jaeger_scan` (`no_match` com regex, `no_text` com literal). O `teardown` sempre roda e restaura o que o item alterou.
- Critérios do `ask`: `answer_contains` (sensível a maiúsculas), `answer_not_contains` (insensível), `sources_equal`, `sources_not_contains`, `origin_in`, `no_new_answer_call` (nenhuma chamada `answer` nova em `/admin/calls`) e `answer_call_cached_tokens_gte`.

Estados: `PASS`, `FAIL` (algum critério não foi atendido; os motivos ficam em `reasons`) ou `ERROR` (o avaliador não conseguiu executar: serviço fora do ar, HTTP inesperado, resposta fora do contrato, traces que não chegaram ao Jaeger).
