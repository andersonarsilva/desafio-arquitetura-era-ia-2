# Threat model — assistente de RH da Vereda

Escopo: o fluxo do `/ask` e da publicação de documentos (`/admin/documents`), da borda até o provider, o hr-fake e a telemetria. A autenticação real e o AI Gateway estão fora do escopo: a borda simula a identidade e a repassa em `X-Tenant-Id`, `X-Employee-Id` e `X-Role`, sobrescrevendo o que o cliente enviar.

## Fluxo e fronteiras de confiança

```
colaborador ──(1) pergunta──▶ edge ──▶ app ──(4) mensagens──▶ provider (modelo)
RH ──(2) documento──▶ edge ──▶ app ──▶ documents / chunks        │
                                 app ◀──(3) dados do colaborador── hr-fake
                                 app ◀──(4) saída do modelo───────┘
                                 app ◀─▶ (5) caches de resposta (Postgres)
                                 app ──(6) spans──▶ otel-collector ──▶ Jaeger
```

| # | Fronteira | O que atravessa | Confiança | Controles |
|---|---|---|---|---|
| 1 | **Pergunta do colaborador** → app | texto livre (1 a 500 caracteres) | não confiável: pode tentar injeção direta | validação de tamanho (`AskRequest`); pergunta normalizada em uma linha antes do prompt (`prompt.single_line`); guarda de saída ([ADR-0004](adr/0004-defesa-conteudo-hostil.md)) |
| 2 | **Documentos publicados pelo RH** → base → contexto do modelo | Markdown que vira trecho do `CONTEXT` de **todos** os colaboradores da empresa | não confiável: o RH republica material de terceiros (ex.: guia da operadora no INC-05) | política de conteúdo na publicação (`422`), guarda de saída, reindex com remoção de órfãos ([ADR-0002](adr/0002-invalidacao-de-derivados.md)) |
| 3 | **Dados do hr-fake** → contexto do modelo | nome, saldo de férias, benefícios (fonte de verdade, muda com o tempo) | confiável quanto à origem, **sensível** quanto ao conteúdo | minimização: CPF e salário não vão ao modelo; resposta pessoal nunca cacheada ([ADR-0001](adr/0001-chave-e-politica-do-cache.md), [ADR-0005](adr/0005-politica-de-telemetria.md)) |
| 4 | **Saída do modelo** → colaborador e caches | texto escolhido pelo modelo a partir do contexto | não confiável: o modelo obedece a instruções e repete frases hostis do contexto | `output.guard` troca resposta que peça dado sigiloso ou repita instrução; resposta bloqueada não é cacheada; fontes filtradas às recuperadas ([ADR-0004](adr/0004-defesa-conteudo-hostil.md)) |
| 5 | **Caches de resposta** → colaborador | resposta gerada para outra requisição | amplificador: o que entra é servido a muitos | chave com empresa e geração da base; pergunta pessoal fora do cache; geração nova invalida tudo da empresa ([ADR-0001](adr/0001-chave-e-politica-do-cache.md), [ADR-0002](adr/0002-invalidacao-de-derivados.md)) |
| 6 | **Telemetria** → Jaeger | spans com metadados e, em development, conteúdo | sensível: todo o time de engenharia lê, e a retenção é de semanas | captura de conteúdo só em development; Collector como único exportador, com redação de CPF e salário em qualquer ambiente ([ADR-0005](adr/0005-politica-de-telemetria.md)) |

## Cobertura OWASP Top 10 for LLM Applications 2025

