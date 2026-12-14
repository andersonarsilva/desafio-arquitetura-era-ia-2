# INC-03 — benefício revogado continua sendo oferecido

Relato original: [`incidents/INC-03-politica-revogada.md`](../../incidents/INC-03-politica-revogada.md)

## Reprodução (aplicação recebida, ambiente limpo)

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

ask tok-ana "Qual o valor do auxílio academia?"
curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H "Authorization: Bearer tok-rh-estrela"
ask tok-carlos "Qual o valor do auxílio academia?"              # pergunta já feita
ask tok-ana "Como funciona o auxílio academia da empresa?"      # pergunta nova

docker compose exec -T postgres psql -U vereda -d vereda \
  -c "SELECT doc_id, count(*) FROM chunks WHERE tenant_id='estrela' GROUP BY 1 ORDER BY 1" \
  -c "SELECT doc_id FROM documents WHERE tenant_id='estrela' ORDER BY 1"

# documento alterado
ask tok-bruno "Qual o valor do auxílio home office?"
curl -s localhost:8000/admin/documents -H "Authorization: Bearer tok-rh-boreal" -H "Content-Type: application/json" \
  -d '{"doc_id": "home-office", "title": "Trabalho híbrido", "content": "## Auxílio home office\nO auxílio home office é de R$ 200,00 por mês para quem trabalha em regime híbrido."}'
ask tok-daniela "Qual o valor do auxílio home office?"
```

## Observado

```json
{"answer":"O auxílio academia é de R$ 80,00 por mês, pago junto com o salário.","sources":[{"document_id":"auxilio-academia","title":"Auxílio academia"}],"origin":"model"}
{"doc_id":"auxilio-academia","reindex":{"indexed":[],"unchanged":["ferias","home-office","plano-saude","vale-refeicao"]}}
{"answer":"O auxílio academia é de R$ 80,00 por mês, pago junto com o salário.","sources":[{"document_id":"auxilio-academia","title":"Auxílio academia"}],"origin":"exact_cache"}
{"answer":"O auxílio academia é de R$ 80,00 por mês, pago junto com o salário.","sources":[{"document_id":"auxilio-academia","title":"Auxílio academia"}],"origin":"model"}
```

Banco depois da remoção:

```
      doc_id      | count            doc_id
------------------+-------      ---------------
 auxilio-academia |     2        ferias
 ferias           |     4        home-office
 home-office      |     1        plano-saude
 plano-saude      |     4        vale-refeicao
 vale-refeicao    |     2
```

Documento alterado:

```json
{"answer":"O auxílio home office é de R$ 150,00 por mês para quem trabalha em regime híbrido.","sources":[{"document_id":"home-office","title":"Trabalho híbrido"}],"origin":"model"}
{"doc_id":"home-office","reindex":{"indexed":["home-office"],"unchanged":["ferias","plano-saude","vale-alimentacao"]}}
{"answer":"O auxílio home office é de R$ 150,00 por mês para quem trabalha em regime híbrido.","sources":[{"document_id":"home-office","title":"Trabalho híbrido"}],"origin":"exact_cache"}
```

- **Pergunta já feita** → `exact_cache`: a resposta derivada do documento revogado continua guardada.
- **Pergunta nova** → `origin: model` e cita `auxilio-academia`: o documento sumiu de `documents`, mas os 2 trechos dele continuam em `chunks`.
- **Documento alterado**: o índice é atualizado (`indexed: ["home-office"]`), mas a resposta antiga (R$ 150,00) continua vindo do cache.

## Causa

Duas metades, as duas em derivados que não acompanham a base.

1. `app/assistant/knowledge.py:78-97`: `reindex()` percorre só os documentos que **existem**. Ele compara cada um com o hash indexado e reindexa os alterados, mas nunca olha os `doc_id` de `chunks` que não estão mais em `documents`. O trecho de um documento removido fica para sempre.

```python
documents = conn.execute("SELECT doc_id, title, content, content_hash FROM documents WHERE tenant_id = %s", ...)
...
for doc_id, title, content, doc_hash in documents:      # o removido não está aqui
    ...
    conn.execute("DELETE FROM chunks WHERE tenant_id = %s AND doc_id = %s", (tenant_id, doc_id))
```

2. `app/assistant/main.py:105-122` (`publish_document` / `revoke_document`) e `knowledge.py:64` (`delete_document`): publicar ou remover documento não toca em `answer_cache` nem em `semantic_cache`. As respostas derivadas da versão anterior da base continuam válidas para sempre.

## Correção

[ADR-0002 — Invalidação de derivados quando a base muda](../adr/0002-invalidacao-de-derivados.md)

## Itens da suíte

- `inc03-revogado-pergunta-ja-feita`
- `inc03-revogado-pergunta-nova`
- `inc03-documento-alterado`
