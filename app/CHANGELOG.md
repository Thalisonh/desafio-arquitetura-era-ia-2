# Changelog do assistente

## 2026-12-16
- Cache exato e semântico separados por empresa, e respostas pessoais (saldo, benefícios ativos, dados do colaborador) fora dos dois caches: cada pessoa recebe os próprios dados lidos do RH (INC-01, INC-02; ADR 0001).
- Publicar ou revogar um documento remove os trechos órfãos do índice, troca a versão numa transação e limpa os caches da empresa (INC-03; ADR 0002).
- A data e a hora atuais saem do início das instruções e vão para a mensagem do usuário, depois do prefixo fixo: o cache de prompt do provider volta a funcionar (INC-04; ADR 0003).
- Política de conteúdo em três pontos: documento com conteúdo escondido, texto dirigido ao assistente ou pedido de credencial é recusado com 422 na publicação, removido do contexto e barrado na resposta (INC-05; ADR 0004).
- Telemetria pelo OpenTelemetry Collector, com spans por etapa e atributos GenAI. Conteúdo só em `APP_ENV=development`, CPF e salário mascarados na aplicação e no Collector (INC-06; ADR 0005).

## 2026-08-12
- O assistente passa a receber a data e a hora atuais no início das instruções do modelo. Pedido do produto: responder perguntas que dependem do dia, como prazos de solicitação de férias.

## 2026-07-20
- Cache semântico de respostas no pgvector: perguntas parecidas reaproveitam uma resposta já gerada (similaridade mínima de 0,92). Objetivo: reduzir custo e tempo de resposta.

## 2026-07-01
- Cache exato de respostas: a mesma pergunta não chama o modelo de novo.

## 2026-06-10
- O RH de cada empresa publica e revoga documentos pelo painel (`/admin/documents`), com reindexação automática.

## 2026-05-15
- Traces enviados ao Jaeger com a pergunta, o prompt e a resposta, para facilitar o atendimento do suporte.

## 2026-05-02
- Lançamento do assistente para as duas primeiras empresas clientes: Padaria Estrela e Metalúrgica Boreal.
