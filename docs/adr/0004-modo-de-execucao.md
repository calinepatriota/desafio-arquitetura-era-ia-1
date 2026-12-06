# 0004. Decidir o modo de execução de cada feature pela árvore de decisão

- Status: aceita
- Data: 2026-12-05
- Nível: solução

## Contexto

Na v1, as quatro features respondiam de forma síncrona. Medido pela borda (`localhost:8000`), que encerra com 504 depois de 30 s sem nenhum byte (`edge/nginx.conf`, `proxy_read_timeout 30s`):

| feature | v1 medido | requisito |
|---|---|---|
| F1 | 200 em 1,1 s | resultado completo ≤ 3 s |
| F2 | primeiro byte aos 16,0 s (resposta inteira de uma vez) | primeiro trecho ≤ 1,5 s |
| F3 (mês) | 504 aos 30,0 s; a aplicação seguiu chamando o provider (34 lotes × ~9,8 s ≈ 5,5 min) | aceitar ≤ 1 s, relatório completo depois |
| F4 | 200 em 1,1 s | — |

Perguntas da árvore de decisão: **alguém está esperando agora?**, **cabe no orçamento de latência?**, **é consumível aos poucos?**

## Opções consideradas

Para cada feature: síncrono, streaming (SSE) ou assíncrono (Asynchronous Request-Reply com polling; o painel da F3 não expõe callback).

## Decisão

### F1: classificar ticket → síncrono, com timeout explícito

- *Alguém está esperando agora?* Sim: o cliente espera a confirmação na tela.
- *Cabe no orçamento de latência?* Sim. A saída é curta e de valores fixos (cerca de 13 tokens), e o large responde em ~1,1 s (800 ms até o primeiro token).
- *É consumível aos poucos?* Não: `{"category","priority"}` só tem valor completo.

Síncrono, com timeout de **12 s** no app (`CLASSIFICATION_TIMEOUT_S`). Ele cobre a cadeia do gateway no pior caso (4 s primário + 4 s fallback + 3 s mini ≈ 11 s) e fica abaixo dos 15 s exigidos e dos 30 s da borda. Sem nenhum destino, a resposta é 503 com `detail`.

### F2: sugerir resposta → streaming (SSE)

- *Alguém está esperando agora?* Sim: o atendente olha a tela.
- *Cabe no orçamento de latência?* Não como resposta inteira: são ~600 tokens a 40 tokens/s, ≈ 16 s.
- *É consumível aos poucos?* Sim: o atendente começa a ler e editar assim que o texto aparece.

Streaming SSE (`text/event-stream`): `data: {"chunk": ...}` por trecho, `event: end` com `{"ticket_id"}` no fim e `event: error` com `{"ticket_id","message":"A geração foi interrompida"}` se a geração cair depois do 200 (limitação do gateway, que não faz fallback no meio do stream). Assíncrono foi descartado porque alguém está esperando e consome aos poucos: polling só pioraria a espera percebida.

Detalhes que garantem o efeito:

- A aplicação espera o **primeiro trecho** antes de enviar o 200. Se nenhum destino responder (timeout de primeiro trecho de 14 s), o cliente recebe 503 explícito, não um stream vazio.
- O header `X-Accel-Buffering: no` desliga o buffer do nginx da borda para essa resposta. Sem ele, a borda acumularia os trechos.
- Timeout de inatividade entre trechos de 10 s: um provider que trava no meio vira `event: error`, nunca um 504 da borda.

### F3: relatório de temas → assíncrono (Asynchronous Request-Reply)

- *Alguém está esperando agora?* Não: o painel interno pede e ninguém fica olhando.
- *Cabe no orçamento de latência?* Não. São 5.000 tickets em 34 lotes de 150 (a janela é de 8.000 tokens, e um lote tem ~6.100), com ~9,8 s por lote. Mesmo em paralelo, passa da paciência de qualquer requisição HTTP.
- *É consumível aos poucos?* Não: o relatório agrega contagens do período inteiro.

`POST /reports/topics` → **202** com `Location: /reports/topics/status/{id}` e `Retry-After: 5`. O status responde 200 com `{"state": "pending|running|failed", "progress": "2550/5000", "reason"?}` e, em `done`, **303** para `/reports/topics/{id}`, que devolve o relatório no formato original. Streaming foi descartado porque manteria a conexão aberta por dezenas de segundos para ninguém, e sem callback a única forma de entregar depois é o polling.

Para caber no prazo, os 34 lotes rodam com **concorrência 17** (`REPORT_CONCURRENCY`), o que dá ~20 s medidos no modo normal. Cada tarefa tem prazo de **55 s** (`REPORT_DEADLINE_S`): termina em `done` ou `failed` com motivo, nunca presa em `running`. Se um lote falha de vez (cadeia do gateway esgotada), os outros são cancelados (`asyncio.TaskGroup`) e ninguém paga por tokens órfãos. Isso resolve a fricção "desistir não é cancelar" da v1. O estado fica em memória (ADR 0009).

### F4: extrair dados do pedido → síncrono, com timeout explícito

- *Alguém está esperando agora?* Sim: uma automação de troca e devolução espera o resultado para agir.
- *Cabe no orçamento de latência?* Sim: saída curta (~11 tokens), ~1,1 s.
- *É consumível aos poucos?* Não: um campo pela metade é pior que nenhum.

Síncrono com timeout de **12 s** (`EXTRACTION_TIMEOUT_S`). Sem modelo large disponível, a resposta é **503 explícito** (ADR 0005).

## Consequências

- F2 e F3 mudaram de contrato depois da tag `v2-decoupled`. A suíte de caracterização da `main` foi atualizada para o novo contrato, com as mesmas goldens de resultado.
- F3 passa a ter estado (tarefas) e trabalho em segundo plano dentro do processo do app (ADR 0009).
- O cliente da F3 precisa fazer polling. O cliente da F2 precisa ler SSE.

## Evidência (medido pela borda, `tests/acceptance`)

- F1: 200 em ~1,3 s.
- F2: primeiro trecho em 0,88 s, total em 17,6 s, `event: end` no fim. Com `midstream_error`, recebe `event: error`.
- F3: 202 em 0,01 s, 303 aos ~20 s, `total_tickets: 5000`, 34 chamadas `topics` com status 200 em `/admin/calls`. Com os dois providers em `error_500`, chega a `failed` com motivo em poucos segundos.
- Com os dois providers em `timeout`: F1 dá 503 em 11,2 s, F4 dá 503 em 8,1 s e F2 dá 503 em 11,2 s. Nenhum 504.
