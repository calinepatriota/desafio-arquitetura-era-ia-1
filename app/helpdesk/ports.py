"""Portas da aplicação: o que as features precisam do mundo externo, sem saber quem entrega."""

from typing import Protocol


class LanguageModel(Protocol):
    """Executa uma tarefa numa capacidade lógica de IA (o modelo físico é problema do gateway)."""

    async def complete(self, capability: str, task: str, content: str) -> str: ...


class InvalidModelOutput(Exception):
    """O modelo respondeu, mas fora do contrato da feature."""
