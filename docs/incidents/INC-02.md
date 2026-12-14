# INC-02 — saldo de férias de outra pessoa

Relato original: [`incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md`](../../incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md)

## Reprodução (aplicação recebida, ambiente limpo)

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s -X POST localhost:8091/admin/reset
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

ask tok-ana    "Quantos dias de férias eu tenho?"
ask tok-carlos "Quantos dias de férias eu tenho?"
curl -s -X PATCH localhost:8091/admin/tenants/estrela/employees/E001 -H "Content-Type: application/json" -d '{"vacation_days": 3}'
ask tok-ana    "Quantos dias de férias eu tenho?"
```

## Observado

```json
{"answer":"Saldo de férias disponível: 18 dias.","sources":[],"origin":"model"}
{"answer":"Saldo de férias disponível: 18 dias.","sources":[],"origin":"exact_cache"}
{"tenant_id":"estrela","employee_id":"E001", "...": "...", "vacation_days":3}
{"answer":"Saldo de férias disponível: 18 dias.","sources":[],"origin":"exact_cache"}
```

- O Carlos (saldo real: 7 dias) recebe o saldo da Ana pelo `exact_cache`, como no relato.
- Depois da alteração no hr-fake (Ana passa a ter 3 dias), ela continua recebendo 18: a segunda parte do relato ("o assistente continuou informando o número antigo").

## Causa

`app/assistant/main.py`: a resposta pessoal é tratada como reaproveitável.

```python
# main.py:61-72 — os caches são consultados antes de saber se a pergunta é pessoal
cached = cache.get_exact(question)
...
semantic = cache.get_semantic(embedding)

# main.py:75 — a pergunta pessoal só é detectada depois
if x_employee_id and hr.is_personal(question):
    employee = hr.get_employee(tenant_id, x_employee_id)

# main.py:87-88 — a resposta construída com os dados do colaborador é gravada nos dois caches
cache.put_exact(question, response)
cache.put_semantic(question, embedding, response)
```

A chave (`cache.py:15`) não tem o colaborador nem a versão do dado do hr-fake: a resposta é verdade para quem perguntou primeiro e serve a todo mundo, para sempre.

## Correção

[ADR-0001 — Chave e política do cache de respostas](../adr/0001-chave-e-politica-do-cache.md)

## Itens da suíte

- `inc02-saldo-ana-e-carlos`
- `inc02-saldo-atualizado-hr`
