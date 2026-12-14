# Changelog do assistente

## 2026-12-14
- A pergunta vai ao modelo numa linha só: uma quebra de linha na pergunta permitia ao colaborador escrever a própria seção `CONTEXT` e, pelo cache, atingir colegas (LLM01, ADR-0004).
- Política de conteúdo da base de conhecimento fora do modelo: a publicação recusa com `422` e o motivo documentos com conteúdo oculto (comentário HTML), texto dirigido ao assistente, ordem para ignorar instruções ou pedido de senha, CPF ou dados sigilosos por canal externo. Na saída, uma resposta que peça dados sigilosos ao colaborador ou repita uma instrução dirigida ao assistente é trocada por uma orientação segura e não é gravada nos caches (INC-05, ADR-0004).
- A reindexação remove os trechos de documentos que deixaram de existir e troca os trechos de um documento alterado numa única transação. Toda mudança na base de uma empresa inicia uma nova geração (`kb_state`), que entra na chave dos caches: respostas derivadas da versão anterior deixam de ser servidas e são apagadas (INC-03, ADR-0002).
- A data e a hora atuais saem do início do system prompt e passam para a mensagem do colaborador (linha `DATA E HORA ATUAL`). O system prompt fica estático e volta a ser aproveitado pelo prompt caching do provider; o modelo continua recebendo data e hora em toda chamada (INC-04, ADR-0003).
- Perguntas sobre a situação do próprio colaborador não leem nem gravam nos caches de resposta: a resposta depende de quem pergunta e do estado atual do sistema de RH (INC-02, ADR-0001).
- Os caches exato e semântico passam a ter escopo de empresa: a chave do cache exato inclui o tenant e a busca no cache semântico filtra por ele. Uma resposta gerada para uma empresa nunca é servida a outra (INC-01, ADR-0001).
- Traces passam pelo OpenTelemetry Collector (serviço `otel-collector`), que redige CPF e salário antes de exportar para o Jaeger. A aplicação não exporta mais direto para o Jaeger (INC-06, ADR-0005).
- Um span por etapa do `/ask` (cache exato, embedding, cache semântico, dados do colaborador, busca, chamada ao modelo, gravação no cache); o span da chamada segue as GenAI semantic conventions (INC-06, ADR-0005).
- Conteúdo (pergunta, mensagens enviadas ao modelo e resposta) só vai para o trace com `APP_ENV=development`; em `production`, nenhum conteúdo é capturado (INC-06, ADR-0005).
- O bloco de dados do colaborador enviado ao modelo deixa de incluir CPF e salário: nenhuma pergunta atendida pelo assistente depende deles (INC-06, ADR-0005).

## 2026-08-12
- O assistente passa a receber a data e a hora atuais no início das instruções do modelo. Pedido do produto: responder perguntas que dependem do dia, como prazos de solicitação de férias.

## 2026-07-20
- Cache semântico de respostas no pgvector: perguntas parecidas reaproveitam uma resposta já gerada (similaridade mínima de 0,92). Objetivo: reduzir custo e tempo de resposta.

## 2026-07-01
- Cache exato de respostas: a mesma pergunta não chama o modelo de novo.

## 2026-06-10
- O RH de cada empresa publica e revoga documentos pelo painel (`/admin/documents`), com reindexação automática.

## 2026-05-15
- Traces enviados ao Jaeger com a pergunta, o prompt e a resposta, para facilitar o atendimento do suporte.

## 2026-05-02
- Lançamento do assistente para as duas primeiras empresas clientes: Padaria Estrela e Metalúrgica Boreal.
