# 0003. Expor capacidades lógicas por feature e mapear para modelos físicos só no gateway

- Status: aceita
- Data: 2026-12-05
- Nível: solução

## Contexto

Na v1, `config.py` tinha `CLASSIFICATION_MODEL = "gpt-fake-large"` e equivalentes, e `llm.py` tinha uma função por provider (`call_openai`, `call_anthropic`). A feature sabia o provider, o formato da API e o modelo. O diagnóstico mostrou que trocar `CLASSIFICATION_MODEL` por `gpt-fake-mini` exigiu `docker compose up -d --build app`: depois de um `restart`, a chamada ainda foi para `gpt-fake-large`.

As quatro tarefas têm necessidades diferentes: F4 não tolera o mini (ADR 0005), F2 é longa e em streaming, F3 tem entrada de cerca de 6 mil tokens por lote.

## Opções consideradas

1. Um nome lógico por tamanho (`smart`, `fast`), compartilhado pelas features.
2. Um nome lógico por capacidade de negócio (uma por feature), com a cadeia de destinos própria de cada uma.
3. Expor os modelos físicos pelo gateway e deixar a feature escolher (só move a string de lugar).

## Decisão

Opção 2. A aplicação conhece só estes nomes (constante `CAPABILITY` em cada feature):

| capacidade lógica | feature | primário | fallback técnico | fraco |
|---|---|---|---|---|
| `helpdesk-classify` | F1 | `gpt-fake-large` (openai) | `claude-fake-large` | `gpt-fake-mini` |
| `helpdesk-suggest` | F2 | `claude-fake-large` (anthropic) | `gpt-fake-large` | `claude-fake-mini` |
| `helpdesk-topics` | F3 | `claude-fake-large` (anthropic) | `gpt-fake-large` | `claude-fake-mini` |
| `helpdesk-extract` | F4 | `gpt-fake-large` (openai) | `claude-fake-large` | — (falha explícita) |

Os primários mantêm o provider que cada feature usava na v1 (com isso o comportamento da v2 ficou idêntico e a carga fica dividida entre os dois). No gateway, os destinos alternativos são os grupos `<capacidade>.fallback` e `<capacidade>.weak`, ligados pela lista `router_settings.fallbacks`.

Uma capacidade por feature, e não por tamanho, porque a política de fallback e o orçamento de latência são da feature: com um `fast` compartilhado, não daria para negar o mini à F4 e permiti-lo à F1.

O nome lógico é contrato estável entre a feature e a infraestrutura. Por isso ele vive como constante na feature e não em configuração, enquanto o modelo físico, que é o que muda, vive no gateway (revisão do plano, `docs/refactoring-plan.md` §4).

## Consequências

- Trocar um modelo é uma edição em `gateway/config.yaml` mais `docker compose restart gateway` (README, "Troca de modelo").
- Cada capacidade nova exige uma entrada no gateway; esquecê-la gera 400 do gateway e 503 na feature.
- Os grupos `.fallback` e `.weak` existem no gateway, mas a chave da aplicação só tem permissão para os quatro nomes primários (`models` em `gateway/keys.json`).

## Evidência

```
grep -rn "CAPABILITY = " app/helpdesk/
grep -n "model_name" gateway/config.yaml
```
