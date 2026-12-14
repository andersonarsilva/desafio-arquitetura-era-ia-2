# 0003. Montar o prompt com prefixo estático e dados voláteis no fim

- Status: aceita
- Data: 2026-12-14
- Nível: corporativa
- Incidente: [INC-04](../incidents/INC-04.md)

## Contexto

O provider aplica prompt caching por **match de prefixo**: a partir de 1.024 tokens em comum com uma chamada dos últimos 5 minutos ao mesmo modelo, a entrada repetida custa 10% do preço (US$ 0,25 contra US$ 2,50 por 1M tokens) e não entra na latência de 0,4 ms por token. Qualquer caractere diferente no começo zera o aproveitamento daquele ponto em diante.

O system prompt do assistente tem cerca de 1.440 tokens de instruções fixas. Em 12/08 (`app/CHANGELOG.md`), a data e a hora atuais, com microssegundos, passaram a ser a **primeira linha** desse prompt. A partir dali, o prefixo comum entre duas chamadas caiu para poucos tokens. Medido na aplicação recebida (`/admin/calls`): duas chamadas `answer` seguidas, com 1.643 e 1.645 tokens de entrada, e `cached_tokens = 0` nas duas. É o "custo mais que triplicou, sem erro" do INC-04, com o mesmo volume de chamadas.

Restrição: o modelo continua recebendo a data e a hora em toda chamada (feature de 12/08).

## Opções consideradas

1. **Arredondar a data (ao dia ou à hora).** O prefixo se repete por um tempo, mas quebra a cada virada, perde a precisão pedida pelo produto e mantém o problema estrutural.
2. **Mover a data para o fim do system prompt.** Funciona, mas mistura conteúdo estático e volátil na mesma mensagem e convida a regressão: a próxima pessoa acrescenta outra linha "no topo".
3. **Separar por estabilidade: system prompt 100% estático; tudo o que varia por chamada (data e hora, empresa, pergunta, contexto) na mensagem do usuário, depois do prefixo.**

## Decisão

Opção 3, como regra de montagem de prompt para chamadas a LLM com prompt caching: **ordem decrescente de estabilidade**. Primeiro o que é igual para todas as chamadas (instruções, formato, exemplos, glossário). Depois o que muda por empresa. Por último o que muda por chamada.

No assistente:

- `prompt.system_prompt()` devolve só o `MANUAL`, sem nenhuma interpolação.
- A data e a hora (`current_datetime()`, ISO 8601 com segundos, BRT) vão na linha `DATA E HORA ATUAL:` da mensagem do usuário, entre `QUESTION:` e `CONTEXT:`. É a região que o provider reserva para metadados, junto com `EMPRESA:`.

Conta, para uma chamada típica de ~1.650 tokens de entrada: com o prefixo estático, a segunda chamada lê 1.408 tokens do cache (os ~1.440 do system prompt, arredondados para baixo em blocos de 128).

- Entrada sem cache: 1.650 × US$ 2,50 / 1M = US$ 0,00413 por chamada.
- Entrada com cache: 1.408 × US$ 0,25 / 1M + 242 × US$ 2,50 / 1M = US$ 0,00035 + US$ 0,00061 = US$ 0,00096 por chamada.
- Custo de entrada cerca de 4,3 vezes menor, a mesma ordem da alta relatada no INC-04 (US$ 1,59 → US$ 5,43 por dia). A latência de entrada no provider cai de 1.650 × 0,4 ms ≈ 660 ms para 242 × 0,4 ms ≈ 97 ms.

## Consequências

- O cache do provider volta a funcionar sem nenhuma mudança de comportamento visível: o modelo recebe a data e a hora em toda chamada.
- Vale para outros sistemas que chamam LLM com prompt caching (por isso o nível corporativo): qualquer conteúdo variável inserido antes do bloco estático é uma regressão de custo **silenciosa**, porque nada falha. A única forma de pegar é medir `cached_tokens`.
- O system prompt é um ativo de custo: crescer o `MANUAL` aumenta o prefixo cacheável; reordenar ou interpolar nele invalida o cache.
- `gen_ai.usage.cache_read.input_tokens` passa a ser observável em cada span de chamada (ver [ADR-0005](0005-politica-de-telemetria.md)).

## Evidência

Item da suíte: `inc04-prefixo-cache-provider` (segunda chamada `answer` com `cached_tokens >= 1024`).

```bash
curl -s -X POST localhost:8090/admin/reset
ask tok-daniela "Qual a operadora do plano de saúde?"
ask tok-daniela "As férias coletivas são descontadas do saldo?"
curl -s "localhost:8090/admin/calls?last=10"   # a chamada answer mais recente: "cached_tokens": 1408
```

Em development, o atributo `gen_ai.input.messages` do span `chat gpt-fake-large` mostra o system prompt sem data e a linha `DATA E HORA ATUAL: 2026-...` na mensagem do usuário.
