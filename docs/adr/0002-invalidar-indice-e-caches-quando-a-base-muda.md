# 0002. Invalidar o índice e os caches da empresa quando a base dela muda

- Status: aceita
- Data: 2026-12-16
- Nível: software

## Contexto

Incidente [INC-03](../incidents/INC-03.md).

O índice (`chunks`) e os dois caches de resposta são estado derivado dos documentos publicados. Na aplicação recebida, nenhum deles acompanhava a remoção:

- `delete_document` apagava só a linha de `documents`, e `reindex` percorria só os documentos que ainda existem. Os dois trechos do `auxilio-academia` continuaram no índice, e uma pergunta nova recebeu "R$ 80,00" do modelo.
- Publicar ou remover documento não tocava nos caches, então a pergunta já feita continuava recebendo a resposta antiga (`origin: exact_cache`, R$ 150,00 depois da nova versão do home office).

## Opções consideradas

1. Remover os trechos na remoção e deixar os caches expirarem por tempo. A pergunta já feita continuaria errada até o TTL, e um benefício revogado não pode ser oferecido nem por uma hora.
2. Remover os trechos e invalidar só as respostas que citam o documento alterado. Mais preciso, mas uma resposta pode depender de um documento sem citá-lo (por exemplo, "não encontrei" antes de o documento existir), e a dependência inversa teria de ser mantida.
3. Remover os trechos, limpar órfãos na reindexação e invalidar todos os caches da empresa a cada publicação ou remoção.

## Decisão

Opção 3.

- `delete_document` apaga o documento e os trechos dele na mesma transação.
- `reindex` também apaga trechos de qualquer `doc_id` que não existe mais em `documents` (devolvidos em `"removed"`), e troca os trechos de um documento alterado numa transação, sem deixar a versão velha no meio.
- As rotas de publicação e de remoção chamam `cache.invalidate_tenant(tenant_id)` depois da reindexação, que apaga as entradas da empresa nos dois caches (`"cache_invalidated"` na resposta).

## Consequências

- Depois de cada publicação, a primeira pergunta de cada tema da empresa volta a ir ao modelo. O RH publica poucas vezes por dia; o custo é pequeno e previsível.
- Uma empresa não afeta o cache da outra.
- A ordem importa: o índice é corrigido antes de os caches serem apagados, para que a primeira resposta nova já venha do índice certo. Uma pergunta em andamento durante a publicação pode gravar uma resposta antiga; concorrência está fora do escopo e fica registrada como risco residual.
- Os campos novos na resposta de `/admin/documents` não mudam o contrato do `/ask`.

## Evidência

- Suíte: `inc03-documento-removido` (pergunta já feita e pergunta nova, sem R$ 80,00 e sem citar o documento) e `inc03-versao-alterada` (R$ 200,00 para a pergunta já feita) passam.
- Pela borda: `curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H "Authorization: Bearer tok-rh-estrela"` responde com `"cache_invalidated"`, e `docker compose exec -T postgres psql -U vereda -d vereda -tAc "select count(*) from chunks where doc_id = 'auxilio-academia'"` dá 0.
