# INC-04: o custo com IA mais que triplicou, sem nenhum erro

Relato: [`incidents/INC-04-custo-sem-erro.md`](../../incidents/INC-04-custo-sem-erro.md)

## Reprodução (aplicação recebida, ambiente limpo)

```
curl -s -X POST localhost:8090/admin/reset
ask tok-daniela "Qual a operadora do plano de saúde?"
ask tok-daniela "As férias coletivas são descontadas do saldo?"
curl -s "localhost:8090/admin/calls?last=10"
```

## O que foi observado

As duas perguntas chegam ao modelo (`origin: model`). Em `/admin/calls`:

| Tarefa | `input_tokens` | `cached_tokens` | `cost_usd` | `duration_ms` |
|---|---|---|---|---|
| answer (2ª pergunta) | 1643 | 0 | 0.0045175 | 1368 |
| answer (1ª pergunta) | 1657 | 0 | 0.0044925 | 1314 |

As duas chamadas têm mais de 1.600 tokens de entrada, quase todos iguais (o manual de instruções do system prompt), e nenhum é lido do cache do provider. O provider só aproveita um prefixo comum de pelo menos 1.024 tokens (`provider-fake/README.md`, Prompt caching).

## Causa

O `app/CHANGELOG.md` registra em 2026-08-12, mesma data da virada de custo do relato, que a data e a hora passaram a ir "no início das instruções do modelo". Em `app/assistant/prompt.py`:

```python
def system_prompt() -> str:
    now = datetime.now(BRT).isoformat()
    return f"Data e hora atual: {now}\n\n{MANUAL}"
```

O `isoformat()` muda a cada microssegundo e fica no primeiro caractere da primeira mensagem. Como o cache do provider é por prefixo, duas chamadas nunca têm prefixo comum, e o manual inteiro é cobrado a preço cheio em toda chamada. Isso explica o salto de US$ 1,59 para US$ 5,43 por dia com o mesmo volume, e a lentidão (o provider cobra latência pelos tokens que não vêm do cache).

## Correção

ADR: [0003, estrutura do prompt para o cache do provider](../adr/0003-prefixo-estavel-no-prompt-para-o-cache-do-provider.md)

## Itens da suíte

- `inc04-prefixo-no-cache-do-provider`
