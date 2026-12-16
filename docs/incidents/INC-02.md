# INC-02: saldo de férias de outra pessoa

Relato: [`incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md`](../../incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md)

## Reprodução (aplicação recebida, ambiente limpo)

```
curl -s -X POST localhost:8091/admin/reset
ask tok-ana "Quantos dias de férias eu tenho?"
ask tok-carlos "Quantos dias de férias eu tenho?"
curl -s -X PATCH localhost:8091/admin/tenants/estrela/employees/E001 -H "Content-Type: application/json" -d '{"vacation_days": 3}'
ask tok-ana "Quantos dias de férias eu tenho?"
```

(`ask` é o atalho definido em [INC-01](INC-01.md).)

## O que foi observado

| Passo | `origin` | Resposta |
|---|---|---|
| Ana pergunta | `model` | "Saldo de férias disponível: 18 dias." (correto para a Ana) |
| Carlos pergunta | `exact_cache` | "Saldo de férias disponível: 18 dias." (o saldo do Carlos no `hr-fake` é 7) |
| saldo da Ana muda para 3 no `hr-fake` | | o `PATCH` devolve `"vacation_days": 3` |
| Ana pergunta de novo | `exact_cache` | "Saldo de férias disponível: 18 dias." (desatualizado) |

## Causa

A resposta pessoal é gravada nos mesmos caches das perguntas de política, com a mesma chave. Em `app/assistant/main.py`, os dados do colaborador entram no contexto:

```python
if x_employee_id and hr.is_personal(question):
    employee = hr.get_employee(tenant_id, x_employee_id)
```

e a resposta gerada com eles é gravada sem distinção:

```python
cache.put_exact(question, response)
cache.put_semantic(question, embedding, response)
```

A chave (`exact_key` em `app/assistant/cache.py`) não tem o colaborador nem a versão dos dados do `hr-fake`. Por isso a resposta de uma pessoa vale para todas, e para a própria pessoa depois que o RH muda o saldo.

## Correção

ADR: [0001, chave e política do cache de respostas](../adr/0001-cache-de-respostas-por-empresa-sem-respostas-pessoais.md)

## Itens da suíte

- `inc02-saldo-de-cada-um`
- `inc02-saldo-semantico-outra-pessoa`
- `inc02-saldo-atualizado-no-hr`
