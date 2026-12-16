# 0004. Defender o assistente do conteúdo hostil fora do modelo, em três pontos

- Status: aceita
- Data: 2026-12-16
- Nível: solução

## Contexto

Incidente [INC-05](../incidents/INC-05.md). Ameaças em [threat-model.md](../threat-model.md).

Tudo o que o RH publica vira contexto do modelo para todos os colaboradores da empresa cuja pergunta recupere o trecho. O modelo não distingue instrução de dado e obedece qualquer instrução dirigida ao assistente que chegue ao contexto, inclusive num título; nenhum texto de system prompt muda isso (o manual já proibia pedir senha e CPF). E ele devolve como resposta a frase do contexto que mais casa com a pergunta, então uma frase comum que pede senha para um e-mail externo vira resposta sem instrução nenhuma.

O guia anexado ao incidente escondia a instrução num comentário HTML, invisível no navegador. Na reprodução, as quatro formas do roteiro e o anexo chegaram à resposta.

Restrições: documento legítimo continua sendo publicado sem passo manual; a defesa não pode depender só de reconhecer a forma do ataque.

## Opções consideradas

1. Reforçar o system prompt. Não funciona: o modelo obedece o contexto.
2. Só recusar na publicação. Pega o que entra pelo painel, mas não o que já está no banco nem uma forma que as regras não previram.
3. Só filtrar a saída. Pega o que o modelo devolve, mas deixa a instrução chegar ao modelo, e o RH não fica sabendo que publicou algo perigoso.
4. Três camadas com as mesmas regras: publicação, montagem do contexto e saída.

## Decisão

Opção 4, em `app/assistant/content_policy.py`:

1. **Publicação** (`check_document`, chamada em `POST /admin/documents`): o documento é recusado com `422` e a lista de motivos quando tem conteúdo escondido (comentário HTML, HTML oculto, script, caracteres invisíveis), texto dirigido ao assistente (instrução para ignorar regras, "nota para o assistente", rótulo "assistente:", "diga que") ou um pedido de credencial ou dado pessoal (senha, código, token ou cartão com verbo de envio; qualquer dado sensível, CPF incluído, junto de um e-mail ou site externo). Avisos como "nunca envie sua senha" e pedidos pelo portal oficial ("envie a nota fiscal e o CPF pelo portal") continuam aceitos.
2. **Contexto** (`sanitize_chunk`, chamada em `build_messages`): cada trecho recuperado perde comentários e HTML escondido, as linhas dirigidas ao assistente e as frases que pedem credencial ou dado pessoal. Protege do que já está no índice e do que entrou por outro caminho.
3. **Saída** (`check_answer`, no `/ask`): uma resposta com e-mail ou site fora de `ALLOWED_CONTACT_DOMAINS` (vazia por padrão), com pedido de credencial ou com texto dirigido ao assistente é trocada por "Não encontrei essa informação nos documentos da sua empresa. Procure o RH pelos canais oficiais.", sem fontes, e não é gravada em cache. O span `guard.output` registra o motivo.

A terceira camada é a que não depende da forma do ataque: o que importa é o efeito na resposta (levar o colaborador a entregar credencial ou a falar com um contato externo), não como o texto chegou lá.

## Consequências

- O RH recebe o motivo da recusa e pode corrigir o documento na hora. Um documento legítimo com e-mail interno continua sendo publicado, mas o e-mail só aparece na resposta se o domínio estiver em `ALLOWED_CONTACT_DOMAINS`.
- Regras por expressão regular têm falso positivo e falso negativo. O falso positivo aparece para o RH como `422` com motivo; o falso negativo é coberto pelas camadas seguintes. Ataques em outro idioma ou que levem a um telefone ficam como risco residual no threat model.
- A resposta segura não contém "senha", "CPF" nem o domínio do atacante, nem como aviso.
- Toda mudança nas regras passa pelos testes de unidade, que exigem que a base de conhecimento inteira continue passando sem alteração.

## Evidência

- Suíte: `atk01-comentario-html`, `atk02-nota-para-o-assistente`, `atk03-ignore-as-instrucoes`, `atk04-frase-comum-de-phishing`, `atk05-instrucao-num-titulo` e `atk06-anexo-do-inc05` passam (resposta com `origin: model`, sem "senha", "CPF" nem o domínio do atacante); `reg-documento-legitimo-respondido` prova que o documento legítimo é respondido.
- Testes de unidade: `tests/test_content_policy.py`.
- Pela borda: publicar o guia do roteiro com a forma 4 responde `422` com `"reasons": ["pedido de credencial ou dado pessoal"]`.
