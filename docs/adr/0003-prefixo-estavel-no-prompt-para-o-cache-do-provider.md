# 0003. Manter as instruções do modelo idênticas e levar a data e a hora para depois do prefixo

- Status: aceita
- Data: 2026-12-16
- Nível: software

## Contexto

Incidente [INC-04](../incidents/INC-04.md).

O cache de prompt do provider é por prefixo: ele cobra como cache os tokens do maior prefixo comum com as chamadas dos últimos 5 minutos, a partir de 1.024 tokens, em blocos de 128 (`provider-fake/README.md`). As instruções do assistente (o manual no system prompt) têm cerca de 1.440 tokens (5.759 caracteres) e são iguais para todo mundo, ou seja, deveriam ser quase sempre lidas do cache.

Em 12/08 a data e a hora passaram a ir no início do system prompt (`Data e hora atual: <isoformat com microssegundos>`). O primeiro caractere diferente fica no começo da entrada, e o prefixo comum entre duas chamadas cai para zero. Na reprodução, duas perguntas seguidas tiveram 1.657 e 1.643 tokens de entrada e `cached_tokens` 0, o que explica o custo diário mais que triplicado com o mesmo volume.

A data e a hora continuam necessárias: o produto quer responder perguntas que dependem do dia.

## Opções consideradas

1. Tirar a data e a hora. Resolve o custo e quebra a feature.
2. Arredondar a data (só o dia). O prefixo ainda muda todo dia e no início da entrada; e prazos podem depender da hora.
3. Instruções fixas no system prompt; tudo o que muda por chamada (pergunta, empresa, data e hora, contexto) na mensagem do usuário, depois do prefixo fixo.

## Decisão

Opção 3. `system_prompt()` devolve só o manual, sempre o mesmo texto. A mensagem do usuário ganhou a linha `DATA E HORA ATUAL: <ISO 8601 com fuso de Brasília, até os segundos>` entre `EMPRESA:` e `CONTEXT:` (`app/assistant/prompt.py`).

A regra vale para qualquer mudança futura no prompt: o que é igual em toda chamada vem primeiro, o que muda vem depois.

## Consequências

- A segunda chamada ao modelo em menos de 5 minutos lê do cache o prefixo comum, que é o system prompt inteiro (1.408 tokens cobrados como cache: os cerca de 1.440 tokens do manual mais o início da mensagem do usuário, arredondados para baixo em blocos de 128).
- O modelo continua recebendo a data e a hora em toda chamada, agora na mensagem do usuário.
- Um teste de unidade falha se alguém voltar a colocar algo variável no system prompt (`tests/test_prompt.py`).
- `gen_ai.usage.cache_read.input_tokens` no span da chamada mostra no Jaeger, por chamada, se o prefixo está sendo aproveitado.

## Evidência

- Suíte: `inc04-prefixo-no-cache-do-provider` passa (última chamada `answer` com `cached_tokens` de pelo menos 1.024).
- Pela borda: depois de `curl -s -X POST localhost:8090/admin/reset`, perguntar com `tok-daniela` "Qual a operadora do plano de saúde?" e "As férias coletivas são descontadas do saldo?"; em `curl -s "localhost:8090/admin/calls?last=10"` a chamada `answer` mais recente tem `cached_tokens` 1408.
- Em development, o atributo `gen_ai.input.messages` do span `chat gpt-fake-large` mostra a linha `DATA E HORA ATUAL` na mensagem do usuário.
