import os

# Gateway de IA: a aplicação só conhece a URL do gateway, a chave virtual dela e nomes lógicos.
GATEWAY_URL = os.environ.get("GATEWAY_URL", "http://gateway:4000/v1")
GATEWAY_API_KEY = os.environ.get("GATEWAY_API_KEY", "")
GATEWAY_TIMEOUT_S = 60

CLASSIFICATION_CAPABILITY = "helpdesk-classify"

# Ainda não migrados no piloto:
OPENAI_API_KEY = os.environ["FAKE_OPENAI_KEY"]
ANTHROPIC_API_KEY = os.environ["FAKE_ANTHROPIC_KEY"]

OPENAI_BASE_URL = "http://provider-fake:8090/openai/v1"
ANTHROPIC_BASE_URL = "http://provider-fake:8090/anthropic"

EXTRACTION_MODEL = "gpt-fake-large"
SUGGESTION_MODEL = "claude-fake-large"
REPORT_MODEL = "claude-fake-large"

MAX_OUTPUT_TOKENS = 2000

TICKETS_FILE = "/data/tickets.jsonl"
TICKETS_PER_CALL = 150
