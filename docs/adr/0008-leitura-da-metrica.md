# 0008. Ler a Main Sequence com critério e declarar `schemas` como estável por natureza

- Status: aceita
- Data: 2026-12-05
- Nível: software

## Contexto

A régua fixa do desafio (requisito 3) é implementada em `metrics/coupling.py`: componente = módulo `.py` de `app/helpdesk/` (sem `__init__.py`); Ca/Ce = imports internos; I = Ce/(Ce+Ca); A = classes `Protocol`/`ABC` ÷ classes; D = |A+I−1|. Um componente está na zona de dor quando A < 0,5, I < 0,5 e D ≥ 0,5.

Resultado na `main` (`metrics/results/main.csv`):

| componente | ca | ce | i | a | d |
|---|---|---|---|---|---|
| schemas | 8 | 0 | 0.00 | 0.00 | **1.00** |
| ports | 8 | 1 | 0.11 | 0.50 | 0.39 |
| adapters.gateway | 1 | 1 | 0.50 | 0.00 | 0.50 |
| demais (features, adapters, main) | ≤1 | — | ≥0.67 | 0.00 | ≤0.33 |

## Opções consideradas

1. Mudar o código para tirar `schemas` da zona (por exemplo, transformar modelos pydantic em Protocols, ou criar imports artificiais). Seria desenhar o código em função da fórmula.
2. Declarar `schemas` como estável por natureza, com justificativa.

## Decisão

Opção 2. **Exceção declarada: `schemas`.**

Justificativa: `schemas.py` contém só **tipos de valor** (pydantic): o contrato HTTP das quatro features (`TicketInput`, `Classification`, `OrderData`, `PeriodInput`, `Topic`, `TopicsReport`, `ReplySuggestion`), mais `Ticket` e `ReportJob`. Não tem comportamento, I/O nem dependência interna. Os campos e os valores permitidos são fixados pelo enunciado ("As quatro features são fixas no que recebem e no resultado que produzem"). Ser muito usado e concreto é o esperado de um tipo de valor; a dor só existiria se ele mudasse com frequência, e ele não mudou entre v1, v2 e main, exceto por acréscimos.

Não são exceção (e não estão na zona): o componente que chama o gateway (`adapters.gateway`, I=0,50) e os componentes das features (I=0,67).

Leituras complementares:

- `ports` (A=0,50) mistura Protocols e as exceções do contrato das portas (`InvalidModelOutput`, `ModelUnavailable`, `QuotaExceeded`). As exceções são concretas por natureza e fazem parte da interface; a porta continua estável (I=0,11) e próxima da Main Sequence (D=0,39).
- `adapters.gateway` e `adapters.*` herdam explicitamente da porta (`class GatewayLanguageModel(LanguageModel)`). O import é real: o adaptador declara qual contrato implementa e usa as exceções da porta para traduzir erros do SDK. Não é um import para mexer no número.
- `main` (I=1, A=0) é o ponto de composição: o componente mais instável por definição, e o único que conhece os concretos.

## Consequências

- Se `schemas` passar a ter comportamento ou dependências, a exceção cai e ele precisa ser revisto.
- Critério de pronto da refatoração: nenhum componente na zona de dor exceto `schemas`.

## Evidência

```
python metrics/coupling.py app/helpdesk main     # gera metrics/results/main.csv e main.png
```
