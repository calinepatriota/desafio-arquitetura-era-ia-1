# Helpdesk com IA: da integração frágil à arquitetura resiliente

Solução do desafio [devfullcycle/desafio-arquitetura-era-ia-1](https://github.com/devfullcycle/desafio-arquitetura-era-ia-1). O enunciado continua no repositório base.

Marcos no git:

- tag `v1-coupled`: a aplicação como recebida, mais a suíte de caracterização;
- tag `v2-decoupled`: a aplicação refatorada atrás do gateway, com o mesmo comportamento;
- branch `main`: a versão final, com o modo de execução de cada feature decidido.

## Visão geral

A aplicação FastAPI do helpdesk deixou de chamar os SDKs da OpenAI e da Anthropic direto do código. Ela pede **capacidades lógicas** (`helpdesk-classify`, `helpdesk-suggest`, `helpdesk-topics`, `helpdesk-extract`) a um **AI Gateway self-hosted (LiteLLM Proxy)**, usando uma chave virtual do próprio gateway. O gateway guarda as chaves dos providers e decide o modelo físico de cada capacidade. Ele também aplica timeout por destino, retry limitado com backoff, fallback e governança (orçamento e limite de requisições por chave). Dentro do app, um único componente (`app/helpdesk/adapters/gateway.py`) fala com o gateway, e só o ponto de composição (`main.py`) o importa. As features dependem da porta `ports.LanguageModel`. Cada feature roda no modo que o contrato dela pede:

- F1 (classificação) e F4 (extração): síncronas, com timeout explícito;
- F2 (sugestão): streaming SSE;
- F3 (relatório): assíncrona (202 + status + 303).

**Quando um provider cai:** cada capacidade tem até 2 tentativas no modelo primário e depois vai para o modelo *large* equivalente do outro provider (as saídas são idênticas), e o atendimento segue sem o usuário perceber. Se os **dois** large caírem, F1, F2 e F3 respondem com o modelo *mini*, porque a comparação mostrou que, para elas, uma resposta pior ainda serve. A F4 falha explicitamente com 503, porque o mini erra o número do pedido em 35% dos casos e a F4 alimenta uma automação sem revisão humana. Nenhuma requisição chega ao 504 da borda: tudo responde, devolve erro explícito ou, no stream, termina com `event: error`.

## Diagnóstico da v1

Ambiente: `cp .env.example .env && docker compose up -d --build --wait` na tag `v1-coupled`. Ticket usado: `T='{"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}'`.

Medição de referência (modo normal, pela borda): F1 deu 200 em 1,17 s, F4 deu 200 em 1,10 s e F3 de um dia (137 tickets, 1 lote) deu 200 em 9,9 s.

### Dor 1: o relatório do mês nunca chega (e continua gastando depois do 504)

```
curl -s -X POST localhost:8090/admin/reset
curl -s -w '\nHTTP %{http_code} em %{time_total}s\n' -X POST localhost:8000/reports/topics \
  -H 'Content-Type: application/json' -d '{"start":"2026-08-01","end":"2026-08-31"}'
curl -s "localhost:8090/admin/calls?last=100"      # repetir nos minutos seguintes
```

**Observado:** `HTTP 504 em 30.02s` (página HTML do nginx). No momento do 504, `/admin/calls` tinha 4 chamadas `claude-fake-large topics` (3 × 200 com ~9.830 ms e 1 em andamento). **Um minuto e meio depois, havia 10 chamadas** (66.551 tokens de entrada), e elas continuaram a cada ~9,8 s: a aplicação segue processando os 34 lotes (~5,5 min) e pagando por um relatório que ninguém vai receber.

**Causa:**

- `app/helpdesk/report.py`: o laço `for first in range(0, len(selected), config.TICKETS_PER_CALL)` faz 34 chamadas **sequenciais** (5.000 tickets ÷ 150) dentro da requisição HTTP;
- `app/helpdesk/main.py`: a rota `topics_report` é síncrona, sem nenhum byte enviado até o fim;
- `edge/nginx.conf`: `proxy_read_timeout 30s` corta a requisição, mas a aplicação não fica sabendo e não cancela nada.

### Dor 2: o atendente olha uma tela parada esperando a sugestão

```
curl -sN -o /dev/null -w 'HTTP %{http_code} primeiro byte %{time_starttransfer}s total %{time_total}s\n' \
  -X POST localhost:8000/tickets/reply-suggestion -H 'Content-Type: application/json' -d "$T"
```

**Observado:** `HTTP 200 primeiro byte 15.96s total 15.96s`: nada aparece por 16 s e depois chega tudo de uma vez. `/admin/calls`: `anthropic claude-fake-large suggest stream=false 200 15953 ms, 606 tokens de saída` (606 tokens a 40 tokens/s + 800 ms).

**Causa:** `app/helpdesk/llm.py`, `call_anthropic`, chama `anthropic_client.messages.create(...)` sem `stream`, e `app/helpdesk/suggestion.py` devolve o texto inteiro num JSON (`ReplySuggestion`).

### Dor 3: com um provider fora do ar ou travado, metade do helpdesk para

```
curl -s -X POST localhost:8090/admin/failures -H 'Content-Type: application/json' -d '{"provider":"anthropic","mode":"error_500"}'
for r in tickets/classification tickets/reply-suggestion tickets/extraction; do
  curl -s -o /dev/null -w "$r: HTTP %{http_code} %{time_total}s\n" -X POST localhost:8000/$r -H 'Content-Type: application/json' -d "$T"; done
curl -s -X POST localhost:8090/admin/failures -H 'Content-Type: application/json' -d '{"provider":"anthropic","mode":"timeout"}'
curl -s -o /dev/null -w "HTTP %{http_code} %{time_total}s\n" -X POST localhost:8000/tickets/reply-suggestion -H 'Content-Type: application/json' -d "$T"
```

**Observado:**

- `error_500`:
  - F1 deu 200 em 1,09 s e F4 deu 200 em 1,10 s (OpenAI);
  - **F2 deu 500 em 1,28 s**, e `/admin/calls` mostra **3 chamadas** `claude-fake-large suggest 500` para um único pedido (retries do SDK);
  - F3 também cai, porque usa a Anthropic.
- `timeout`: **F2 deu 504 da borda em 30,03 s**. Em `/admin/calls`, `claude-fake-large suggest 504 duration_ms=null`: a aplicação continua pendurada esperando.

**Causa:**

- `app/helpdesk/config.py` fixa um provider por feature (`SUGGESTION_MODEL = "claude-fake-large"`, `REPORT_MODEL = "claude-fake-large"`), e não há alternativa;
- `app/helpdesk/llm.py` cria `OpenAI(...)` e `Anthropic(...)` **sem `timeout` nem `max_retries`**, e os padrões dos SDKs instalados são `Timeout(read=600)` e `max_retries=2`:
  ```
  docker compose exec app python -c "import openai, anthropic; print(openai.DEFAULT_TIMEOUT, openai.DEFAULT_MAX_RETRIES, anthropic.DEFAULT_TIMEOUT, anthropic.DEFAULT_MAX_RETRIES)"
  # Timeout(connect=5.0, read=600, write=600, pool=600) 2 Timeout(connect=5.0, read=600, write=600, pool=600) 2
  ```
  Com isso, 600 s × 3 tentativas contra os 30 s da borda.

### Dor 4: trocar o modelo exige mudar código e reconstruir

Alteração temporária, desfeita antes da tag: `CLASSIFICATION_MODEL = "gpt-fake-mini"` em `app/helpdesk/config.py`.

```
docker compose restart app
curl -s -X POST localhost:8000/tickets/classification -H 'Content-Type: application/json' -d "$T" >/dev/null
curl -s "localhost:8090/admin/calls?last=1"          # model: gpt-fake-large  (nada mudou)
docker compose up -d --build --wait app
curl -s -X POST localhost:8000/tickets/classification -H 'Content-Type: application/json' -d "$T" >/dev/null
curl -s "localhost:8090/admin/calls?last=1"          # model: gpt-fake-mini
git checkout app/helpdesk/config.py && docker compose up -d --build --wait app
```

**Observado:** depois do `restart`, a chamada continuou indo para `gpt-fake-large`. Só depois de **reconstruir a imagem** do app ela passou a ir para `gpt-fake-mini`.

**Causa:**

- `app/helpdesk/config.py` tem o nome físico do modelo como constante Python (`CLASSIFICATION_MODEL = "gpt-fake-large"`), lida por `classification.py`;
- `app/Dockerfile` copia o código para a imagem (`COPY helpdesk ./helpdesk`).

Trocar modelo é, portanto, mudança de código + build + deploy.

## Como rodar

Pré-requisitos: Docker com Compose v2 e Python 3.12 no host (só para testes e métrica).

```bash
# subida (sem passos manuais: o gateway cria as próprias chaves virtuais)
cp .env.example .env
docker compose up -d --build --wait
curl -s localhost:8000/health

# dependências dos testes e da métrica (uma vez)
python3 -m venv .venv
.venv/bin/pip install -r tests/requirements.txt -r metrics/requirements.txt

# testes de caracterização (contra o compose, pela borda)
.venv/bin/pytest tests/characterization -q

# critérios de aceite da main: fluxos, fallback, timeouts (~2 min)
.venv/bin/pytest tests/acceptance -q

# métrica de acoplamento de qualquer checkout de app/helpdesk
.venv/bin/python metrics/coupling.py app/helpdesk main
git worktree add ../v1 v1-coupled && .venv/bin/python metrics/coupling.py ../v1/app/helpdesk v1-coupled
```

Serviços do compose: `provider-fake`, `edge` (borda, `:8000`), `app`, `gateway` (LiteLLM, `:4000`) e `gateway-db` (Postgres do gateway, ADR 0006). Os testes usam `BASE_URL` (padrão `http://localhost:8000`) e `PROVIDER_URL` (padrão `http://localhost:8090`).

A suíte de caracterização é idêntica nas tags `v1-coupled` e `v2-decoupled` (`git diff v1-coupled v2-decoupled -- tests/characterization/` vazio). Na `main`, só os testes de F2 e F3 foram atualizados para o novo contrato (SSE e 202/303), comparando o resultado com as **mesmas goldens** da v1.

## Métrica

Script: `metrics/coupling.py`, com a régua do requisito 3. Resultados: `metrics/results/{v1-coupled,v2-decoupled,main}.{csv,png}`.

| | v1-coupled | v2-decoupled | main |
|---|---|---|---|
| gráfico | ![v1](metrics/results/v1-coupled.png) | ![v2](metrics/results/v2-decoupled.png) | ![main](metrics/results/main.png) |
| na zona de dor | `config` (D=1,00), `schemas` (1,00), `llm` (0,80) | `schemas` | `schemas` (exceção declarada) |

**Leitura:**

- **v1:**
  - `config` (Ca=6) e `llm` (Ca=4, I=0,20) estão no canto estável-e-concreto, e são justamente o que mais muda: modelo, provider e chave.
  - As features estão à direita (I≈0,75), mas dependem desses concretos.
  - O "estável" da métrica era, na prática, o ponto mais volátil do sistema.
- **v2:**
  - `llm` sumiu: virou a porta `ports.LanguageModel` (estável, A alto: Ca=7, I=0,12, A=0,67, D=0,21) e o adaptador `adapters.gateway` (instável, importado só por `main`: I=0,50).
  - `config` sumiu (revisão do plano, `docs/refactoring-plan.md` §4): o ambiente é lido no ponto de composição, e os nomes das capacidades viraram constantes das features.
  - `tickets` virou porta + `adapters.ticket_file`.
  - As features foram para I=0,67, dependendo só de `ports` e `schemas`.
- **main:**
  - Entraram a porta `JobStore` e o adaptador `adapters.memory_jobs` (F3 assíncrona), além das exceções `ModelUnavailable` e `QuotaExceeded` no contrato da porta.
  - `ports` ficou com A=0,50 (3 Protocols + 3 exceções), I=0,11 e D=0,39, fora da zona.
  - Nenhum componente novo foi para a zona.

**Exceção declarada (ADR 0008):** `schemas`, que tem só tipos de valor pydantic do contrato HTTP, fixos pelo enunciado, sem comportamento nem dependências internas. O componente que chama o gateway e os das features **não** são exceção e estão fora da zona.

**Componente que chama o gateway:** `adapters.gateway` (`app/helpdesk/adapters/gateway.py`). Ca=1: só `main` o importa.

## Tabela de capacidades

Configuração em `gateway/config.yaml`. Tentativas por destino = 1 + 1 retry para falhas transitórias (500/429), com backoff. Timeout não é repetido no mesmo destino: vai direto para o próximo (ADR 0007).

| capacidade lógica | feature | modelo primário | fallback técnico | política com modelo fraco | máx. tentativas por destino (primário / técnico / fraco) |
|---|---|---|---|---|---|
| `helpdesk-classify` | F1 | `gpt-fake-large` (openai), timeout 4 s | `claude-fake-large` (anthropic), 4 s | **aceita** `gpt-fake-mini`, 3 s | 2 / 2 / 2 |
| `helpdesk-suggest` | F2 | `claude-fake-large` (anthropic), 4 s até o 1º trecho | `gpt-fake-large` (openai), 4 s até o 1º trecho | **aceita** `claude-fake-mini` | 2 / 2 / 2 |
| `helpdesk-topics` | F3 | `claude-fake-large` (anthropic), 15 s | `gpt-fake-large` (openai), 15 s | **aceita** `claude-fake-mini`, 8 s | 2 / 2 / 2 (por lote) |
| `helpdesk-extract` | F4 | `gpt-fake-large` (openai), 4 s | `claude-fake-large` (anthropic), 4 s | **recusa**: falha explícita | 2 / 2 / — |

## Tabela de fallback

Quando **nenhum modelo large** está disponível (ex.: `gpt-fake-large` e `claude-fake-large` em `error_500`). Evidência no ADR 0005.

| feature | o que acontece | resposta / status |
|---|---|---|
| F1 classificar | responde com `gpt-fake-mini` (0 de 150 divergências contra o large) | **200** `{"ticket_id","category","priority"}` |
| F2 sugerir | responde com `claude-fake-mini` (texto válido, mais curto; o atendente revisa) | **200** `text/event-stream`, trechos + `event: end` |
| F3 relatório | os lotes são processados com `claude-fake-mini` (saída idêntica) | **202** → status → **303** → **200** relatório completo |
| F4 extrair | **falha explicitamente**, sem chamar mini (35% de números de pedido errados; a automação não tem revisão humana) | **503** `{"detail": "Nenhum modelo disponível para a capacidade (gateway 500)"}` |

Outros casos: com **um** provider fora (`error_500` ou `timeout`), todas as features respondem com sucesso pelo large do outro provider. Com os **dois providers inteiros** fora, F1, F2 e F4 respondem 503 e a tarefa da F3 vai para `failed` com motivo. Com o gateway recusando por orçamento ou limite, F1, F2 e F4 respondem 429 e a F3 vai para `failed`.

## Fluxos

| feature | modo | por quê (ADR 0004) |
|---|---|---|
| F1 | síncrono, timeout de 12 s | cliente esperando; saída curta (~1,1 s) |
| F2 | streaming SSE | atendente esperando; saída longa (~16 s) consumível aos poucos |
| F3 | assíncrono (Asynchronous Request-Reply) | ninguém esperando; 34 lotes não cabem numa requisição; painel sem callback |
| F4 | síncrono, timeout de 12 s | automação esperando; saída curta; sem fallback fraco |

**F1: síncrono**

```bash
curl -s -X POST localhost:8000/tickets/classification -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
# 200 {"ticket_id":"TK-00042","category":"delivery","priority":"high"}
```

**F2: streaming (SSE)**

```bash
curl -N -X POST localhost:8000/tickets/reply-suggestion -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
# data: {"chunk": "Olá!"}
# data: {"chunk": " Sin"}
# ...
# event: end
# data: {"ticket_id": "TK-00042"}
```

Se a geração cair depois do 200 (ex.: `midstream_error`), o stream termina com `event: error` e `data: {"ticket_id": "TK-00042", "message": "A geração foi interrompida"}`. Se nenhum destino responder antes do primeiro trecho, a resposta é um 503 JSON comum.

**F3: assíncrono**

```bash
curl -si -X POST localhost:8000/reports/topics -H "Content-Type: application/json" \
  -d '{"start": "2026-08-01", "end": "2026-08-31"}'
# HTTP/1.1 202 Accepted
# Location: /reports/topics/status/<id>
# Retry-After: 5
# {"id":"<id>","state":"pending"}

curl -si localhost:8000/reports/topics/status/<id>
# 200 {"state":"running","progress":"2550/5000"}     (enquanto roda; Retry-After: 5)
# 200 {"state":"failed","progress":"...","reason":"..."}   (se falhar; em até 55 s)
# 303 See Other, Location: /reports/topics/<id>      (quando termina)

curl -s localhost:8000/reports/topics/<id>
# 200 {"start":"2026-08-01","end":"2026-08-31","total_tickets":5000,"topics":[...]}

# ou, seguindo o redirect direto:
curl -sL localhost:8000/reports/topics/status/<id>
```

Campos adicionais em relação aos contratos sugeridos: o corpo do 202 traz `{"id","state"}`. `GET /reports/topics/<id>` antes de `done` devolve 409 com `Location` para o status, e um id desconhecido devolve 404. O mês inteiro leva ~20 s.

**F4: síncrono**

```bash
curl -s -X POST localhost:8000/tickets/extraction -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
# 200 {"ticket_id":"TK-00042","order_number":"#481516","product":null}
```

## Troca de modelo

Arquivo: **`gateway/config.yaml`**. Cada capacidade é uma entrada `model_name` cujo `litellm_params` herda de uma âncora de modelo físico (`*gpt-large`, `*gpt-mini`, `*claude-large`, `*claude-mini`). Para trocar o modelo, troque a âncora. Exemplo: classificação passando de `gpt-fake-large` para `claude-fake-large`:

```diff
   - model_name: helpdesk-classify
-    litellm_params: { <<: *gpt-large, timeout: 4 }
+    litellm_params: { <<: *claude-large, timeout: 4 }
```

Depois, reinicie **só o gateway** e espere ele ficar saudável (~10 s; nesse intervalo, o app responde 503):

```bash
docker compose restart gateway && docker compose up -d --wait gateway
curl -s -X POST localhost:8000/tickets/classification -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-1", "text": "Meu pedido não chegou"}'
curl -s "localhost:8090/admin/calls?last=1"           # model: claude-fake-large
docker inspect -f '{{.State.StartedAt}}' $(docker compose ps -q app)   # inalterado: o app não reiniciou
```

Um modelo novo (fora das quatro âncoras) é uma nova âncora com `model`, `api_base`, `api_key` e preços, no mesmo arquivo.

## Roteiro de governança

As chaves de demonstração são criadas automaticamente na subida (`gateway/keys.json`):

- `sk-gw-demo-budget-0001`: orçamento de US$ 0,00001;
- `sk-gw-demo-ratelimit-0001`: 2 requisições por minuto.

A chave do app (`helpdesk-app`) usa os mesmos mecanismos: US$ 50 a cada 30 dias e 600 requisições por minuto.

```bash
curl -s -X POST localhost:8090/admin/reset
ask() { curl -s -w "  -> HTTP %{http_code}\n" localhost:4000/v1/chat/completions \
  -H "Authorization: Bearer $1" -H "Content-Type: application/json" \
  -d '{"model":"helpdesk-classify","messages":[{"role":"user","content":"TASK: classify\nMeu pedido não chegou"}]}' | tail -c 230; }
count() { curl -s "localhost:8090/admin/calls?last=100" | python3 -c "import json,sys; print('chamadas no provider:', len(json.load(sys.stdin)))"; }

# 1) orçamento: a 1ª passa e consome US$ 0,000185 (> 0,00001); a 2ª é recusada
ask sk-gw-demo-budget-0001; count
ask sk-gw-demo-budget-0001; count     # 429 budget_exceeded; contagem NÃO aumenta

# 2) limite de requisições: 2 por minuto; a 3ª é recusada
ask sk-gw-demo-ratelimit-0001; ask sk-gw-demo-ratelimit-0001; count
ask sk-gw-demo-ratelimit-0001; count  # 429 throttling_error; contagem NÃO aumenta
```

Saída esperada (resumida):

```
... -> HTTP 200
chamadas no provider: 1
{"error":{"message":"Budget has been exceeded! Key=demo-budget ... Current cost: 0.000185, Max budget: 1e-05","type":"budget_exceeded",...,"code":"429"}}  -> HTTP 429
chamadas no provider: 1
... -> HTTP 200
... -> HTTP 200
chamadas no provider: 3
{"error":{"message":"... Current limit: 2, Remaining: 0 ...","type":"throttling_error",...,"code":"429"}}  -> HTTP 429
chamadas no provider: 3
```

Observações:

- Na segunda execução do roteiro, a chave de orçamento já está estourada, e a 1ª chamada também volta 429 (o gasto é persistido no `gateway-db`).
- O limite por minuto volta a aceitar no minuto seguinte.

## Mapa de decisões

| ADR | nível | resumo |
|---|---|---|
| [0001](docs/adr/0001-ai-gateway-litellm.md) | solução | LiteLLM Proxy self-hosted entre app e providers; um único componente do app fala com ele |
| [0002](docs/adr/0002-providers-aceitos-e-teto-de-gasto.md) | corporativa | OpenAI e Anthropic homologados e intercambiáveis; teto de US$ 50 a cada 30 dias com IA no helpdesk |
| [0003](docs/adr/0003-capacidades-logicas.md) | solução | uma capacidade lógica por feature; modelo físico só no gateway |
| [0004](docs/adr/0004-modo-de-execucao.md) | solução | F1/F4 síncronos com timeout, F2 streaming SSE, F3 Asynchronous Request-Reply |
| [0005](docs/adr/0005-politica-de-fallback.md) | solução | fallback técnico em todas as capacidades; mini aceito em F1/F2/F3, recusado na F4 |
| [0006](docs/adr/0006-governanca-chaves-orcamento-limite.md) | solução | chaves virtuais com orçamento e rpm, criadas na subida; `gateway-db` (Postgres) para persistir chaves e gasto |
| [0007](docs/adr/0007-resiliencia-timeout-retry.md) | software | timeout por destino e retry 1× com backoff no gateway; `max_retries=0` no SDK; orçamento de latência no app |
| [0008](docs/adr/0008-leitura-da-metrica.md) | software | leitura da Main Sequence; `schemas` declarado estável por natureza |
| [0009](docs/adr/0009-tarefas-assincronas-em-memoria.md) | software | tarefas da F3 em `asyncio` no próprio app, estado em memória atrás da porta `JobStore` |

Plano de refatoração, piloto, revisão e handoff para o agente: [`docs/refactoring-plan.md`](docs/refactoring-plan.md).
