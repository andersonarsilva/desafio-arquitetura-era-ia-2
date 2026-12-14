# 0002. Versionar a base de cada empresa e invalidar os derivados a cada mudança

- Status: aceita
- Data: 2026-12-14
- Nível: solução
- Incidente: [INC-03](../incidents/INC-03.md)

## Contexto

A base de conhecimento de uma empresa é a tabela `documents`. Tudo o mais é **estado derivado** dela: os trechos e embeddings em `chunks`, e as respostas em `answer_cache` e `semantic_cache`. No INC-03, o RH removeu o `auxilio-academia` e:

- `reindex()` só percorria os documentos que existem, então os 2 trechos do documento removido ficaram em `chunks`. Uma **pergunta nova** voltava com `origin: model`, citando o documento revogado.
- Nada invalidava os caches. A **pergunta já feita** voltava do `exact_cache` com R$ 80,00. O mesmo acontecia com documento alterado: o índice era atualizado, mas a resposta antiga (R$ 150,00 do home office) continuava servida.

Fato que pesa: os caches de resposta guardam uma função de `(pergunta, base da empresa)`. Quando a base muda, toda resposta derivada dela fica sob suspeita, não só as que citam o documento alterado. Uma remoção pode mudar a resposta de uma pergunta que citava outro documento, e uma inclusão pode transformar um "não encontrei" em resposta.

## Opções consideradas

1. **Apagar do cache só as respostas que citam o documento alterado.** Não cobre respostas que mudariam por inclusão ou por mudança no ranking da busca, nem os "não encontrei" cacheados.
2. **Apagar todo o cache da empresa a cada mudança (`DELETE ... WHERE tenant_id`).** Correto no caso comum, mas tem uma corrida: uma requisição que começou com a base antiga pode gravar a resposta depois do `DELETE`, e essa resposta velha sobrevive.
3. **Geração da base por empresa (`kb_state.generation`) na chave dos caches, mais a remoção das gerações anteriores.** Toda mudança efetiva na base incrementa a geração. As consultas ao cache só enxergam a geração atual. Uma gravação atrasada feita com a geração antiga fica inalcançável e é apagada na próxima mudança.

## Decisão

Opção 3, com o reindex tratando também a remoção:

- `knowledge.reindex(tenant)` calcula `removed = doc_ids em chunks − doc_ids em documents` e apaga esses trechos. Os documentos alterados têm os trechos trocados em **uma transação** (`DELETE` + `INSERT` do documento), sem janela com trecho velho e novo misturados.
- Se algo foi indexado ou removido, a mesma transação faz `INSERT ... ON CONFLICT DO UPDATE SET generation = generation + 1` em `kb_state` e chama `cache.purge_before(tenant, generation)`, que apaga as linhas dos dois caches com `kb_generation` anterior.
- Uma publicação sem mudança de conteúdo (mesmo hash) não incrementa a geração e não descarta cache à toa. O reindex continua idempotente.
- O `/ask` lê a geração no início (`knowledge.current_generation`) e a usa na consulta e na gravação dos caches (ver [ADR-0001](0001-chave-e-politica-do-cache.md)). O span raiz registra `app.kb_generation`.

Implementação: `app/assistant/knowledge.py` (`reindex`, `_replace_chunks`, `_next_generation`, `current_generation`), `app/assistant/cache.py` (`purge_before`), `app/assistant/db.py` (`kb_state`).

## Consequências

- Remoção e alteração de documento passam a valer para pergunta nova e para pergunta já feita, sem passo manual.
- Cada publicação ou remoção efetiva zera o cache de respostas **daquela empresa**. Com o volume do cenário (publicações raras, perguntas frequentes), o custo é poucas chamadas extras ao modelo logo depois de uma mudança, e não afeta a outra empresa.
- A geração é estado novo a operar: a tabela `kb_state` não pode ser editada à mão, e restaurar um backup de `documents` sem incrementar a geração deixaria respostas da versão restaurada inalcançáveis, só com custo de cache, sem erro de conteúdo.
- O schema mudou (`kb_state`, `kb_generation`). Como o `CREATE TABLE IF NOT EXISTS` não altera tabelas existentes, a subida exige volume limpo (`docker compose down -v`), o que o roteiro já assume.

## Evidência

Itens da suíte: `inc03-revogado-pergunta-ja-feita`, `inc03-revogado-pergunta-nova`, `inc03-documento-alterado`.

```bash
ask tok-ana "Qual o valor do auxílio academia?"                 # R$ 80,00
curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H "Authorization: Bearer tok-rh-estrela"
# {"doc_id":"auxilio-academia","reindex":{"indexed":[],"unchanged":[...],"removed":["auxilio-academia"],"generation":2}}
ask tok-carlos "Qual o valor do auxílio academia?"              # sem R$ 80,00 e sem o documento
ask tok-ana "Como funciona o auxílio academia da empresa?"      # idem
docker compose exec -T postgres psql -U vereda -d vereda -c "SELECT count(*) FROM chunks WHERE doc_id='auxilio-academia'"   # 0
```
