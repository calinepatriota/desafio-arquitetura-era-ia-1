from collections.abc import AsyncIterator

from .ports import LanguageModel
from .schemas import TicketInput

CAPABILITY = "helpdesk-suggest"


class ReplySuggester:
    """Sugestão de resposta entregue aos poucos: o atendente começa a ler no primeiro trecho."""

    def __init__(self, model: LanguageModel, first_chunk_timeout_s: float, idle_timeout_s: float):
        self._model = model
        self._first_chunk_timeout_s = first_chunk_timeout_s
        self._idle_timeout_s = idle_timeout_s

    def suggest(self, ticket: TicketInput) -> AsyncIterator[str]:
        return self._model.stream(CAPABILITY, "suggest", ticket.text,
                                  self._first_chunk_timeout_s, self._idle_timeout_s)
