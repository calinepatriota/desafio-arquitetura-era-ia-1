# 0001. Colocar um AI Gateway self-hosted (LiteLLM Proxy) entre a aplicação e os providers

- Status: aceita
- Data: 2026-12-05
- Nível: solução

## Contexto

Na v1, cada feature chamava o SDK do provider diretamente (`app/helpdesk/llm.py`), com as chaves dos providers em `config.py` e os nomes dos modelos no código. As consequências medidas no diagnóstico (README, "Diagnóstico da v1") foram:

- trocar de modelo exigiu editar `config.py` e reconstruir a imagem do app (`restart` não bastou);
- com a Anthropic em `error_500`, F2 e F3 caíram, e cada pedido gerou 3 chamadas (padrão do SDK: `max_retries=2`);
- com a Anthropic em `timeout`, F2 terminou em 504 na borda aos 30 s, porque o timeout padrão do SDK é 600 s.

Pela métrica, `llm` (D=0,80) e `config` (D=1,00) estavam na zona de dor: eram concretos, todo mundo dependia deles e guardavam exatamente o que mais muda.

## Opções consideradas

1. Manter os SDKs no app e criar uma camada própria de roteamento, retry e fallback (biblioteca interna).
2. AI Gateway self-hosted (LiteLLM Proxy) como serviço `gateway` no compose, falando o formato OpenAI com a aplicação.
3. Gateway SaaS. Descartado pela restrição do desafio: o avaliador precisa subir tudo localmente.

## Decisão

Opção 2: LiteLLM Proxy `ghcr.io/berriai/litellm:v1.102.1`, como serviço `gateway`, com a configuração versionada em `gateway/`.

- **Posição:** `app → gateway → provider-fake`. A aplicação só fala com `http://gateway:4000/v1`, usando uma chave virtual do gateway (`GATEWAY_API_KEY`) e nomes lógicos de capacidade (ADR 0003).
- **Um único componente** fala com o gateway: `app/helpdesk/adapters/gateway.py`, que implementa a porta `ports.LanguageModel` e é importado só por `main.py` (o ponto de composição).
- **No gateway:** credenciais dos providers, mapeamento capacidade → modelo físico, preços, timeout por destino, retry com backoff, fallback técnico e com modelo fraco (ADRs 0005 e 0007), chaves virtuais, orçamento e limite de requisições (ADR 0006).
- **Na aplicação:** o orçamento de latência de cada feature (timeout de quem chama) e o modo de execução (ADR 0004).

O LiteLLM foi escolhido porque já entrega fallback entre deployments, retry policy por tipo de erro, chaves virtuais com `max_budget` e `rpm_limit` e preço por token configurável, tudo declarativo. Isso evita escrever e operar a opção 1.

## Consequências

- Trocar o modelo de uma capacidade passa a ser uma edição em `gateway/config.yaml` seguida de `docker compose restart gateway`. O app não é reconstruído nem reiniciado.
- As chaves dos providers saem do app: o serviço `app` recebe só `GATEWAY_URL` e `GATEWAY_API_KEY`.
- Passa a existir um ponto único de falha a operar (o gateway) e um banco para as chaves e o gasto (ADR 0006). O gateway leva cerca de 10 s para reiniciar; nesse intervalo, a aplicação responde 503 explícito.
- Limitação do LiteLLM encontrada: o fallback não acontece depois que o stream começou. Um `midstream_error` chega à aplicação como erro no meio do stream, e a aplicação o transforma em `event: error` (ADR 0004).

## Evidência

```
grep -rE "gpt-fake|claude-fake" app/           # vazio
docker compose exec app env | grep -i fake     # vazio
curl -s localhost:8090/admin/calls?last=1      # o modelo físico só aparece aqui, escolhido pelo gateway
```
