# INC-04 — o custo com IA mais que triplicou, sem nenhum erro

Relato original: [`incidents/INC-04-custo-sem-erro.md`](../../incidents/INC-04-custo-sem-erro.md)

## Reprodução (aplicação recebida, ambiente limpo)

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

curl -s -X POST localhost:8090/admin/reset
ask tok-daniela "Qual a operadora do plano de saúde?"
ask tok-daniela "As férias coletivas são descontadas do saldo?"
curl -s "localhost:8090/admin/calls?last=10"
```

## Observado

As duas respostas vêm com `origin: model`. Em `/admin/calls` (da mais recente para a mais antiga):

| task | input_tokens | cached_tokens | cost_usd | duration_ms |
|---|---|---|---|---|
| answer | 1643 | **0** | 0.0045175 | 1368 |
| embed | 12 | 0 | 0.00000024 | 31 |
| answer | 1645 | **0** | 0.0044625 | 1310 |
| embed | 9 | 0 | 0.00000018 | 31 |

São duas chamadas seguidas ao mesmo modelo, com cerca de 1.400 tokens de instruções idênticas, e `cached_tokens = 0` nas duas. O system prompt sozinho já passa do mínimo de 1.024 tokens do prompt caching do provider: a segunda chamada deveria ler esse prefixo do cache a 10% do preço.

O `app/CHANGELOG.md` explica a data do relato: em **2026-08-12** o assistente "passa a receber a data e a hora atuais **no início** das instruções do modelo". A tabela do relato muda exatamente em 12/08: o custo por chamada sobe cerca de 3,3 vezes com o mesmo volume, e a latência sobe porque cada token não cacheado custa 0,4 ms no provider.

## Causa

`app/assistant/prompt.py:66-68`:

```python
def system_prompt() -> str:
    now = datetime.now(BRT).isoformat()
    return f"Data e hora atual: {now}\n\n{MANUAL}"
```

O prompt caching do provider é por **match de prefixo**. A primeira linha do system prompt traz um timestamp com microssegundos, diferente a cada chamada. O prefixo comum entre duas chamadas fica em poucos tokens (`<|system|>\nData e hora atual: 2026-…`), bem abaixo de 1.024, e todo o manual de cerca de 1.400 tokens é cobrado cheio em toda chamada. Os caches de resposta da aplicação não mudaram, o que bate com o que o suporte verificou.

## Correção

[ADR-0003 — Estrutura do prompt para o cache do provider](../adr/0003-prompt-para-cache-do-provider.md)

## Itens da suíte

- `inc04-prefixo-cache-provider`
