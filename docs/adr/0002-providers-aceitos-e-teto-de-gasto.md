# 0002. Aceitar dois providers intercambiáveis e limitar o gasto mensal com IA do helpdesk

- Status: aceita
- Data: 2026-12-05
- Nível: corporativa

## Contexto

Na última instabilidade de um provider, metade do helpdesk parou junto: as features da Anthropic (F2 e F3) caíram, e as da OpenAI continuaram de pé. Ninguém tinha decidido de quais providers a empresa depende nem quanto ela aceita gastar com IA no atendimento. Cada feature foi parar num provider porque "funcionou melhor no teste".

Fatos do provider simulado (provider-fake/README.md): os modelos `large` dos dois providers são equivalentes (mesma saída para a mesma entrada), e os preços são de US$ 2,50 / 10,00 (gpt-fake-large) e US$ 3,00 / 15,00 (claude-fake-large) por 1M de tokens de entrada / saída.

## Opções consideradas

1. Um provider único homologado (mais simples de contratar, mas cada instabilidade dele derruba o helpdesk inteiro).
2. Dois providers homologados, com dados de atendimento autorizados nos dois e uso intercambiável para as mesmas capacidades.
3. Sem política: cada time escolhe (é o estado da v1).

## Decisão

Opção 2. **Política corporativa:**

1. Os providers aceitos para o helpdesk são OpenAI e Anthropic. Toda capacidade de IA do helpdesk tem destino equivalente nos dois (fallback técnico, ADR 0005), para que a indisponibilidade de um não pare o atendimento.
2. **Teto de gasto do helpdesk com IA: US$ 50 a cada 30 dias**, aplicado no gateway como `max_budget` + `budget_duration` da chave da aplicação (ADR 0006). Estourado o teto, o gateway recusa as chamadas, e as features respondem com erro explícito (429) em vez de gerar custo não aprovado.
3. Usar modelo mais fraco é decisão de produto por feature (ADR 0005), não de infraestrutura.

A conta que sustenta o teto: um relatório mensal F3 custa cerca de 34 chamadas × (6.100 tokens de entrada × US$ 3/M + 360 de saída × US$ 15/M) ≈ **US$ 0,81**. Uma sugestão F2 custa cerca de 606 tokens de saída × US$ 15/M ≈ **US$ 0,009**. F1 e F4 custam menos de US$ 0,0002 cada. US$ 50 cobrem, por exemplo, 30 relatórios e mais de 2.000 sugestões por mês, com folga para o volume da loja (5.000 tickets em agosto).

## Consequências

- O gasto deixa de ser descoberto na fatura e passa a ser limitado antes da chamada.
- Contratos e revisão de privacidade passam a ser necessários com os dois providers.
- Mudar o teto é uma decisão da diretoria registrada aqui. Tecnicamente, é uma linha em `gateway/keys.json`.

## Evidência

`gateway/keys.json` (chave `helpdesk-app`: `"max_budget": 50.0, "budget_duration": "30d"`) e `gateway/config.yaml` (cada capacidade com `.fallback` no outro provider). A recusa por orçamento é demonstrada no roteiro de governança do README.
