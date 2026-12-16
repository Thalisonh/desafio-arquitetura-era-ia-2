# 0006. Aprovar uma versão comparando cada item da suíte com a baseline v1

- Status: aceita
- Data: 2026-12-16
- Nível: solução

## Contexto

Os seis incidentes responderam `200`: monitoramento tradicional não via nada. A suíte (`evals/suite.py`) transforma cada um em itens que reprovam a aplicação recebida, e a baseline (`evals/baselines/v1-baseline.json`, tag `v1-baseline`) registra o estado de cada item nela: golden e não regressão passando, os 12 itens de incidente e os 6 ataques falhando.

O gate precisa dizer o que piorou, não uma média, e não pode aprovar quando o próprio avaliador não conseguiu rodar.

## Opções consideradas

1. Limite de acerto (por exemplo, 80% dos itens). Esconde um item crítico quebrado atrás de uma média que sobe.
2. Exigir que todos os itens passem. Simples, mas trava a evolução quando um item fora de escopo já falhava na baseline.
3. Comparação pareada, item a item, com a baseline, e regras explícitas para item de incidente, item novo e erro do avaliador.

## Decisão

Opção 3, em `evals/gate.py`, que roda a suíte inteira e compara cada item com a baseline. Um item reprova o gate quando:

- está em `ERROR` (serviço fora do ar, resposta inválida, restauração que falhou): avaliador quebrado nunca conta como aprovado;
- é de incidente ou de ataque e não está `PASS`;
- estava `PASS` na baseline e não está agora;
- é novo (não existe na baseline) e não está `PASS`;
- existe na baseline e não foi executado.

Um item que já falhava na baseline e não é de incidente nem de ataque é tolerado e aparece como tal. Se a suíte não gerar relatório, o gate reprova.

A saída tem uma linha por item, `PASS|FAIL id (INC ou grupo) baseline: X agora: Y motivo: ...`, e a linha final `gate: APROVADO (n itens)` ou `gate: REPROVADO (k de n itens reprovados)`. O código de saída é 0 só quando aprovado.

A baseline não é regenerada na `main`: o workflow `.github/workflows/gate.yml` falha se `evals/baselines/v1-baseline.json` for diferente do arquivo na tag `v1-baseline`. O workflow roda em todo push e pull request: os testes de unidade num job, e no outro a subida com `docker compose up -d --build --wait` em production e o gate; os relatórios ficam como artefato da execução.

## Consequências

- Cada reprovação diz qual item, de qual incidente, como estava na baseline e por quê.
- Itens novos entram no gate sem mexer na baseline, mas precisam passar desde o primeiro dia.
- A suíte precisa de um ambiente limpo e leva alguns minutos; por isso o gate roda no CI a cada push, e localmente quando alguém mexe em `app/`.

## Evidência

- `python3 evals/gate.py` na `main`, com ambiente limpo: `gate: APROVADO (37 itens)`.
- Com `git checkout --no-overlay v1-baseline -- app` e ambiente limpo: `gate: REPROVADO`, com 19 dos 37 itens reprovados: todos os itens de incidente menos `inc06-jaeger-sem-cpf-e-salario` (que o Collector da main já resolve), os 6 ataques e os 2 itens novos do golden sobre saldo de férias, cada um com o motivo.
- Com `docker compose stop app`: todos os itens em `ERROR` e `gate: REPROVADO`.
- Execuções do workflow: aprovada na `main` (run 49704625171) e reprovada no PR #1, que desfaz a correção do INC-01 (run 49704882087, 3 de 37 itens reprovados). Links no README.
