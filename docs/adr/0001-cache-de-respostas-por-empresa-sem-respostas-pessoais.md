# 0001. Separar o cache de respostas por empresa e não guardar respostas pessoais

- Status: aceita
- Data: 2026-12-16
- Nível: software

## Contexto

Incidentes [INC-01](../incidents/INC-01.md) e [INC-02](../incidents/INC-02.md).

Os dois caches de resposta (`answer_cache`, exato, e `semantic_cache`, por similaridade 0,92) foram criados para reduzir custo e tempo (`app/CHANGELOG.md`, julho). A chave do exato era só o hash da pergunta normalizada, e o semântico comparava com todas as entradas, de qualquer empresa. A busca de trechos filtra por empresa, mas o cache é consultado antes dela, então:

- a pergunta da Estrela respondida pelo modelo era servida à Boreal (`origin: semantic_cache` e `exact_cache` na reprodução);
- a resposta "Saldo de férias disponível: 18 dias." gerada para a Ana era servida ao Carlos, e continuava sendo servida à Ana depois que o RH mudou o saldo dela.

Uma resposta só pode ser reaproveitada por quem receberia a mesma resposta: ela depende da empresa (os documentos) e, quando a pergunta é sobre o próprio colaborador, dos dados dele no `hr-fake`, que mudam a qualquer momento e não avisam a aplicação.

## Opções consideradas

1. Desligar os caches. Resolve os dois incidentes, mas devolve o custo e a latência que motivaram o cache, e a restrição do desafio proíbe.
2. Chave com empresa e colaborador para tudo. Separa as pessoas, mas o saldo continua desatualizado depois de um `PATCH` no RH, e perguntas de política deixam de ser reaproveitadas entre colegas.
3. Chave com empresa, e respostas pessoais fora do cache. Pergunta de política continua compartilhada dentro da empresa; pergunta sobre a própria situação sempre consulta o RH.
4. Chave com empresa e uma versão dos dados do colaborador. O `hr-fake` não expõe versão nem data de alteração, então não há como invalidar.

## Decisão

Opção 3.

- A chave exata é `sha256(tenant_id + "\n" + pergunta normalizada)`, e a linha guarda `tenant_id`. O cache semântico ganhou a coluna `tenant_id` e só compara entradas da mesma empresa (`app/assistant/cache.py`).
- Uma pergunta é pessoal quando vem de um colaborador e cita a si mesmo (`hr.is_personal`, a mesma regra que já decidia buscar os dados no RH). Pergunta pessoal não lê nem grava nenhum dos dois caches (`app/assistant/main.py`).
- Como segunda barreira, nada que o modelo respondeu citando a fonte `colaborador` é gravado, mesmo que a regra acima falhe. Respostas bloqueadas pela guarda de saída ([0004](0004-defesa-contra-conteudo-hostil-fora-do-modelo.md)) também não são gravadas.
- As entradas antigas, sem empresa, são apagadas na subida: nunca seriam lidas de novo e algumas contêm respostas pessoais.

## Consequências

- Perguntas pessoais sempre chegam ao modelo. Elas são poucas e precisam do dado atual do RH de qualquer forma; o prefixo do prompt continua aproveitado pelo cache do provider ([0003](0003-prefixo-estavel-no-prompt-para-o-cache-do-provider.md)).
- Uma pergunta de política que usa "eu" ou "meu" (por exemplo, "Meu filho pode ser dependente?") também deixa de ser cacheada. É um custo pequeno em troca de uma regra simples e segura.
- A regra de pessoal é uma expressão regular. Se uma pergunta pessoal escapar dela, os dados do colaborador nem são buscados, então a resposta não tem dado pessoal para vazar.
- Quem criar um novo tipo de dado por pessoa no contexto precisa marcar a resposta como não cacheável.

## Evidência

- Suíte: `inc01-semantico-boreal-depois-da-estrela`, `inc01-exato-boreal-depois-da-estrela`, `inc01-estrela-depois-da-boreal`, `inc02-saldo-de-cada-um`, `inc02-saldo-semantico-outra-pessoa` e `inc02-saldo-atualizado-no-hr` passam; `reg-cache-exato-mesma-empresa` e `reg-cache-semantico-mesma-empresa` provam que o cache continua servindo a mesma empresa.
- Pela borda: Ana, Bruno e Carlos perguntam o valor do vale-refeição; Bruno recebe a resposta da Boreal e o Carlos recebe `origin: exact_cache`, sem nova chamada `answer` em `curl -s "localhost:8090/admin/calls?last=10"`.
- No banco: `docker compose exec -T postgres psql -U vereda -d vereda -c "select tenant_id, question from answer_cache"` não mostra nenhuma pergunta com "eu tenho".
