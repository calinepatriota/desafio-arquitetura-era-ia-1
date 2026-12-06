# 0006. Governar o acesso por chaves virtuais com orçamento e limite de requisições (e um banco para elas)

- Status: aceita
- Data: 2026-12-05
- Nível: solução

## Contexto

Na v1, as chaves dos providers ficavam no ambiente do app (`env_file: .env`), sem limite de gasto ou de taxa. O ADR 0002 fixou um teto de US$ 50 a cada 30 dias. O LiteLLM só oferece chaves virtuais, orçamento e limites com um banco PostgreSQL. Além disso, ele não conhece o preço dos modelos simulados: sem declarar o preço, calcula custo zero e o orçamento nunca estoura.

## Opções consideradas

1. Uma única chave master compartilhada (sem orçamento por consumidor).
2. Chaves virtuais do LiteLLM, persistidas em Postgres, criadas automaticamente na subida.
3. Controlar orçamento e taxa na aplicação (duplicaria o que o gateway já faz e espalharia a governança).

## Decisão

Opção 2.

- **Serviço `gateway-db` (postgres:16-alpine):** existe porque o requisito 5 exige uma chave com orçamento e uma com limite de requisições, e o LiteLLM só implementa chaves virtuais e gasto com banco. Só o gateway o acessa.
- **Chaves sem passo manual:** `gateway/entrypoint.sh` sobe o LiteLLM e roda `gateway/bootstrap_keys.py`, que cria ou atualiza (de forma idempotente) as chaves de `gateway/keys.json` usando a master key. O healthcheck do `gateway` só passa depois disso, e o `app` só sobe com o gateway saudável.
- **Preços** declarados por deployment em `gateway/config.yaml` (`input_cost_per_token` e `output_cost_per_token`, valores do README do provider).

| chave (alias) | quem usa | modelos permitidos | orçamento | limite |
|---|---|---|---|---|
| `helpdesk-app` (`GATEWAY_APP_KEY`) | serviço `app` | as 4 capacidades | US$ 50 / 30 dias (ADR 0002) | 600 req/min |
| `demo-budget` (`sk-gw-demo-budget-0001`) | roteiro de governança | `helpdesk-classify` | US$ 0,00001 (estoura na 1ª chamada) | — |
| `demo-rpm` (`sk-gw-demo-ratelimit-0001`) | roteiro de governança | `helpdesk-classify` | — | 2 req/min |

As chaves de demonstração usam o mesmo mecanismo da chave do app, com limites pequenos o bastante para ver a recusa em segundos, sem gastar US$ 50 nem disparar 600 requisições.

Uma requisição fora do orçamento ou do limite é recusada pelo gateway com **429** (`budget_exceeded` / `throttling_error`) **antes** de chegar ao provider. Na aplicação, essa recusa vira `QuotaExceeded`: F1, F4 e F2 (antes do primeiro trecho) respondem 429 com `detail`, e uma tarefa da F3 vai para `failed` com o motivo.

## Consequências

- Gasto e taxa ficam visíveis e limitados por consumidor, num lugar só.
- Mais um serviço a operar (o banco). Os dados ficam no volume anônimo do container; recriar o `gateway-db` zera o gasto acumulado e o bootstrap recria as chaves.
- O gasto da chave `demo-budget` permanece depois da primeira chamada, e o roteiro continua demonstrando a recusa em execuções seguintes.

## Evidência

Roteiro de governança do README. Saída observada:

```
demo-budget 1ª: 200   2ª: 429 "Budget has been exceeded! ... Current cost: 0.000185, Max budget: 1e-05"
demo-rpm    1ª: 200   2ª: 200   3ª: 429 "... Current limit: 2, Remaining: 0"
/admin/calls: só as requisições aceitas aparecem (3), as recusadas não chegam ao provider
```
