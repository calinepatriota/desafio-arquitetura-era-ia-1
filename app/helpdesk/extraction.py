import json
import re

from .ports import InvalidModelOutput, LanguageModel
from .schemas import OrderData, TicketInput

CAPABILITY = "helpdesk-extract"
ORDER_FORMAT = re.compile(r"^#\d{6}$")


class OrderExtractor:
    def __init__(self, model: LanguageModel, timeout_s: float):
        self._model = model
        self._timeout_s = timeout_s

    async def extract(self, ticket: TicketInput) -> OrderData:
        text = await self._model.complete(CAPABILITY, "extract", ticket.text, self._timeout_s)
        data = json.loads(text)
        order_number = data.get("order_number")
        if order_number is not None and not ORDER_FORMAT.match(order_number):
            raise InvalidModelOutput("Número de pedido em formato inválido")
        return OrderData(ticket_id=ticket.ticket_id, order_number=order_number,
                         product=data.get("product"))
