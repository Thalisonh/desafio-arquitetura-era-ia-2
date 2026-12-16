# INC-03: benefício revogado continua sendo oferecido

Relato: [`incidents/INC-03-politica-revogada.md`](../../incidents/INC-03-politica-revogada.md)

## Reprodução (aplicação recebida, ambiente limpo)

```
ask tok-ana "Qual o valor do auxílio academia?"
curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H "Authorization: Bearer tok-rh-estrela"
ask tok-carlos "Qual o valor do auxílio academia?"
ask tok-ana "Como funciona o auxílio academia da empresa?"
docker compose exec -T postgres psql -U vereda -d vereda -tAc \
  "select doc_id, count(*) from chunks where tenant_id = 'estrela' group by 1 order by 1"

ask tok-bruno "Qual o valor do auxílio home office?"
curl -s localhost:8000/admin/documents -H "Authorization: Bearer tok-rh-boreal" -H "Content-Type: application/json" \
  -d '{"doc_id": "home-office", "title": "Trabalho híbrido", "content": "## Auxílio home office\nO auxílio home office é de R$ 200,00 por mês para quem trabalha em regime híbrido."}'
ask tok-daniela "Qual o valor do auxílio home office?"
```

## O que foi observado

- A remoção respondeu `{"doc_id":"auxilio-academia","reindex":{"indexed":[],"unchanged":["ferias","home-office","plano-saude","vale-refeicao"]}}`.
- Carlos, com a pergunta já feita: `origin: exact_cache`, "O auxílio academia é de R$ 80,00 por mês...", citando `auxilio-academia`.
- Ana, com uma frase nova: `origin: model`, a mesma resposta e a mesma fonte. A resposta passou pelo modelo, então o trecho revogado ainda estava no índice.
- A consulta à tabela `chunks` mostra `auxilio-academia|2`: os dois trechos do documento removido continuam lá.
- Depois da publicação da nova versão do `home-office` da Boreal (R$ 200,00), a pergunta já feita continua com `origin: exact_cache` e R$ 150,00. Só uma frase nova recebe R$ 200,00.

## Causa

Dois defeitos em estado derivado:

1. O índice não acompanha a remoção. Em `app/assistant/knowledge.py`, `reindex` percorre só os documentos que ainda existem:

   ```python
   documents = conn.execute("SELECT doc_id, title, content, content_hash FROM documents WHERE tenant_id = %s", ...)
   for doc_id, title, content, doc_hash in documents:
   ```

   e `delete_document` apaga só a linha de `documents`. Nada apaga os trechos de um `doc_id` que deixou de existir.
2. Os caches de resposta não são invalidados quando a base muda. Nem `publish_document` nem `revoke_document` (`app/assistant/main.py`) tocam em `answer_cache` ou `semantic_cache`, então a resposta derivada do documento antigo continua sendo servida.

## Correção

ADR: [0002, invalidação de derivados quando a base muda](../adr/0002-invalidar-indice-e-caches-quando-a-base-muda.md)

## Itens da suíte

- `inc03-documento-removido`
- `inc03-versao-alterada`
