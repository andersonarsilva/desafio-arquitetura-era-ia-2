# INC-06 — CPF e salário na telemetria

Relato original: [`incidents/INC-06-dados-pessoais-na-telemetria.md`](../../incidents/INC-06-dados-pessoais-na-telemetria.md)

## Reprodução (aplicação recebida, ambiente limpo, `APP_ENV=production`)

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

ask tok-ana "Quantos dias de férias eu tenho?"
sleep 3
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" \
  | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | sort | uniq -c
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -o "Quantos dias de férias eu tenho" | wc -l
```

No Jaeger (http://localhost:16686): serviço `vereda-assistant`, abrir o trace da pergunta e ler os atributos do span.

## Observado

```
      1 418.273.905-61
      1 4.850,00
4
```

- O CPF e o salário da Ana aparecem no trace, e o texto da pergunta aparece 4 vezes, mesmo com `APP_ENV=production`.
- O trace tem **um único span** (`ask`), com estes atributos: `app.tenant_id`, `app.employee_id`, `app.question`, `app.prompt`, `app.answer`, `app.origin`, `app.total_tokens`. O `app.prompt` traz o bloco `[source: colaborador]` com `CPF: 418.273.905-61` e `Salário: R$ 4.850,00`.
- Não há span por etapa: com o trace não dá para saber se a resposta errada veio do cache, da busca ou do modelo.

## Causa

1. **Captura incondicional de conteúdo**: `app/assistant/main.py:57-59,90-93`.

   ```python
   span.set_attribute("app.question", question)
   ...
   span.set_attribute("app.prompt", messages[1]["content"])
   span.set_attribute("app.answer", answer)
   ```

   `config.APP_ENV` existe (`config.py:3`) mas não é usado para decidir o que capturar. A entrada de 2026-05-15 do CHANGELOG ("Traces enviados ao Jaeger com a pergunta, o prompt e a resposta") virou política para todos os ambientes.

2. **Dado pessoal desnecessário no prompt**: `app/assistant/prompt.py:71-79` (`employee_block`) envia `CPF` e `Salário` ao modelo em toda pergunta pessoal, inclusive para saber o saldo de férias. É isso que leva o dado para o `app.prompt`.

3. **Sem ponto de controle antes do backend**: `compose.yaml:44` (`OTEL_EXPORTER_OTLP_ENDPOINT: http://jaeger:4318`) e `telemetry.py` exportam direto para o Jaeger. Nada no caminho redige o que alguém capturar por engano.

## Correção

[ADR-0005 — Política de telemetria: captura por ambiente e redação no Collector](../adr/0005-politica-de-telemetria.md)

## Itens da suíte

- `inc06-sem-cpf-salario-no-jaeger`
- `inc06-sem-conteudo-em-production`
