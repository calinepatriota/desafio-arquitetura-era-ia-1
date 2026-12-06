# 0005. Fallback técnico para toda capacidade; modelo fraco só onde uma resposta pior ainda serve

- Status: aceita
- Data: 2026-12-05
- Nível: solução

## Contexto

Os modelos `large` dos dois providers são equivalentes (mesma saída), e os `mini` são mais rápidos, mais baratos e piores. Antes de decidir, chamei cada tarefa nos dois tamanhos direto no provider simulado (150 tickets sorteados de `data/tickets.jsonl`, `random.seed(1)`):

| tarefa | large × mini | observação |
|---|---|---|
| `classify` | **0 de 150 divergentes** | mesma categoria e prioridade |
| `topics` | idêntico (lote de 150 tickets) | mesmos temas, contagens e exemplos; mini em 2,7 s × 9,8 s |
| `suggest` | texto diferente e mais curto | ~1.066 × ~2.424 caracteres; mesma abertura e mesmos passos da categoria, menos reforços |
| `extract` | **53 de 150 divergentes (35%)** | o mini pega o primeiro número de 6 dígitos (que pode ser a nota fiscal) e nunca identifica o produto |

Exemplo real (TK-02090, "Tenho aqui a nota fiscal 412551. O produto do pedido #533696 não liga..."): large `{"order_number": "#533696"}`, mini `{"order_number": "#412551"}`. A nota fiscal virou número de pedido.

## Opções consideradas

Para cada feature, sem nenhum large disponível: (a) responder com o mini; (b) falhar explicitamente.

## Decisão

**Fallback técnico (todas as capacidades):** o primário (large) tem até 2 tentativas, depois vem o large equivalente do outro provider, com até 2 tentativas (ADR 0007). Como as saídas são idênticas, não há decisão de produto aqui.

**Fallback com modelo fraco, por feature:**

### F1: classificar → **aceita o mini**
Evidência: 0 de 150 divergências. Uma classificação vinda do mini é igual à do large, e o cliente na abertura do ticket prefere a confirmação a um erro. Sem nenhum large, F1 responde **200** pelo `gpt-fake-mini`.

### F2: sugerir resposta → **aceita o mini**
Evidência: o mini gera uma resposta válida e coerente com a categoria, só que mais curta. Quem consome é um atendente que lê e edita antes de enviar (há revisão humana). Uma sugestão mais curta é melhor que uma tela vazia. Sem nenhum large, F2 responde **200 SSE** pelo `claude-fake-mini`.

### F3: relatório de temas → **aceita o mini**
Evidência: a saída de `topics` é idêntica no lote testado, e o relatório é interno, sem automação em cima. Sem nenhum large, a tarefa chega a `done` com o relatório produzido pelo `claude-fake-mini`.

### F4: extrair dados do pedido → **falha explicitamente**
Evidência: 35% de números de pedido errados e produto sempre `null`. A F4 alimenta uma automação de troca **sem revisão humana**, e um campo errado gera uma troca errada (frete, estoque, cliente). Uma resposta pior é pior que nenhuma. Sem nenhum large, F4 responde **503** com `detail`, e o gateway nem tenta um mini (`helpdesk-extract` não tem grupo `.weak`). A automação deve reenfileirar ou mandar para um humano.

## Consequências

- Em uma pane total dos large, F1, F2 e F3 seguem funcionando, com custo menor e (na F2) texto mais curto. F4 para de forma visível.
- Se o comportamento do mini mudar (outro modelo fraco), esta decisão precisa ser revista com a mesma comparação.
- A decisão mora no gateway (`router_settings.fallbacks` em `gateway/config.yaml`). A aplicação só traduz "cadeia esgotada" em 503.

## Evidência

Com `gpt-fake-large` e `claude-fake-large` em `error_500` (`tests/acceptance`, `test_sem_large_*`), `/admin/calls` mostra:

```
F1: gpt-fake-large 500, 500 → claude-fake-large 500, 500 → gpt-fake-mini 200      (HTTP 200)
F4: gpt-fake-large 500, 500 → claude-fake-large 500, 500                          (HTTP 503, nenhum mini)
```
