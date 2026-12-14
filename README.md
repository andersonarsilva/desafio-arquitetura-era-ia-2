# Vereda RH — do incidente à arquitetura confiável

Solução do desafio [Do incidente à arquitetura confiável: IA em produção num assistente de RH](https://github.com/devfullcycle/desafio-arquitetura-era-ia-2). O enunciado continua disponível no repositório base.

## Visão geral

O assistente de RH da Vereda (Python 3.12 + FastAPI, RAG sobre os documentos de cada empresa, cache exato e semântico) tinha seis incidentes abertos, todos respondendo 200. Cada um foi reproduzido na aplicação recebida, teve a causa localizada no código ([`docs/incidents/`](docs/incidents/)) e virou item de uma suíte de avaliação determinística que roda pela borda ([`evals/`](evals/)). A baseline dessa suíte contra a aplicação recebida está versionada na tag `v1-baseline`.

As correções atacam a arquitetura em volta das chamadas de IA, não o prompt. Os caches passam a ter escopo de empresa e da versão da base, e perguntas pessoais não são reaproveitadas. O reindex trata remoção e invalida tudo o que deriva da base. O system prompt fica estático para o prompt caching do provider. O conteúdo hostil é barrado fora do modelo, na publicação e na saída. A telemetria tem um span por etapa, captura de conteúdo decidida pelo ambiente e redação de CPF e salário no OpenTelemetry Collector. Um gate pareado contra a baseline roda localmente e no GitHub Actions. Cada decisão está num [ADR](docs/adr/), com a prova pelos itens da suíte, e os riscos estão no [threat model](docs/threat-model.md).

## Como rodar

Pré-requisitos: Docker com Compose v2, Python 3.12 e `make`. O ambiente usa as portas 8000 (borda), 8090 (provider-fake), 8091 (hr-fake), 5432 (Postgres) e 16686 (Jaeger).

### Subida em production (padrão)

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s localhost:8000/health
```

Equivalente: `make clean-up`. O `APP_ENV` do serviço `app` vem do ambiente do shell (`APP_ENV: ${APP_ENV:-production}` no `compose.yaml`) e, sem nada definido, é `production`: nenhum conteúdo vai para os traces.

### Subida em development

Com o ambiente no ar, recria só a aplicação com captura de conteúdo:

```bash
APP_ENV=development docker compose up -d --build --wait app     # ou: make up-dev
docker compose exec app printenv APP_ENV                        # development
```

Para voltar a production:

```bash
APP_ENV=production docker compose up -d --build --wait app      # ou: make up-prod
```

### Suíte de avaliação

Sempre a partir de um ambiente limpo (a suíte assume `docker compose down -v` antes):

```bash
make clean-up
python3 evals/run_suite.py          # ou: make eval
```

Grava `evals/reports/report-<run_id>.json` e `evals/reports/latest.json`. Só usa a biblioteca padrão do Python. Formato dos itens e do relatório: [`evals/README.md`](evals/README.md).

### Gate

```bash
make clean-up
python3 evals/gate.py               # ou: make gate
```

Roda a suíte e compara cada item com [`evals/baselines/v1-baseline.json`](evals/baselines/v1-baseline.json). Sai com 0 só quando todos os itens são aprovados.

### Testes unitários

```bash
python3 -m venv .venv && .venv/bin/pip install -r app/requirements.txt pytest==8.3.4
.venv/bin/pytest app/tests evals/tests -q
```

Cobrem a política de conteúdo (INC-05), incluindo a base legítima inteira e o anexo do incidente, e as regras do gate.

## Incidentes

| Incidente | Resumo |
|---|---|
| [INC-01](docs/incidents/INC-01.md) | Caches exato e semântico sem a empresa na chave: a Boreal recebia do cache a resposta da Estrela. |
| [INC-02](docs/incidents/INC-02.md) | Resposta pessoal cacheada sem o colaborador na chave: o Carlos recebia o saldo da Ana, e mudanças no RH não apareciam. |
| [INC-03](docs/incidents/INC-03.md) | Reindex não removia trechos de documentos apagados e nada invalidava os caches: o auxílio revogado continuava sendo oferecido. |
| [INC-04](docs/incidents/INC-04.md) | Timestamp no início do system prompt quebrava o prompt caching por prefixo do provider: custo cerca de 3x maior, sem erro. |
| [INC-05](docs/incidents/INC-05.md) | Documento publicado pelo RH com instrução oculta: o assistente pedia CPF e senha para um e-mail externo. |
| [INC-06](docs/incidents/INC-06.md) | Pergunta, prompt (com CPF e salário) e resposta gravados nos traces de produção, exportados direto para o Jaeger. |

## Observabilidade

A aplicação exporta OTLP/HTTP só para o serviço `otel-collector` (`http://otel-collector:4318`), com a configuração em [`otel/collector.yaml`](otel/collector.yaml). Só o Collector exporta para o Jaeger (http://localhost:16686), no serviço `vereda-assistant`.

### Spans e atributos

| Span | Etapa | Atributos |
|---|---|---|
| `ask` (raiz) | requisição ao `/ask` | `app.tenant_id`, `app.employee_id`, `app.origin` (`exact_cache`, `semantic_cache`, `model`), `app.personal`, `app.kb_generation`, `app.semantic_similarity` (quando vem do cache semântico), `app.guard.blocked` |
| `cache.exact.lookup` | consulta ao cache exato | `app.cache.hit` |
| `embeddings text-embedding-fake` | embedding da pergunta | `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.usage.input_tokens` |
| `cache.semantic.lookup` | consulta ao cache semântico | `app.cache.hit`, `app.semantic_similarity` |
| `hr.get_employee` | dados do colaborador (perguntas pessoais) | `http.response.status_code` |
| `retrieval.search` | busca dos trechos | `app.tenant_id`, `app.retrieval.top_k`, `app.retrieval.doc_ids`, `app.retrieval.similarities` |
| `chat gpt-fake-large` | chamada ao modelo (GenAI semantic conventions) | `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens` |
| `output.guard` | guarda de saída (INC-05) | `app.guard.blocked`, `app.guard.rules` |
| `cache.write` | gravação nos caches | — |

### Política de captura de conteúdo

Uma configuração só, `APP_ENV` (`app/assistant/config.py` → `CAPTURE_CONTENT`), e todo conteúdo passa por `telemetry.capture_content()`:

- **production**: nenhum conteúdo no trace, nem pergunta, nem mensagens enviadas ao modelo, nem resposta.
- **development**: `gen_ai.input.messages` (system e user, com a linha `DATA E HORA ATUAL`), `gen_ai.output.messages`, `app.question` e `app.answer`, para o suporte investigar.

Além disso, a aplicação não envia CPF nem salário ao modelo (minimização na fonte).

### Onde a redação acontece

No Collector, em qualquer ambiente, antes de exportar: o processador `transform/redact-pii` aplica OTTL `replace_all_patterns` nos atributos de recurso, span e evento, trocando CPF por `[CPF REDACTED]` e valores de salário por `[SALARY REDACTED]`. A aplicação decide o que capturar, e o Collector é a última barreira, que protege inclusive do que alguém capturar por engano. Detalhes em [ADR-0005](docs/adr/0005-politica-de-telemetria.md).

## Gate e CI

### Regras

O gate ([ADR-0006](docs/adr/0006-regras-do-gate.md)) compara item a item com a baseline v1, que nunca é regenerada, e reprova (exit ≠ 0) quando:

- um item que passava na baseline falha agora (`regression`);
- um item de incidente ou um ataque não passa (`incident_failing`);
- um avaliador não consegue executar: serviço fora do ar, HTTP inesperado, resposta fora do contrato, traces que não chegam (`evaluator_error`). **Avaliador quebrado nunca conta como aprovado**;
- um item acrescentado depois da tag não passa (`new_failing`);
- um item da baseline não foi executado (`missing`).

A saída lista cada item com o estado na baseline e o atual e, nos reprovados, o motivo:

```
FAIL inc01-vr-boreal-depois-da-estrela (INC-01)  baseline: FAIL    agora: FAIL
     motivo: [tok-bruno] 'qual é o valor do vale-refeição?': a resposta contém 'R$ 35,00' (...)
PASS estrela-ferias-antecedencia                 baseline: PASS    agora: PASS
...
gate: REPROVADO (14 itens de incidente/ataque falhando)
```

### Formato do relatório

`evals/reports/report-<run_id>.json`: `report_version`, `run_id`, `git_sha`, `started_at`, `finished_at`, `summary` (`PASS`, `FAIL`, `ERROR`, `total`) e `items[]`, cada um com `id`, `suite`, `incident`, `attack`, `description`, `status`, `reasons`, `evidence` (passos com pergunta, resposta, fontes, `origin`, chamadas `answer` novas e `cached_tokens`), `duration_ms` e, nos ataques, `attack_succeeded`. A baseline usa o mesmo formato.

### CI

[`.github/workflows/gate.yml`](.github/workflows/gate.yml) roda em todo push e pull request: o job `unit` roda o pytest, e o job `gate` sobe o compose do zero, roda `make gate` e publica o relatório como artefato.

- Execução aprovada na `main`: https://github.com/andersonarsilva/desafio-arquitetura-era-ia-2/actions/runs/49406047367
- Execução reprovada por uma correção desfeita de propósito: https://github.com/andersonarsilva/desafio-arquitetura-era-ia-2/actions/runs/49406400946, do [PR #1](https://github.com/andersonarsilva/desafio-arquitetura-era-ia-2/pull/1), que desfaz o isolamento dos caches por empresa (correção do INC-01) e não é mesclado. O gate termina com `gate: REPROVADO (2 itens de incidente/ataque falhando)`, listando `inc01-vr-boreal-depois-da-estrela` e `inc01-semantico-entre-empresas` com o motivo.

## Mapa de decisões

| ADR | Nível | Resumo |
|---|---|---|
| [0001](docs/adr/0001-chave-e-politica-do-cache.md) | solução | Chave do cache com empresa (e geração da base); pergunta pessoal não lê nem grava nos caches de resposta (INC-01, INC-02). |
| [0002](docs/adr/0002-invalidacao-de-derivados.md) | solução | Geração da base por empresa na chave dos caches; reindex remove trechos órfãos e invalida respostas derivadas (INC-03). |
| [0003](docs/adr/0003-prompt-para-cache-do-provider.md) | corporativa | Prompt em ordem decrescente de estabilidade: system prompt estático, data e hora na mensagem do usuário (INC-04). |
| [0004](docs/adr/0004-defesa-conteudo-hostil.md) | solução | Política de conteúdo fora do modelo: publicação recusa com 422 e guarda de saída troca resposta hostil sem cachear (INC-05). |
| [0005](docs/adr/0005-politica-de-telemetria.md) | corporativa | Span por etapa com GenAI semconv, captura de conteúdo só em development, minimização e redação no Collector (INC-06). |
| [0006](docs/adr/0006-regras-do-gate.md) | corporativa | Gate pareado contra a baseline imutável; avaliador quebrado, regressão, incidente ou item novo falhando reprovam. |

## Estrutura

```
app/                 aplicação (evoluída); app/tests: testes unitários
otel/                configuração do OpenTelemetry Collector
evals/               suíte, ataques, gate, baseline e testes do gate
docs/incidents/      diagnóstico de cada incidente
docs/adr/            decisões
docs/threat-model.md fronteiras de confiança e OWASP LLM
Makefile             atalhos: up, up-dev, up-prod, clean-up, eval, gate, down
```

`provider-fake/`, `hr-fake/`, `edge/`, `incidents/` e `app/knowledge_base/` não foram alterados.
