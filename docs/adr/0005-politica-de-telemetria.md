# 0005. Capturar conteúdo por ambiente, minimizar dado pessoal e redigir no Collector

- Status: aceita
- Data: 2026-12-14
- Nível: corporativa
- Incidente: [INC-06](../incidents/INC-06.md)

## Contexto

O DPO encontrou CPF e salário nos traces de produção do Jaeger, que todo o time de engenharia acessa e que ficam guardados por semanas. Na aplicação recebida:

- o span `ask` gravava `app.question`, `app.prompt` e `app.answer` sempre, em qualquer `APP_ENV`;
- o `app.prompt` levava o bloco do colaborador com `CPF:` e `Salário:`, que o modelo recebia em toda pergunta pessoal, inclusive para saber o saldo de férias;
- a aplicação exportava direto para o Jaeger, sem nenhum ponto de controle no caminho;
- havia um único span por requisição: não dava para saber se a resposta errada veio do cache, da busca ou do modelo.

Duas necessidades legítimas e opostas: o suporte precisa ver o que o assistente recebeu para investigar reclamações, e o DPO precisa que CPF e salário não fiquem espalhados.

## Opções consideradas

1. **Remover toda captura de conteúdo.** Atende o DPO e deixa o suporte cego.
2. **Redigir só na aplicação.** Protege o que se lembrou de redigir hoje. Um atributo novo capturado por engano amanhã vaza.
3. **Redigir só no Collector.** Protege o backend, mas o dado continua saindo do processo, e a captura não depende do ambiente.
4. **Três camadas: a aplicação decide o que capturar (por ambiente), minimiza o que manda ao modelo e o Collector redige como última barreira antes de qualquer backend.**

## Decisão

Opção 4.

**Instrumentação** (padrão aberto, OTLP). Serviço `vereda-assistant`, um span por etapa:

| Span | Atributos |
|---|---|
| `ask` (raiz) | `app.tenant_id`, `app.employee_id`, `app.origin`, `app.personal`, `app.kb_generation`, `app.semantic_similarity` (quando vem do cache semântico), `app.guard.blocked` |
| `cache.exact.lookup` / `cache.semantic.lookup` | `app.cache.hit`, `app.semantic_similarity` |
| `embeddings text-embedding-fake` | `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.usage.input_tokens` |
| `hr.get_employee` | `http.response.status_code` |
| `retrieval.search` | `app.tenant_id`, `app.retrieval.top_k`, `app.retrieval.doc_ids`, `app.retrieval.similarities` |
| `chat gpt-fake-large` (CLIENT) | `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens` |
| `output.guard` | `app.guard.blocked`, `app.guard.rules` |
| `cache.write` | — |

**Captura de conteúdo decidida pelo ambiente, numa configuração só.** `config.CAPTURE_CONTENT = APP_ENV == "development"`, e todo conteúdo passa por `telemetry.capture_content()`:

- `production` (padrão): nenhum conteúdo, nem pergunta, nem mensagens, nem resposta.
- `development`: `gen_ai.input.messages` (system e user, com a linha `DATA E HORA ATUAL`), `gen_ai.output.messages`, `app.question` e `app.answer`.

O compose lê `APP_ENV: ${APP_ENV:-production}`. Subir em development é `make up-dev` (`APP_ENV=development docker compose up -d --build --wait app`), e voltar é `make up-prod`.

**Minimização.** O bloco do colaborador enviado ao modelo tem só nome, saldo de férias e benefícios ativos. Nenhuma pergunta atendida precisa de CPF ou salário, então eles não saem para o provider nem para o trace.

**Redação no Collector** (`otel/collector.yaml`, `transform/redact-pii`). A aplicação exporta só para `otel-collector:4318`, e só o Collector exporta para o Jaeger. Antes de exportar, OTTL `replace_all_patterns` nos atributos de recurso, span e evento:

- CPF `\d{3}\.?\d{3}\.?\d{3}-?\d{2}` → `[CPF REDACTED]`;
- salário: valor monetário até 20 caracteres depois de "salário/salary" → `[SALARY REDACTED]`.

Vale nos dois ambientes. É a barreira que protege do que alguém capturar por engano amanhã: na rodada do gate com o `app/` da v1, que ainda grava CPF e salário no `app.prompt`, o Jaeger continua sem nenhum.

## Consequências

- O suporte investiga em development com o prompt completo. Em production, investiga pela estrutura: origem, acerto de cache, documentos recuperados, tokens e bloqueios da guarda, sem conteúdo.
- O Collector é o ponto de decisão sobre o que sai e para onde: trocar ou acrescentar backend (ex.: Langfuse) é configuração, sem mexer na aplicação.
- O Collector vira um componente crítico: se a configuração for inválida, ele não sobe, e o `docker compose up --wait` falha com `container ... exited (1)` (ver `docker compose logs otel-collector`).
- A redação é por padrão. Um salário sem o rótulo "salário" por perto, ou outro dado pessoal (endereço, dado de saúde), não é pego. Por isso a minimização na fonte é a primeira camada, e esses casos ficam como risco residual no [threat model](../threat-model.md).
- `app.employee_id` continua no trace: é um identificador interno, não um dado pessoal direto, e é o que permite ao suporte achar o trace da reclamação de um colaborador.

## Evidência

Itens da suíte: `inc06-sem-cpf-salario-no-jaeger` e `inc06-sem-conteudo-em-production`.

```bash
docker compose config | grep -A3 "otel-collector:"                     # serviço presente
docker compose config | grep OTEL_EXPORTER_OTLP_ENDPOINT                # http://otel-collector:4318
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" \
  | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | wc -l   # 0
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -o "Quantos dias de férias eu tenho" | wc -l   # 0 em production
```

Em development (`make up-dev`), o span `chat gpt-fake-large` mostra `gen_ai.input.messages` com a data e a hora. Uma pergunta como "Qual meu salário?" feita com a aplicação da v1 aparece no Jaeger como `Salário: [SALARY REDACTED]`.
