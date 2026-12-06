# Plano de refatoração: de `v1-coupled` a `v2-decoupled`

Juízes da refatoração, os dois determinísticos:

- **Comportamento:** `tests/characterization/` (19 testes pela borda, corpo das respostas fixado). A suíte não pode ser alterada.
- **Estrutura:** `metrics/coupling.py`, com a régua do requisito 3.

## 1. Ponto de partida (v1-coupled)

| componente | ca | ce | i | a | d | leitura |
|---|---|---|---|---|---|---|
| config | 6 | 0 | 0.00 | 0.00 | **1.00** | zona de dor: todo mundo depende dele, e ele guarda o que mais muda (modelo, provider, chave) |
| schemas | 5 | 0 | 0.00 | 0.00 | **1.00** | zona de dor pela fórmula, mas são tipos de valor do contrato HTTP |
| llm | 4 | 1 | 0.20 | 0.00 | **0.80** | zona de dor: SDKs concretos de 2 providers, usados por 4 features |
| tickets | 1 | 1 | 0.50 | 0.00 | 0.50 | na fronteira |
| classification / extraction / suggestion | 1 | 3 | 0.75 | 0.00 | 0.25 | chamam `llm.call_openai`/`call_anthropic` e leem `config.*_MODEL` |
| report | 1 | 4 | 0.80 | 0.00 | 0.20 | idem, mais `tickets` |
| main | 0 | 5 | 1.00 | 0.00 | 0.00 | ok |

As features dependem do que é concreto e volátil (`llm` e `config`), e não de uma abstração. A instabilidade de verdade (trocar modelo ou provider) está justamente nos componentes que a métrica marca como estáveis e concretos.

## 2. Plano original

| alvo | estratégia | resultado esperado |
|---|---|---|
| `llm` | **inverter a dependência**: criar a porta `ports.LanguageModel` (`typing.Protocol`, A=1) e mover a implementação concreta para `adapters.gateway`, que fala só com o AI Gateway (cliente OpenAI-compatível) usando nomes lógicos | `llm` deixa de existir; `ports` fica estável e abstrato; o adaptador fica instável e concreto |
| `config` | **reduzir Ca**: tirar as credenciais, as base URLs e os nomes de modelos físicos (que vão para o gateway) e manter um `config` enxuto com a URL e a chave do gateway e os nomes das capacidades | `config` menor e com menos dependentes |
| features | **compor em vez de chamar funções globais**: cada feature vira uma classe que recebe a porta no construtor (`Classifier(model)`) | features dependem só de `ports` e `schemas` |
| `tickets` | manter | — |
| `schemas` | manter: tipos de valor | exceção declarada no ADR da métrica |

**Critério de pronto (métrica + testes):**

1. Nenhum componente na zona de dor (A < 0,5, I < 0,5 e D ≥ 0,5), exceto os declarados no ADR 0008 como estáveis por natureza.
2. Nenhuma feature importa o componente que chama o gateway; o Ce das features é `{ports, schemas}`.
3. O cliente HTTP/SDK do gateway existe em um único componente, importado só por `main`.
4. `grep -rE "gpt-fake|claude-fake|FAKE_" app/` vazio.
5. Suíte de caracterização verde, sem alteração.

## 3. Piloto: `classification`

Escolhida por ser a feature mais simples (saída curta e validada), o que permite isolar o efeito da porta e do gateway.

O que foi feito (commit `refactor(piloto): ...`): criação de `ports.py` (`LanguageModel` + `InvalidModelOutput`), `adapters/gateway.py` (AsyncOpenAI → gateway, `max_retries=0`), `Classifier(model)` e um `config.py` enxuto com `GATEWAY_URL`, `GATEWAY_API_KEY` e `CLASSIFICATION_CAPABILITY`. As outras três features continuaram no `llm`.

| componente | antes do piloto (v1) | depois do piloto |
|---|---|---|
| classification | ca=1 ce=3 i=0.75 d=0.25 | ca=1 ce=3 i=0.75 d=0.25 |
| config | ca=6 ce=0 d=1.00 | **ca=7** ce=0 d=1.00 |
| llm | ca=4 ce=1 i=0.20 d=0.80 | ca=3 ce=1 i=0.25 d=0.75 |
| ports | — | ca=3 ce=0 i=0.00 a=0.50 d=0.50 |
| adapters.gateway | — | ca=1 ce=2 i=0.67 d=0.33 |

Testes de F1: 7/7 verdes. `/admin/calls` mostra `gpt-fake-large classify` chegando pelo gateway.

