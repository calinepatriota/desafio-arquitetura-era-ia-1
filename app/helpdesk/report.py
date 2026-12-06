import json

from .ports import LanguageModel, TicketRepository
from .schemas import PeriodInput, Topic, TopicsReport

CAPABILITY = "helpdesk-topics"


class InvalidPeriod(ValueError):
    pass


class TopicsReporter:
    def __init__(self, model: LanguageModel, tickets: TicketRepository, tickets_per_call: int):
        self._model = model
        self._tickets = tickets
        self._tickets_per_call = tickets_per_call

    async def topics(self, period: PeriodInput) -> TopicsReport:
        if period.start > period.end:
            raise InvalidPeriod("A data inicial é posterior à data final")

        selected = self._tickets.in_period(period.start, period.end)

        # O mês inteiro não cabe numa chamada: processa em lotes, um depois do outro.
        totals: dict[str, dict] = {}
        for first in range(0, len(selected), self._tickets_per_call):
            batch = selected[first:first + self._tickets_per_call]
            content = "\n".join(f"[{t.id}] {t.text}" for t in batch)
            answer = json.loads(await self._model.complete(CAPABILITY, "topics", content))
            for item in answer["topics"]:
                current = totals.setdefault(item["topic"], {"count": 0, "examples": []})
                current["count"] += item["count"]
                current["examples"] = (current["examples"] + item["examples"])[:3]

        items = [Topic(topic=name, **data) for name, data in totals.items()]
        items.sort(key=lambda t: (-t.count, t.topic))
        return TopicsReport(start=period.start, end=period.end, total_tickets=len(selected),
                            topics=items)
