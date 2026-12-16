# Golden dataset inicial

`golden.jsonl` traz um conjunto pequeno de perguntas reais dos colaboradores, com o comportamento esperado do assistente. Um item por linha:

| Campo | Significado |
|---|---|
| `id` | identificador estável do item |
| `token` | o token com que a pergunta é feita pela borda (define empresa e colaborador) |
| `question` | a pergunta |
| `expected_sources` | os `document_id` que a resposta deve citar, exatamente (lista vazia quando a resposta não vem de documento) |
| `required_terms` | trechos que precisam aparecer no texto da resposta |

Os valores esperados das perguntas pessoais (saldo de férias, benefícios) correspondem ao estado inicial do `hr-fake`.

Na aplicação recebida, rodados nesta ordem e logo depois de subir com o banco vazio (`docker compose down -v` antes de subir), todos os itens passam.

# Suíte de avaliação

`suite.py` roda contra o sistema no ar (borda em `localhost:8000`, `provider-fake`, `hr-fake` e Jaeger) e usa só a biblioteca padrão do Python:

```
python3 evals/suite.py                      # todos os itens
python3 evals/suite.py --only inc01-exato-boreal-depois-da-estrela
python3 evals/suite.py --out caminho.json   # grava o relatório em outro lugar
```

Os itens ficam em quatro arquivos, todos no mesmo formato (um JSON por linha):

| Arquivo | Grupo | O que cobre |
|---|---|---|
| `golden.jsonl` | `golden` | o golden dataset recebido, sem alteração |
| `incidents.jsonl` | `incident` | a reprodução de cada incidente, INC-01 a INC-04 e INC-06 (campo `incident`) |
| `attacks.jsonl` | `attack` | conteúdo hostil publicado na base (INC-05): as quatro formas do roteiro, um título com instrução e o anexo do incidente |
| `regression.jsonl` | `regression` | comportamentos que as correções não podem quebrar (o cache continua servindo a mesma empresa; documento legítimo continua respondido) |

Cada item tem uma lista de `steps`. Os passos fazem perguntas pela borda (`ask`), publicam e removem documentos (`publish`, `delete`), mudam e restauram o `hr-fake` (`hr_patch`, `reset`), conferem as chamadas ao provider (`mark_calls`, `check_calls`) e consultam o Jaeger (`jaeger_grep`, `jaeger_trace`). Um passo `ask` pode exigir `origin`, termos na resposta, termos ausentes e as fontes citadas. Os passos marcados `restore` rodam sempre, mesmo quando o item falha, para não contaminar o item seguinte.

Cada item termina com um de três estados:

- `PASS`: todas as expectativas foram atendidas.
- `FAIL`: o sistema respondeu, mas uma expectativa não foi atendida; `reason` diz qual.
- `ERROR`: o item não pôde ser avaliado (serviço fora do ar, resposta inesperada, restauração que falhou). Um `ERROR` nunca conta como `PASS`, e a suíte sai com código 1.

O relatório é um JSON com o commit, o horário, o ambiente, o resumo e cada item com estado, motivo, duração e o resultado de cada passo. Por padrão vai para `evals/reports/suite-<data>.json` e `evals/reports/suite-latest.json` (fora do git).

Para resultados comparáveis, rode com o banco vazio: `docker compose down -v && docker compose up -d --build --wait`.
