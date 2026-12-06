import json

from .ports import InvalidModelOutput, LanguageModel
from .schemas import Classification, TicketInput

CAPABILITY = "helpdesk-classify"
CATEGORIES = {"delivery", "payment", "exchange_return", "product_defect", "other"}
PRIORITIES = {"low", "medium", "high"}


class Classifier:
    def __init__(self, model: LanguageModel):
        self._model = model

    async def classify(self, ticket: TicketInput) -> Classification:
        text = await self._model.complete(CAPABILITY, "classify", ticket.text)
        data = json.loads(text)
        if data.get("category") not in CATEGORIES or data.get("priority") not in PRIORITIES:
            raise InvalidModelOutput("Classificação fora dos valores permitidos")
        return Classification(ticket_id=ticket.ticket_id, **data)
