"""Tickets lidos de um arquivo JSONL (um JSON por linha)."""

import json
from datetime import date, datetime

from ..ports import TicketRepository
from ..schemas import Ticket


class JsonlTicketRepository(TicketRepository):
    def __init__(self, path: str):
        self._path = path

    def in_period(self, start: date, end: date) -> list[Ticket]:
        selected = []
        with open(self._path, encoding="utf-8") as file:
            for line in file:
                raw = json.loads(line)
                day = datetime.fromisoformat(raw["created_at"]).date()
                if start <= day <= end:
                    selected.append(Ticket(id=raw["id"], text=raw["text"]))
        return selected
