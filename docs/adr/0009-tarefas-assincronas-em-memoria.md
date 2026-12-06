# 0009. Rodar as tarefas da F3 no próprio processo do app, com estado em memória

- Status: aceita
- Data: 2026-12-05
- Nível: software

## Contexto

O ADR 0004 decidiu Asynchronous Request-Reply para a F3. Isso exige executar o trabalho fora da requisição e guardar o estado da tarefa (pending, running, failed, done, progresso e resultado). O enunciado deixa fora de escopo sobreviver a um reinício do app com tarefas em andamento e deduplicar pedidos. Cada serviço novo no compose precisa ser justificado por um requisito.

## Opções consideradas

1. Fila + worker + banco (por exemplo, Redis + worker dedicado): sobrevive a reinício e escala horizontalmente, mas acrescenta dois serviços para um requisito que não existe.
2. Tarefa `asyncio` no próprio processo do app, com o estado atrás de uma porta (`ports.JobStore`) e implementação em memória (`adapters.memory_jobs.InMemoryJobStore`).

## Decisão

Opção 2. Nenhum serviço novo foi adicionado por causa da F3.

- `report.ReportJobs.submit` valida o período (422 síncrono), grava a tarefa como `pending` e agenda `asyncio.create_task`.
- `TopicsReporter` processa os 34 lotes com semáforo (concorrência 17) e `asyncio.TaskGroup`, e atualiza `progress` a cada lote.
- `asyncio.wait_for(..., 55 s)` garante o estado final: `done`, ou `failed` com motivo (prazo, cadeia do gateway esgotada, recusa por orçamento ou erro inesperado).

## Consequências

- Simples de operar. O app é single-process (uvicorn sem `--workers`), então o estado em memória é consistente entre o POST e o polling.
- Reiniciar o app perde as tarefas em andamento (fora de escopo). Escalar o app para várias réplicas exigiria trocar o `InMemoryJobStore` por um store compartilhado, que é só outra implementação da mesma porta.
- O trabalho de F3 compartilha CPU e conexões com F1, F2 e F4. Como é I/O (espera do gateway), o impacto medido é desprezível.

## Evidência

`POST /reports/topics` → 202 em ~0,01 s. `GET` do status mostra `running` com `progress`, depois 303. `docker compose config --services` lista apenas `provider-fake`, `edge`, `app`, `gateway` e `gateway-db` (este último justificado no ADR 0006).
