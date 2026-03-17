"""
Nano Banana Image Generation Service

Proxies image generation requests to Gemini Image Generation API.
Supports direct forwarding of Gemini API format requests (contents + generationConfig).
Preserves thoughtSignature for multi-turn editing continuity.
"""

from dataclasses import dataclass
from typing import Any, Optional

import httpx

from app.config import settings
from app.core.logger import logger


@dataclass
class NanaBananaRequest:
    """Request body forwarded to Gemini API"""

    model: str
    contents: list[dict[str, Any]]
    generation_config: dict[str, Any]


@dataclass
class NanaBananaResponse:
    """Raw response from Gemini API"""

    raw: dict[str, Any]


class NanaBananaService:
    """
    Nano Banana Image Generation Service

    Forwards Gemini API format requests to the configured Nano Banana endpoint.
    Operates as a stateless proxy — the caller is responsible for conversation history.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
    ):
        self.base_url = (base_url or settings.NANO_BANANA_BASE_URL).rstrip("/")
        self.api_key = api_key or settings.NANO_BANANA_API_KEY

    def _get_url(self, model: str) -> str:
        return f"{self.base_url}/v1beta/models/{model}:generateContent?key={self.api_key}"

    async def generate_image(
        self,
        contents: list[dict[str, Any]],
        generation_config: dict[str, Any],
        model: str,
    ) -> NanaBananaResponse:
        """
        Generate image via Nano Banana API.

        Args:
            contents: Gemini API conversation history (list of content objects)
            generation_config: Gemini generationConfig (responseModalities, imageConfig, etc.)
            model: Model ID (e.g. "gemini-3.1-flash-image-preview")

        Returns:
            NanaBananaResponse with raw Gemini API response

        Raises:
            Exception: If API call fails
        """
        if not self.api_key:
            raise Exception("Nano Banana API key is not configured")

        url = self._get_url(model)
        body = {
            "contents": contents,
            "generationConfig": generation_config,
        }

        logger.info(f"[NanaBanana] generate_image: model={model}, turns={len(contents)}")

        async with httpx.AsyncClient(timeout=360.0) as client:
            try:
                response = await client.post(
                    url,
                    json=body,
                    headers={"Content-Type": "application/json"},
                )

                if response.status_code != 200:
                    error_text = response.text
                    logger.error(
                        f"[NanaBanana] API error: status={response.status_code}, "
                        f"body={error_text[:200]}"
                    )
                    raise Exception(
                        f"Nano Banana API error: {response.status_code} - {error_text[:200]}"
                    )

                data = response.json()
                logger.debug(f"[NanaBanana] Response: candidates={len(data.get('candidates', []))}")
                return NanaBananaResponse(raw=data)

            except httpx.TimeoutException:
                logger.error("[NanaBanana] Request timeout")
                raise Exception("Nano Banana request timeout")
            except httpx.RequestError as e:
                logger.error(f"[NanaBanana] Request error: {e}")
                raise Exception(f"Nano Banana request failed: {e}")
