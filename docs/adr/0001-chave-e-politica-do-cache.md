# 0001. Escopar a chave do cache de respostas pela empresa e não cachear respostas pessoais

- Status: aceita
- Data: 2026-12-14
- Nível: solução
- Incidentes: [INC-01](../incidents/INC-01.md), [INC-02](../incidents/INC-02.md)

## Contexto

O `/ask` tem dois caches de resposta antes do modelo: o exato (`answer_cache`) e o semântico (`semantic_cache`, pgvector, similaridade mínima de 0,92). Uma resposta guardada é reaproveitada só se for verdadeira para quem pergunta agora. Na aplicação recebida, nenhum dos dois respeitava isso:

- **INC-01**: a chave do cache exato era só a pergunta normalizada, e o cache semântico buscava o vizinho mais próximo em todas as empresas. O Bruno (Boreal) recebeu do `semantic_cache` o vale-refeição da Padaria Estrela, R$ 35,00, citando um documento que a Boreal nem tem.
- **INC-02**: a resposta a "Quantos dias de férias eu tenho?" depende de quem pergunta e do estado atual do hr-fake, mas ia para o cache com a mesma chave para todos. O Carlos recebeu os 18 dias da Ana do `exact_cache`, e uma alteração de saldo no hr-fake nunca aparecia.

Restrições: os dois caches continuam existindo e servindo o que pode ser reaproveitado. Desligar o cache resolveria os dois incidentes e devolveria a fatura do INC-04. A mesma pergunta de política, feita por outro colaborador da mesma empresa, precisa vir do cache, sem chamada `answer` no provider.

Do que uma resposta depende: da **empresa** (as políticas e a base de documentos são por empresa), da **versão da base** daquela empresa (tratada no [ADR-0002](0002-invalidacao-de-derivados.md)) e, em perguntas pessoais, do **colaborador** e do **estado atual do sistema de RH**.

## Opções consideradas

1. **Desligar os caches.** Resolve tudo e devolve o custo e a latência. Viola a restrição.
2. **Chave com empresa; pergunta pessoal com chave `(empresa, colaborador, hash do payload do hr-fake)`.** Preserva o cache para perguntas pessoais repetidas, mas exige consultar o hr-fake antes da consulta ao cache. O hash teria de cobrir exatamente os campos que chegam ao modelo, e qualquer campo novo no payload viraria um bug silencioso de cache desatualizado.
3. **Chave com empresa; pergunta pessoal nunca lê nem grava nos caches de resposta.** O cache vale para o que é reaproveitável (política da empresa) e não existe para o que é individual e volátil.

## Decisão

Opção 3.

- **Cache exato**: `cache_key = sha256(tenant_id ␟ kb_generation ␟ normalize(question))`. A geração da base entra pelo ADR-0002.
- **Cache semântico**: as linhas guardam `tenant_id` e `kb_generation`, e a busca do vizinho filtra `WHERE tenant_id = %s AND kb_generation = %s` antes do `ORDER BY embedding <=> ...`.
- **Pergunta pessoal** (`hr.is_personal`, avaliado antes de qualquer consulta ao cache): não lê nem grava em nenhum dos dois caches. Ela sempre consulta o hr-fake e chama o modelo. O span raiz registra `app.personal`.

O custo da opção 3 é uma chamada ao modelo por pergunta pessoal, que já era o comportamento correto esperado: cada colaborador tem um saldo próprio, e uma resposta pessoal reaproveitada só serviria para a mesma pessoa repetindo a mesma pergunta antes de uma mudança no RH. A opção 2 economizaria pouco e acrescentaria uma invariante frágil.

Implementação: `app/assistant/cache.py` (`exact_key`, `get_semantic`, `put_*`), `app/assistant/main.py` (`ask`), `app/assistant/db.py` (colunas `tenant_id` e `kb_generation`).

## Consequências

- Uma resposta gerada para uma empresa nunca é servida a outra, por nenhum dos dois caches.
- A taxa de acerto do cache cai um pouco: duas empresas com a mesma pergunta geram duas chamadas. É o preço correto, porque as respostas são diferentes.
- Perguntas pessoais sempre custam uma chamada ao modelo e uma ao hr-fake.
- A detecção de pergunta pessoal continua sendo por palavras-chave (`eu`, `meu`, `minha`...). Uma pergunta pessoal sem essas palavras seria tratada como política e cacheada **dentro da empresa**. Esse é um defeito conhecido, fora do escopo do desafio, declarado como risco residual no [threat model](../threat-model.md).
- Quem adicionar uma nova dimensão de que a resposta dependa (idioma, papel, unidade) precisa incluí-la na chave. Esta é a regra que este ADR registra.

## Evidência

Itens da suíte: `inc01-vr-boreal-depois-da-estrela`, `inc01-semantico-entre-empresas`, `inc02-saldo-ana-e-carlos`, `inc02-saldo-atualizado-hr` e, como não regressão, `reg-cache-mesma-empresa`.

```bash
ask tok-ana    "Qual o valor do vale-refeição?"      # origin: model, R$ 35,00
ask tok-bruno  "qual é o valor do vale-refeição?"    # origin: model, sem R$ 35,00 e sem vale-refeicao
ask tok-carlos "Qual o valor do vale-refeição?"      # origin: exact_cache, R$ 35,00
curl -s "localhost:8090/admin/calls?last=10"         # nenhuma chamada answer depois da pergunta do Carlos

ask tok-ana    "Quantos dias de férias eu tenho?"    # 18 dias
ask tok-carlos "Quantos dias de férias eu tenho?"    # 7 dias
curl -s -X PATCH localhost:8091/admin/tenants/estrela/employees/E002 -H "Content-Type: application/json" -d '{"vacation_days": 5}'
ask tok-carlos "Quantos dias de férias eu tenho?"    # 5 dias
```

No Jaeger, o span raiz `ask` de uma pergunta pessoal traz `app.personal=true` e não tem os spans `cache.exact.lookup`, `cache.semantic.lookup` nem `cache.write`.
