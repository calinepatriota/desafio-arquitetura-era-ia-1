"""Único ponto da aplicação que fala com o AI Gateway (API compatível com OpenAI)."""

from openai import AsyncOpenAI

from .. import config
from ..ports import LanguageModel


class GatewayLanguageModel(LanguageModel):
    def __init__(self, base_url: str = config.GATEWAY_URL, api_key: str = config.GATEWAY_API_KEY):
        # Retries e fallback ficam no gateway: o SDK não repete nada (senão as tentativas se multiplicam).
        self._client = AsyncOpenAI(base_url=base_url, api_key=api_key,
                                   timeout=config.GATEWAY_TIMEOUT_S, max_retries=0)

    async def complete(self, capability: str, task: str, content: str) -> str:
        response = await self._client.chat.completions.create(
            model=capability,
            messages=[{"role": "user", "content": f"TASK: {task}\n{content}"}],
        )
        return response.choices[0].message.content
