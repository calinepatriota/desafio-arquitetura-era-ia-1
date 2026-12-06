"""Portas da aplicação: o que as features precisam do mundo externo, sem saber quem entrega.

As exceções fazem parte do contrato das portas: é o que uma feature pode esperar de volta.
"""

from collections.abc import AsyncIterator
from datetime import date
from typing import Protocol

from .schemas import ReportJob, Ticket


class LanguageModel(Protocol):
    """Executa uma tarefa numa capacidade lógica de IA (o modelo físico é problema do gateway).

    `timeout_s` é o orçamento de latência de quem chama: estourou, levanta ModelUnavailable.
    """

    async def complete(self, capability: str, task: str, content: str, timeout_s: float) -> str: ...

    def stream(self, capability: str, task: str, content: str,
               first_chunk_timeout_s: float, idle_timeout_s: float) -> AsyncIterator[str]: ...


class TicketRepository(Protocol):
    """Fonte dos tickets do helpdesk."""

    def in_period(self, start: date, end: date) -> list[Ticket]: ...


class JobStore(Protocol):
    """Estado das tarefas assíncronas (Asynchronous Request-Reply)."""

    def save(self, job: ReportJob) -> None: ...

    def get(self, job_id: str) -> ReportJob | None: ...


class InvalidModelOutput(Exception):
    """O modelo respondeu, mas fora do contrato da feature."""


class ModelUnavailable(Exception):
    """Nenhum destino da capacidade respondeu a tempo (primário, fallback técnico e, se houver, fraco)."""


class QuotaExceeded(ModelUnavailable):
    """O gateway recusou a chamada por orçamento ou limite de requisições."""
