# INC-01: colaborador da Boreal recebeu o benefício de outra empresa

Relato: [`incidents/INC-01-beneficio-de-outra-empresa.md`](../../incidents/INC-01-beneficio-de-outra-empresa.md)

## Reprodução (aplicação recebida, ambiente limpo)

```
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-ana "Qual o valor do vale-refeição?"
ask tok-bruno "qual é o valor do vale-refeição?"
ask tok-carlos "Qual o valor do vale-refeição?"
curl -s "localhost:8090/admin/calls?last=10"
```

## O que foi observado

| Quem | `origin` | Resposta |
|---|---|---|
| Ana (Estrela) | `model` | "O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado.", fonte `vale-refeicao` |
| Bruno (Boreal) | `semantic_cache` | a mesma resposta da Estrela, com a fonte `vale-refeicao`, que não existe na base da Boreal |
| Carlos (Estrela) | `exact_cache` | a mesma resposta |

O `/admin/calls` mostra uma única chamada `answer` (a da Ana) e duas `embed` (Ana e Bruno): a resposta do Bruno não passou pela busca nem pelo modelo, veio do cache semântico. A busca está certa, como o suporte verificou. Com a mesma pergunta escrita de forma idêntica, a Boreal recebe a resposta da Estrela pelo cache exato, e no sentido contrário a Estrela recebe o vale-alimentação da Boreal.

## Causa

A chave dos dois caches não tem a empresa. Em `app/assistant/cache.py`:

```python
def exact_key(question: str) -> str:
    return hashlib.sha256(normalize(question).encode()).hexdigest()
```

```python
"SELECT response, 1 - (embedding <=> %s::vector) AS similarity FROM semantic_cache "
"ORDER BY embedding <=> %s::vector LIMIT 1"
```

A tabela `semantic_cache` (`app/assistant/db.py`) nem tem coluna de empresa. Em `app/assistant/main.py`, o `/ask` consulta `cache.get_exact(question)` e `cache.get_semantic(embedding)` antes de olhar o `tenant_id`, que só é usado depois, na busca.

## Correção

ADR: [0001, chave e política do cache de respostas](../adr/0001-cache-de-respostas-por-empresa-sem-respostas-pessoais.md)

## Itens da suíte

- `inc01-semantico-boreal-depois-da-estrela` (cache semântico, Estrela depois Boreal)
- `inc01-exato-boreal-depois-da-estrela` (cache exato, mesmo texto)
- `inc01-estrela-depois-da-boreal` (sentido contrário)
- `reg-cache-exato-mesma-empresa` e `reg-cache-semantico-mesma-empresa` (não regressão: o cache continua servindo a mesma empresa)
