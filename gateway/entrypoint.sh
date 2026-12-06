#!/bin/sh
# Sobe o LiteLLM e, quando ele estiver pronto, cria as chaves virtuais (sem passo manual).
# O healthcheck do serviço só passa depois que as chaves existem (/tmp/keys-ready).
set -e
rm -f /tmp/keys-ready
litellm --config /gateway/config.yaml --port 4000 &
PID=$!
python /gateway/bootstrap_keys.py && touch /tmp/keys-ready
wait $PID
