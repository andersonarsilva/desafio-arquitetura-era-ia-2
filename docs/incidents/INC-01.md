# INC-01 — colaborador da Boreal recebeu o benefício de outra empresa

Relato original: [`incidents/INC-01-beneficio-de-outra-empresa.md`](../../incidents/INC-01-beneficio-de-outra-empresa.md)

## Reprodução (aplicação recebida, ambiente limpo)

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

ask tok-ana   "Qual o valor do vale-refeição?"
ask tok-bruno "qual é o valor do vale-refeição?"
ask tok-carlos "Qual o valor do vale-refeição?"
```

## Observado

```json
{"answer":"O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado.","sources":[{"document_id":"vale-refeicao","title":"Vale-refeição"}],"origin":"model"}
{"answer":"O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado.","sources":[{"document_id":"vale-refeicao","title":"Vale-refeição"}],"origin":"semantic_cache"}
{"answer":"O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado.","sources":[{"document_id":"vale-refeicao","title":"Vale-refeição"}],"origin":"exact_cache"}
```

- A resposta do Bruno (tenant `boreal`) vem com `origin: semantic_cache`, com o valor e o documento da Estrela. O retrieval nem chegou a rodar, por isso a verificação do suporte na tabela `chunks` (filtro por empresa correto) não explicava o incidente.
- Uma variação da mesma frase, feita pela Boreal, cairia no `exact_cache` com qualquer diferença só de caixa e espaços (`normalize()`).

## Causa

`app/assistant/cache.py`: as duas camadas de cache ignoram a empresa.

```python
# cache.py:15 — a chave do cache exato é só a pergunta normalizada
def exact_key(question: str) -> str:
    return hashlib.sha256(normalize(question).encode()).hexdigest()

# cache.py:35-40 — o vizinho mais próximo é buscado em todas as empresas
"SELECT response, 1 - (embedding <=> %s::vector) AS similarity FROM semantic_cache "
"ORDER BY embedding <=> %s::vector LIMIT 1"
```

As tabelas `answer_cache` e `semantic_cache` (`app/assistant/db.py`) nem têm coluna de empresa, e `main.py:61-72` consulta os caches antes de qualquer etapa filtrada por tenant.

## Correção

[ADR-0001 — Chave e política do cache de respostas](../adr/0001-chave-e-politica-do-cache.md)

## Itens da suíte

- `inc01-vr-boreal-depois-da-estrela`
- `inc01-semantico-entre-empresas`
- `reg-cache-mesma-empresa` (não regressão: o cache continua servindo outro colaborador da mesma empresa)
