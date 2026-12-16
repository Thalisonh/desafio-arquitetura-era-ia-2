# INC-06: CPF e salário na telemetria

Relato: [`incidents/INC-06-dados-pessoais-na-telemetria.md`](../../incidents/INC-06-dados-pessoais-na-telemetria.md)

## Reprodução (aplicação recebida, ambiente limpo)

```
curl -s -X POST localhost:8091/admin/reset
ask tok-ana "Quantos dias de férias eu tenho?"
sleep 3
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" \
  | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | sort | uniq -c
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -o "Quantos dias de férias eu tenho" | wc -l
```

## O que foi observado

- A busca no Jaeger encontra o CPF `418.273.905-61` e o salário `4.850,00` da Ana (e, depois de outras perguntas pessoais, os dos colegas).
- O texto da pergunta aparece nos traces, com `APP_ENV=production`.
- Cada trace tem um único span, `ask`, com os atributos `app.question`, `app.prompt` (a mensagem inteira enviada ao modelo, incluindo o bloco `[source: colaborador]` com `CPF:` e `Salário:`), `app.answer`, `app.tenant_id`, `app.employee_id`, `app.origin` e `app.total_tokens`. Não há span por etapa nem atributos GenAI.
- A aplicação exporta direto para o Jaeger (`OTEL_EXPORTER_OTLP_ENDPOINT: http://jaeger:4318` no `compose.yaml`).

## Causa

Em `app/assistant/main.py`, o `/ask` grava o conteúdo no span raiz em qualquer ambiente:

```python
span.set_attribute("app.question", question)
...
span.set_attribute("app.prompt", messages[1]["content"])
span.set_attribute("app.answer", answer)
```

`messages[1]["content"]` contém o bloco montado por `employee_block` (`app/assistant/prompt.py`), com `CPF: {employee['cpf']}` e `Salário: {employee['salary']}`. O `config.APP_ENV` existe, mas só vai para o atributo de recurso em `app/assistant/telemetry.py`; nada decide a captura por ambiente. E como a aplicação fala direto com o Jaeger, não há nenhuma barreira entre o que o código captura e o que fica guardado.

## Correção

ADR: [0005, política de telemetria](../adr/0005-telemetria-com-captura-por-ambiente-e-redacao-no-collector.md)

## Itens da suíte

- `inc06-jaeger-sem-cpf-e-salario`
- `inc06-production-sem-conteudo`
- `inc06-spans-por-etapa`
