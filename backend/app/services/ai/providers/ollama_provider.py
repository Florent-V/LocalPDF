import httpx
from fastapi import HTTPException

from app.services.ai.providers.base import (
    AIProvider,
    unreadable_answer,
    upstream_error,
    validate_base_url,
)


class OllamaProvider(AIProvider):
    def __init__(self, base_url: str, model: str):
        super().__init__(model)
        base_url = base_url.rstrip("/")
        validate_base_url(base_url)
        self.base_url = base_url

    async def complete(self, system_prompt: str, user_prompt: str) -> str:
        url = f"{self.base_url}/api/generate"
        payload = {
            "model": self.model,
            "prompt": f"{system_prompt}\n\n{user_prompt}",
            "stream": False,
        }
        async with httpx.AsyncClient(timeout=300) as client:
            try:
                response = await client.post(url, json=payload)
                response.raise_for_status()
                return response.json()["response"].strip()
            except httpx.RequestError as exc:
                raise HTTPException(
                    status_code=503,
                    detail="Impossible de contacter le serveur Ollama configuré.",
                ) from exc
            except httpx.HTTPStatusError as exc:
                raise upstream_error("Ollama", exc.response.status_code) from exc
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                raise unreadable_answer("Ollama") from exc
