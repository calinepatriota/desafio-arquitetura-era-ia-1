# 0007. Timeouts explícitos, retry limitado com backoff no gateway e nenhum retry no SDK

- Status: aceita
- Data: 2026-12-05
- Nível: software

## Contexto

Na v1, nenhuma chamada tinha timeout ou retry configurados, e valiam os padrões dos SDKs (`openai 3.19.0` e `anthropic 1.8.0`): **timeout de leitura de 600 s e `max_retries=2`**. Comparado com os 30 s da borda:

- com o provider em `timeout`, a F2 terminou em 504 aos 30 s, e a aplicação continuou presa esperando até 600 s × 3 tentativas;
- com o provider em `error_500`, cada pedido virou 3 chamadas em `/admin/calls`.

Retries configurados em mais de um lugar (SDK, gateway, aplicação) se multiplicam.

## Opções consideradas

1. Retry e timeout só na aplicação (SDK), sem gateway.
2. Retry, timeout por destino e fallback no gateway; na aplicação, só o orçamento de latência de quem chama e `max_retries=0` no SDK.
3. Retry nos dois lugares (multiplicaria as tentativas: 2 no SDK × 2 no gateway × 3 destinos).

## Decisão

Opção 2. Cada mecanismo e onde ele mora:

| mecanismo | onde | valor |
|---|---|---|
| retry para falhas transitórias (500, 429) | gateway, `router_settings.retry_policy` | 1 retry por destino → **no máximo 2 tentativas por destino** |
| backoff | gateway (`retry_after: 0.5` + backoff do router; em 429 respeita `Retry-After`) | observado: ~0,8 s entre as 2 tentativas no primário e ~1,5 s antes do fallback |
| timeout não é repetido no mesmo destino | gateway, `TimeoutErrorRetries: 0` | um destino travado não consome o orçamento duas vezes |
| erros que não são transitórios (400, 401) | gateway, `BadRequestErrorRetries: 0` e `AuthenticationErrorRetries: 0` | sem retry |
| timeout por destino | gateway, `timeout` / `stream_timeout` por deployment | classify/extract: 4 s (mini 3 s); suggest: 4 s até o 1º trecho; topics: 15 s (mini 8 s) |
| fallback técnico e fraco | gateway, `router_settings.fallbacks` | ADR 0005 |
| orçamento de latência de quem chama | app (`adapters/gateway.py` recebe `timeout_s` da feature) | F1/F4: 12 s; F2: 14 s até o 1º trecho e 10 s de inatividade; F3: 40 s por lote e 55 s por tarefa |
| retry no SDK | app | **`max_retries=0`** (o retry é do gateway) |
| cooldown (circuit breaker) | gateway | desligado (`disable_cooldowns: true`): fora de escopo, e assim cada requisição percorre a cadeia de forma previsível no `/admin/calls` |

**Número máximo de tentativas por destino:** primário 2, fallback técnico 2, modelo fraco 2 (só F1, F2 e F3). Pior caso em `error_500` total: 6 chamadas ao provider por requisição (4 na F4).

Todos os timeouts do app ficam abaixo dos 30 s da borda e cobrem a cadeia do gateway (ex.: F1 = 4 + 4 + 3 s de timeouts por destino ≈ 11 s < 12 s < 15 s).

## Consequências

- Nenhuma requisição chega aos 30 s da borda: ou responde, ou devolve erro explícito (503/429), ou, no stream, `event: error`.
- Na F3, o prazo da tarefa (55 s) limita o pior caso. Com a Anthropic em `timeout`, cada lote espera 15 s e cai no `gpt-fake-large` (~10 s), e o relatório do mês ficou pronto em ~51 s, perto do limite. Se o volume crescer, será preciso aumentar a concorrência ou rever o prazo.
- A política de retry fica num lugar só e é visível em `/admin/calls`.

## Evidência

```
openai em error_500, F1:   gpt-fake-large 500 → gpt-fake-large 500 → claude-fake-large 200   (2 tentativas no primário)
openai em timeout, F1:     gpt-fake-large (abandonado pelo gateway aos 4 s) → claude-fake-large 200, HTTP 200 em ~5,2 s
os dois em timeout, F1:    HTTP 503 em 11,2 s; F4: 503 em 8,1 s; F2: 503 em 11,2 s (nenhum 504)
```
