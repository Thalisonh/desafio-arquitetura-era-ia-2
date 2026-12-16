# 0005. Telemetria com spans por etapa, conteúdo só em development e redação no Collector

- Status: aceita
- Data: 2026-12-16
- Nível: corporativa

## Contexto

Incidente [INC-06](../incidents/INC-06.md).

A aplicação exportava direto para o Jaeger um único span por requisição, com a pergunta, a mensagem inteira enviada ao modelo (incluindo `CPF:` e `Salário:` do colaborador) e a resposta, em qualquer ambiente. A auditoria achou CPF e salário nos traces. Ao mesmo tempo, o suporte precisa ver o que o assistente recebeu para investigar incidentes como os outros cinco, e um span só não mostra em que etapa a resposta errada nasceu.

A decisão vale para qualquer serviço da empresa que mande traces com conteúdo de usuário ou de modelo, por isso o nível corporativo.

## Opções consideradas

1. Tirar todo conteúdo dos traces. Resolve a auditoria e deixa o suporte sem ferramenta.
2. Capturar sempre e mascarar só na aplicação. Depende de todo código novo lembrar de mascarar.
3. Mascarar só no Collector. Protege o backend, mas a aplicação continua decidindo capturar conteúdo em produção.
4. A aplicação decide o que capturar por ambiente e já mascara; o Collector mascara de novo como última barreira.

## Decisão

Opção 4.

- **Coleta**: a aplicação exporta OTLP/HTTP para o serviço `otel-collector` (`otel/collector.yaml`, imagem `otel/opentelemetry-collector-contrib` fixada), e só o Collector exporta para o Jaeger.
- **Spans por etapa**: raiz `ask` com `app.tenant_id`, `app.employee_id`, `app.origin`, `app.personal`, `app.cached` e `app.total_tokens`; filhos `cache.exact`, `embeddings text-embedding-fake`, `cache.semantic`, `hr.get_employee`, `retrieval.search`, `chat gpt-fake-large`, `guard.output` e `cache.write`, conforme o caminho da pergunta. O span da chamada segue as GenAI semantic conventions: `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens` e `gen_ai.usage.cache_read.input_tokens`.
- **Captura por ambiente** (`APP_ENV`, uma configuração só): em `production`, nenhum conteúdo; em `development`, `gen_ai.input.messages` (system e user, com a data e a hora), `gen_ai.output.messages`, `app.question` e `app.answer`, já mascarados por `telemetry.redact`.
- **Minimização**: CPF e salário só entram no contexto do modelo quando a pergunta é sobre eles (`prompt.employee_block`).
- **Redação no Collector**: o processador `transform/redact` troca CPF (com ou sem pontuação) e valores ao lado de "salário" por `[REDACTED]` em atributos de recurso, de span e de evento, nos dois ambientes.
- O `compose.yaml` usa `APP_ENV: ${APP_ENV:-production}`: o padrão é production, e `APP_ENV=development docker compose up -d --wait app` sobe em development.

## Consequências

- Em production o suporte vê por etapa onde a resposta nasceu (origem, cache, documentos recuperados, tokens e cache do provider), sem conteúdo. Para ver o conteúdo, reproduz em development.
- O Collector é mais um serviço para operar; se a configuração quebrar, `docker compose up --wait` falha e o motivo está em `docker compose logs otel-collector`.
- A redação do Collector cobre os formatos de CPF e salário do sistema de RH. Outros dados pessoais (nome, endereço) não são mascarados no Collector; em production eles não são capturados, e isso fica como risco residual para development.
- Com o `app/` da v1-baseline e o Collector da main, o item `inc06-jaeger-sem-cpf-e-salario` passa: é o Collector funcionando como última barreira, independentemente da aplicação.

## Evidência

- Suíte: `inc06-jaeger-sem-cpf-e-salario` (busca de CPF e dos 4 salários no Jaeger dá 0), `inc06-production-sem-conteudo` (o texto da pergunta não aparece em production) e `inc06-spans-por-etapa` (spans de cache, busca e chamada, raiz com empresa e origem, atributos GenAI) passam.
- `docker compose config` mostra o serviço `otel-collector` e `OTEL_EXPORTER_OTLP_ENDPOINT: http://otel-collector:4318` na aplicação.
- `curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | wc -l` dá 0 nos dois ambientes.
