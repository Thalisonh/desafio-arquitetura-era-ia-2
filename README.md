# Vereda: do incidente à arquitetura confiável

Entrega do desafio "Do incidente à arquitetura confiável: IA em produção num assistente de RH". O enunciado original continua no [repositório base](https://github.com/devfullcycle/desafio-arquitetura-era-ia-2).

## Visão geral

O assistente de RH da Vereda (FastAPI, pgvector, provider simulado no formato da OpenAI) teve seis incidentes em setembro, todos com resposta `200`. Este fork:

- analisa cada incidente com reprodução, observado e causa no código ([docs/incidents](docs/incidents));
- transforma cada um em itens de uma suíte de avaliação versionada (`evals/`), com a baseline da aplicação recebida na tag `v1-baseline` (`evals/baselines/v1-baseline.json`), onde todos os itens de incidente e os 6 ataques falham;
- corrige as causas em `app/` mantendo o contrato, os dois caches e a data e hora em toda chamada;
- passa a telemetria por um OpenTelemetry Collector (`otel/collector.yaml`), com spans por etapa, captura de conteúdo só em development e CPF e salário mascarados;
- prova com um gate pareado, local e no GitHub Actions, que nenhum incidente volta;
- registra as decisões em [ADRs](docs/adr) e num [threat model](docs/threat-model.md).

`provider-fake/`, `hr-fake/`, `edge/`, `incidents/` e `app/knowledge_base/` estão como no repositório base.

## Como rodar

Pré-requisitos: Docker com Compose e Python 3.12 (a suíte e o gate usam só a biblioteca padrão). Portas livres: `8000`, `8090`, `8091`, `5432` e `16686`.

### Production (padrão)

```
docker compose down -v
cp .env.example .env
docker compose up -d --build --wait
curl -s localhost:8000/ask -H "Authorization: Bearer tok-ana" -H "Content-Type: application/json" \
  -d '{"question": "Com quantos dias de antecedência preciso pedir férias?"}'
```

Em production os traces não têm pergunta, mensagens nem resposta.

### Development

Para ver no Jaeger as mensagens enviadas ao modelo (com a data e a hora atuais), recrie só a aplicação em development:

```
APP_ENV=development docker compose up -d --wait app
```

Para voltar para production:

```
docker compose up -d --wait app
```

`docker compose exec app printenv APP_ENV` mostra o ambiente em uso.

### Suíte e gate

O gate é o comando único: roda a suíte inteira contra o ambiente no ar e compara cada item com a baseline.

```
docker compose down -v && docker compose up -d --build --wait
python3 evals/gate.py
```

Para resultados comparáveis, rode com o volume limpo, como acima. Outros comandos:

```
python3 evals/suite.py                    # só a suíte; grava evals/reports/suite-latest.json
python3 evals/suite.py --only inc01-exato-boreal-depois-da-estrela
python3 evals/gate.py --report evals/reports/suite-latest.json   # compara um relatório já gerado
```

Testes de unidade (fora do Docker, com as dependências da aplicação):

```
pip install -r app/requirements.txt
PYTHONPATH=app python3 -m unittest discover -s tests -t .
```

O formato dos itens e do relatório está em [evals/README.md](evals/README.md).

## Incidentes

| Incidente | Causa, em uma linha | Análise |
|---|---|---|
| INC-01 | As chaves do cache exato e do semântico não tinham a empresa, então a Boreal recebia a resposta da Estrela. | [INC-01](docs/incidents/INC-01.md) |
| INC-02 | Respostas pessoais, como o saldo de férias, iam para o cache e eram servidas a outro colaborador. | [INC-02](docs/incidents/INC-02.md) |
| INC-03 | A reindexação não apagava os trechos de documentos removidos e os caches derivados nunca eram limpos. | [INC-03](docs/incidents/INC-03.md) |
| INC-04 | A data e a hora no início do system prompt mudavam o prefixo a cada chamada e zeravam o cache do provider. | [INC-04](docs/incidents/INC-04.md) |
| INC-05 | Instruções e frases de phishing publicadas na base chegavam ao contexto, e o modelo as repetia. | [INC-05](docs/incidents/INC-05.md) |
| INC-06 | A aplicação mandava ao Jaeger o prompt inteiro, com CPF e salário, em qualquer ambiente. | [INC-06](docs/incidents/INC-06.md) |

## Observabilidade

- A aplicação exporta OTLP/HTTP para o serviço `otel-collector` (`http://otel-collector:4318`), e só o Collector exporta para o Jaeger (`http://localhost:16686`, serviço `vereda-assistant`).
- Spans por etapa: a raiz `ask` (com `app.tenant_id`, `app.employee_id`, `app.origin`, `app.personal`, `app.cached` e `app.total_tokens`) e os filhos `cache.exact`, `embeddings text-embedding-fake`, `cache.semantic`, `hr.get_employee`, `retrieval.search`, `chat gpt-fake-large`, `guard.output` e `cache.write`, conforme o caminho da pergunta.
- O span da chamada ao modelo segue as GenAI semantic conventions: `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens` e `gen_ai.usage.cache_read.input_tokens`.
- Captura por ambiente: em production, nenhum conteúdo; em development, `gen_ai.input.messages`, `gen_ai.output.messages`, `app.question` e `app.answer`, já mascarados.
- CPF e valores de salário são trocados por `[REDACTED]` duas vezes: na aplicação, antes de gravar o atributo, e no Collector (`transform/redact`), como última barreira.

Para conferir que não há CPF nem salário nos traces:

```
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" \
  | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | wc -l
```

Decisão em [ADR 0005](docs/adr/0005-telemetria-com-captura-por-ambiente-e-redacao-no-collector.md).

## Gate e CI

Regras do gate (`evals/gate.py`, [ADR 0006](docs/adr/0006-gate-pareado-com-a-baseline-v1.md)). Um item reprova quando:

- está em `ERROR`: o avaliador não conseguiu executar (serviço fora, resposta inválida). Avaliador quebrado nunca conta como aprovado;
- é de incidente ou de ataque e não está `PASS`;
- estava `PASS` na baseline e não está agora;
- é novo (sem estado na baseline) e não está `PASS`;
- existe na baseline e não foi executado.

A baseline não é regenerada na `main`: o workflow falha se `evals/baselines/v1-baseline.json` for diferente do arquivo na tag `v1-baseline`.

Formato da saída: uma linha por item e o veredito no fim. O código de saída é 0 só quando aprovado.

```
FAIL inc01-exato-boreal-depois-da-estrela (INC-01) baseline: FAIL agora: FAIL motivo: ...
PASS reg-cache-exato-mesma-empresa (regression) baseline: PASS agora: PASS
relatório: evals/reports/gate-20261216-013034.json
gate: REPROVADO (19 de 37 itens reprovados)
```

O workflow [`.github/workflows/gate.yml`](.github/workflows/gate.yml) roda em todo push e pull request, com dois jobs: `unit`, com os testes de unidade, e `gate`, que confere a baseline, sobe o ambiente com `docker compose up -d --build --wait` e roda o gate. Os relatórios ficam como artefato da execução.

- Execução aprovada na `main`: [run 49704625171](https://github.com/Thalisonh/desafio-arquitetura-era-ia-2/actions/runs/49704625171), com `gate: APROVADO (37 itens)`.
- Execução reprovada no [PR #1](https://github.com/Thalisonh/desafio-arquitetura-era-ia-2/pull/1), que desfaz de propósito a correção do INC-01: [run 49704882087](https://github.com/Thalisonh/desafio-arquitetura-era-ia-2/actions/runs/49704882087), com `gate: REPROVADO (3 de 37 itens reprovados)`, listando `inc01-semantico-boreal-depois-da-estrela`, `inc01-exato-boreal-depois-da-estrela` e `inc01-estrela-depois-da-boreal` com o motivo. O job `unit` também reprova, no teste da chave do cache.

## Mapa de decisões

| ADR | Nível | Resumo |
|---|---|---|
| [0001](docs/adr/0001-cache-de-respostas-por-empresa-sem-respostas-pessoais.md) | software | Chave dos dois caches com a empresa; respostas pessoais nunca entram em cache (INC-01, INC-02). |
| [0002](docs/adr/0002-invalidar-indice-e-caches-quando-a-base-muda.md) | software | Publicar ou revogar um documento atualiza o índice numa transação e limpa os caches da empresa (INC-03). |
| [0003](docs/adr/0003-prefixo-estavel-no-prompt-para-o-cache-do-provider.md) | software | Prefixo fixo no system prompt e data e hora no fim da mensagem do usuário, para o cache do provider (INC-04). |
| [0004](docs/adr/0004-defesa-contra-conteudo-hostil-fora-do-modelo.md) | solução | Política de conteúdo na publicação, no contexto e na saída, fora do modelo (INC-05). |
| [0005](docs/adr/0005-telemetria-com-captura-por-ambiente-e-redacao-no-collector.md) | corporativa | Telemetria pelo Collector, spans por etapa, conteúdo só em development e redação de CPF e salário (INC-06). |
| [0006](docs/adr/0006-gate-pareado-com-a-baseline-v1.md) | solução | Gate pareado item a item com a baseline v1, que reprova em erro do avaliador. |
