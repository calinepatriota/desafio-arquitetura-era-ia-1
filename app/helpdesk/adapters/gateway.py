"""Único ponto da aplicação que fala com o AI Gateway (API compatível com OpenAI).

Só o ponto de composição (main.py) importa este módulo; as features dependem da porta LanguageModel.
Retries e fallback moram no gateway (gateway/config.yaml). Aqui o SDK tem max_retries=0, para as
tentativas não se multiplicarem, e cada chamada carrega o timeout de quem chama.
"""

import asyncio
from collections.abc import AsyncIterator

import openai
from openai import AsyncOpenAI

from ..ports import LanguageModel, ModelUnavailable, QuotaExceeded


def _translate(error: Exception) -> ModelUnavailable:
    if isinstance(error, openai.RateLimitError):
        return QuotaExceeded(f"Gateway recusou a chamada: {_message(error)}")
    if isinstance(error, (openai.APITimeoutError, asyncio.TimeoutError, TimeoutError)):
        return ModelUnavailable("O modelo não respondeu dentro do tempo limite")
    if isinstance(error, openai.APIStatusError):
        return ModelUnavailable(f"Nenhum modelo disponível para a capacidade (gateway {error.status_code})")
    return ModelUnavailable(f"Falha ao falar com o gateway: {type(error).__name__}")


def _message(error: openai.APIStatusError) -> str:
    body = error.body if isinstance(error.body, dict) else {}
    return str(body.get("message") or error.message)[:200]


class GatewayLanguageModel(LanguageModel):
    def __init__(self, base_url: str, api_key: str, max_output_tokens: int):
        self._client = AsyncOpenAI(base_url=base_url, api_key=api_key, max_retries=0)
        self._max_output_tokens = max_output_tokens

    def _messages(self, task: str, content: str) -> list[dict]:
        return [{"role": "user", "content": f"TASK: {task}\n{content}"}]

    async def complete(self, capability: str, task: str, content: str, timeout_s: float) -> str:
        try:
            response = await asyncio.wait_for(
                self._client.chat.completions.create(
                    model=capability, max_tokens=self._max_output_tokens,
                    messages=self._messages(task, content), timeout=timeout_s),
                timeout=timeout_s)
        except (openai.OpenAIError, asyncio.TimeoutError) as error:
            raise _translate(error) from error
        return response.choices[0].message.content

    async def stream(self, capability: str, task: str, content: str,
                     first_chunk_timeout_s: float, idle_timeout_s: float) -> AsyncIterator[str]:
        try:
            response = await asyncio.wait_for(
                self._client.chat.completions.create(
                    model=capability, max_tokens=self._max_output_tokens, stream=True,
                    messages=self._messages(task, content), timeout=first_chunk_timeout_s),
                timeout=first_chunk_timeout_s)
            chunks = response.__aiter__()
            timeout = first_chunk_timeout_s
            while True:
                try:
                    chunk = await asyncio.wait_for(chunks.__anext__(), timeout=timeout)
                except StopAsyncIteration:
                    return
                timeout = idle_timeout_s
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except (openai.OpenAIError, asyncio.TimeoutError) as error:
            raise _translate(error) from error
