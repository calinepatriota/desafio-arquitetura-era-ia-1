from .ports import LanguageModel
from .schemas import ReplySuggestion, TicketInput

CAPABILITY = "helpdesk-suggest"


class ReplySuggester:
    def __init__(self, model: LanguageModel):
        self._model = model

    async def suggest(self, ticket: TicketInput) -> ReplySuggestion:
        text = await self._model.complete(CAPABILITY, "suggest", ticket.text)
        return ReplySuggestion(ticket_id=ticket.ticket_id, suggestion=text)