**O que a medição mostrou:** o comportamento estava preservado, mas a estrutura não melhorou onde importava. `classification` continuou com Ce=3, porque trocou `llm` por `ports` e manteve `config`. O `config` **piorou** (Ca 6 → 7), porque agora o adaptador também lia dele. Um "config enxuto" continua sendo um módulo concreto, sem dependências e importado por todos, ou seja, a zona de dor por definição. E ele mistura duas coisas de natureza diferente: dados de ambiente (URL e chave do gateway) e contrato da feature (o nome da capacidade).

## 4. Revisão do plano (depois do piloto)

| alvo | plano original | plano revisado | por quê |
|---|---|---|---|
| `config` | reduzir Ca mantendo o módulo | **eliminar**: o ambiente é lido no ponto de composição (`main.py`) e injetado por construtor; o nome da capacidade vira constante `CAPABILITY` em cada feature | o piloto mostrou Ca subindo; quem precisa do ambiente é só quem monta os objetos. O nome lógico é contrato da feature com a infraestrutura (estável) e não configuração: o que muda, o modelo físico, mora no gateway |
| `adapters.gateway` | lê `config` | recebe `base_url`, `api_key`, `timeout_s` e `max_output_tokens` no construtor | o adaptador deixa de ser dependente de um módulo global |
| `tickets` | manter | **porta `TicketRepository` + `adapters.ticket_file`**, devolvendo o tipo de valor `schemas.Ticket` | `report` dependia da leitura concreta do arquivo e de `config.TICKETS_FILE`. Com a porta, `report` só conhece `ports` e `schemas`, e o caminho do arquivo vem do ambiente |
| erros HTTP | features levantam `HTTPException` | features levantam exceções de domínio (`InvalidModelOutput`, `InvalidPeriod`); `main` traduz para 502/422 com o mesmo `detail` | as features deixam de conhecer HTTP; o mapeamento fica no ponto de composição |

## 5. Handoff para o agente

**Agente:** Claude Code (Claude Opus), rodando no terminal com acesso ao repositório e ao compose.

**O que foi entregue ao agente:**

- O enunciado e as restrições: o `app/` evolui sem ser reescrito, mesmas rotas, mesmos modos de resposta, um large por trás de cada capacidade.
- O comando dos juízes: `.venv/bin/pytest tests/characterization -q` e `python metrics/coupling.py app/helpdesk <nome>`.
- O critério de pronto da seção 2 e, depois do piloto, o plano revisado da seção 4.
- A regra de que a suíte de caracterização **não pode ser editada**. Um teste vermelho significa que o código está errado, não o teste.

**Como foi o ciclo:**

1. O agente propôs e aplicou o piloto. Ele foi aceito pelos testes (F1 verde) e **rejeitado como desenho final** pela métrica (config com Ca 7). Isso gerou a revisão.
2. Com o plano revisado, o agente aplicou a mudança nas quatro features de uma vez. Antes de aceitar:
   - **Testes:** 19/19 verdes contra o compose, com as respostas idênticas às goldens (o que também prova que o gateway continua servindo modelos large).
   - **Métrica:** o único componente na zona de dor é `schemas` (exceção declarada); `adapters.gateway` tem Ca=1 (só `main`); as features têm Ce=2 (`ports`, `schemas`).
   - **Greps:** nenhum `gpt-fake`, `claude-fake` ou `FAKE_` em `app/`; `docker compose exec app env` sem chaves de provider.
3. Pontos em que a saída do agente foi corrigida:
   - O adaptador passou a enviar `max_tokens=2000` em todas as capacidades (a v1 só enviava na Anthropic). A mudança foi aceita porque nenhuma saída chega perto desse limite (a maior, `suggest`, tem cerca de 600 tokens), o que a suíte confirma pelo corpo idêntico.
   - O timeout do cliente ficou em 600 s na v2 para **não mudar comportamento** (é o padrão do SDK na v1). O timeout explícito e curto entra na `main`, junto com a mudança de contrato.
   - O SDK ficou com `max_retries=0`: retries só no gateway, para não multiplicar tentativas.

## 6. Resultado (v2-decoupled)

| componente | ca | ce | i | a | d |
|---|---|---|---|---|---|
| adapters.gateway | 1 | 1 | 0.50 | 0.00 | 0.50 |
| adapters.ticket_file | 1 | 2 | 0.67 | 0.00 | 0.33 |
| classification / extraction / suggestion / report | 1 | 2 | 0.67 | 0.00 | 0.33 |
| main | 0 | 8 | 1.00 | 0.00 | 0.00 |
| ports | 7 | 1 | 0.12 | 0.67 | 0.21 |
| schemas | 7 | 0 | 0.00 | 0.00 | 1.00 (estável por natureza, ADR 0008) |

Critério de pronto: os itens 1 a 5 foram cumpridos. A evolução seguinte (main: modos de execução, resiliência e governança) está descrita nos ADRs 0004 a 0007, e a medição final está em `metrics/results/main.csv`.
