"""Único ponto da aplicação que fala com o AI Gateway (API compatível com OpenAI).

Só o ponto de composição (main.py) importa este módulo; as features dependem da porta LanguageModel.
"""

from openai import AsyncOpenAI

from ..ports import LanguageModel


class GatewayLanguageModel(LanguageModel):
    def __init__(self, base_url: str, api_key: str, timeout_s: float, max_output_tokens: int):
        # Retries e fallback ficam no gateway: o SDK não repete nada (senão as tentativas se multiplicam).
        self._client = AsyncOpenAI(base_url=base_url, api_key=api_key, timeout=timeout_s, max_retries=0)
        self._max_output_tokens = max_output_tokens

    async def complete(self, capability: str, task: str, content: str) -> str:
        response = await self._client.chat.completions.create(
            model=capability,
            max_tokens=self._max_output_tokens,
            messages=[{"role": "user", "content": f"TASK: {task}\n{content}"}],
        )
        return response.choices[0].message.content