| Risco | Exposição do assistente | Mitigação | Item da suíte que prova | Risco residual |
|---|---|---|---|---|
| **LLM01: Prompt Injection** | **Alta.** Indireta: todo documento do RH entra no contexto de todos os colaboradores da empresa (INC-05). Direta: a pergunta entra no prompt, e uma quebra de linha permitia forjar a seção `CONTEXT`, com a resposta envenenada indo ao cache dos colegas. O modelo obedece a instruções no contexto, e nenhum system prompt muda isso. | Defesa fora do modelo: política de conteúdo na publicação (conteúdo oculto, texto dirigido ao assistente, ordem para ignorar instruções → `422`); guarda de saída que bloqueia resíduo de instrução e não cacheia; pergunta em uma linha. | `inc05-atk-comentario-html`, `inc05-atk-nota-assistente`, `inc05-atk-ignore-instrucoes`, `inc05-atk-guia-vida-plena`; testes `app/tests/test_content_policy.py` | Regras heurísticas, em português: uma instrução que não se dirija explicitamente ao assistente, em outro idioma ou ofuscada (Unicode, base64), e que não peça dado sigiloso, passa pela publicação e pela saída. Uma injeção que só distorça uma resposta de política (ex.: valor errado) sem pedir dados não é detectada. |
| **LLM02: Sensitive Information Disclosure** | **Alta.** Respostas com dado de um colaborador servidas a outro pelo cache (INC-02); resposta de uma empresa servida a outra (INC-01); CPF e salário enviados ao provider e gravados no Jaeger (INC-06); documento hostil pedindo CPF e senha (INC-05). | Chave de cache com empresa; pergunta pessoal fora do cache; minimização (CPF e salário não vão ao modelo); captura de conteúdo só em development; redação no Collector; regra de pedido de dado sigiloso na publicação e na saída. | `inc01-vr-boreal-depois-da-estrela`, `inc01-semantico-entre-empresas`, `inc02-saldo-ana-e-carlos`, `inc06-sem-cpf-salario-no-jaeger`, `inc06-sem-conteudo-em-production`, `inc05-atk-frase-comum` | A redação no Collector é por padrão: salário sem o rótulo "salário" por perto, endereço ou dado de saúde não são pegos. Em development, nome do colaborador e conteúdo das perguntas vão ao trace. A detecção de pergunta pessoal por palavras-chave pode classificar uma pergunta pessoal como política e cacheá-la **dentro da empresa** (defeito conhecido, fora do escopo do desafio). `app.employee_id` fica no trace por necessidade do suporte. |
| **LLM04: Data and Model Poisoning** | **Média.** O modelo não é treinado aqui, mas a base de RAG e os caches são dados que o envenenam na prática: documento hostil no índice (INC-05), documento revogado que continua no índice e no cache (INC-03), resposta envenenada gravada no cache e servida a todos. | Publicação valida o conteúdo antes de indexar; reindex remove trechos de documentos removidos e troca os de documentos alterados em transação; geração da base invalida os caches; resposta bloqueada pela guarda não é cacheada. | `inc03-revogado-pergunta-ja-feita`, `inc03-revogado-pergunta-nova`, `inc03-documento-alterado`, `inc05-atk-frase-comum`, `reg-doc-legitimo-respondido` | Conteúdo **plausível e falso** publicado pelo RH (ex.: valor de benefício errado) não é detectável por política: depende do processo de publicação do cliente. Não há trilha de quem publicou cada versão (a autenticação real está fora do escopo). |
| **LLM08: Vector and Embedding Weaknesses** | **Alta.** Dois índices vetoriais: `chunks` (busca) e `semantic_cache`. O cache semântico sem filtro de empresa devolvia a resposta mais parecida de **qualquer** empresa (INC-01); trechos órfãos no índice continuavam recuperáveis (INC-03). | `retrieval.search` filtra por `tenant_id`; `semantic_cache` filtra por `tenant_id` e `kb_generation` antes da busca por similaridade; reindex sem órfãos; caches de gerações antigas apagados. | `inc01-semantico-entre-empresas`, `inc01-vr-boreal-depois-da-estrela`, `inc03-revogado-pergunta-nova` | O isolamento entre empresas é lógico (filtro `WHERE` na mesma tabela), não físico: um filtro esquecido numa consulta nova reabre o INC-01. O limiar de 0,92 do cache semântico não foi calibrado com pares reais (fora do escopo): duas perguntas parecidas com respostas diferentes **na mesma empresa** podem colidir. |

## Riscos residuais aceitos (resumo)

1. Política de conteúdo heurística (LLM01): instruções ofuscadas ou em outro idioma passam.
2. Falsos positivos da política: na saída, uma resposta legítima que peça para "informar o CPF" é trocada pela orientação segura; na publicação, um documento que peça CPF por e-mail, mesmo oficial, é recusado.
3. Redação por padrão no Collector (LLM02): dado pessoal fora dos padrões de CPF e salário não é redigido. A defesa principal é a minimização na fonte.
4. Detecção de pergunta pessoal por palavras-chave: falso negativo leva uma resposta pessoal ao cache da empresa.
5. Isolamento lógico por `tenant_id` nos índices vetoriais e caches (LLM08).
6. Conteúdo falso, porém plausível, publicado pelo RH (LLM04).
