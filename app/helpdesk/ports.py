"""Portas da aplicação: o que as features precisam do mundo externo, sem saber quem entrega.

As exceções fazem parte do contrato das portas: é o que uma feature pode esperar de volta.
"""

from datetime import date
from typing import Protocol

from .schemas import Ticket


class LanguageModel(Protocol):
    """Executa uma tarefa numa capacidade lógica de IA (o modelo físico é problema do gateway)."""

    async def complete(self, capability: str, task: str, content: str) -> str: ...


class TicketRepository(Protocol):
    """Fonte dos tickets do helpdesk."""

    def in_period(self, start: date, end: date) -> list[Ticket]: ...


class InvalidModelOutput(Exception):
    """O modelo respondeu, mas fora do contrato da feature."""
