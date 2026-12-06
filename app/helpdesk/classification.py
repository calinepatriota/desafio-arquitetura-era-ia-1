import json

from .ports import InvalidModelOutput, LanguageModel
from .schemas import Classification, TicketInput

CAPABILITY = "helpdesk-classify"
CATEGORIES = {"delivery", "payment", "exchange_return", "product_defect", "other"}
PRIORITIES = {"low", "medium", "high"}


class Classifier:
    def __init__(self, model: LanguageModel, timeout_s: float):
        self._model = model
        self._timeout_s = timeout_s

    async def classify(self, ticket: TicketInput) -> Classification:
        text = await self._model.complete(CAPABILITY, "classify", ticket.text, self._timeout_s)
        data = json.loads(text)
        if data.get("category") not in CATEGORIES or data.get("priority") not in PRIORITIES:
            raise InvalidModelOutput("Classificação fora dos valores permitidos")
        return Classification(ticket_id=ticket.ticket_id, **data)
