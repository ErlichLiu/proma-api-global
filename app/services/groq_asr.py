"""
Groq ASR (Automatic Speech Recognition) Client

This module implements the client for Groq's Whisper API.
Uses non-streaming HTTP requests for speech recognition.

API Documentation: https://console.groq.com/docs/speech-to-text

Supports routing through HTTP proxy when HTTP_PROXY_URL is configured.
"""

from dataclasses import dataclass
from typing import Optional
from urllib.parse import quote

import httpx

from app.config import settings
from app.core.logger import logger


@dataclass
class GroqASRResult:
    """Speech recognition result from Groq Whisper"""

    text: str
    duration: float  # Duration in seconds
    language: Optional[str] = None


# Global httpx client for connection reuse
# This avoids the ~20s delay when closing connections through proxy
_http_client: Optional[httpx.AsyncClient] = None


def _get_http_client() -> httpx.AsyncClient:
    """Get or create the global httpx client with connection pooling."""
    global _http_client
    if _http_client is None:
        _http_client = httpx.AsyncClient(
            timeout=60.0,
            limits=httpx.Limits(
                max_connections=10,
                max_keepalive_connections=5,
                keepalive_expiry=30.0,  # 30 seconds keepalive
            ),
        )
    return _http_client


async def close_http_client() -> None:
    """Close the global httpx client. Call this on application shutdown."""
    global _http_client
    if _http_client is not None:
        await _http_client.aclose()
        _http_client = None


class GroqASRClient:
    """
    Groq Whisper ASR Client

    Handles non-streaming speech recognition via Groq's API.
    Supports routing through HTTP proxy for network-restricted environments.
    """

    GROQ_BASE_URL = "https://api.groq.com"
    TRANSCRIPTION_PATH = "openai/v1/audio/transcriptions"

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "whisper-large-v3-turbo",
        proxy_url: Optional[str] = None,
    ):
        self.api_key = api_key or settings.GROQ_API_KEY
        self.model = model
        self.proxy_url = proxy_url or settings.HTTP_PROXY_URL

    def _get_request_url(self) -> str:
        """Get the request URL, using proxy if configured."""
        if self.proxy_url:
            # Use proxy's /forward endpoint
            # URL format: {proxy}/forward/{path}?target={base_url}
            encoded_target = quote(self.GROQ_BASE_URL, safe="")
            return f"{self.proxy_url.rstrip('/')}/forward/{self.TRANSCRIPTION_PATH}?target={encoded_target}"
        else:
            return f"{self.GROQ_BASE_URL}/{self.TRANSCRIPTION_PATH}"

    async def transcribe(
        self,
        audio_data: bytes,
        filename: str = "audio.webm",
        language: Optional[str] = None,
        prompt: Optional[str] = None,
    ) -> GroqASRResult:
        """
        Transcribe audio data to text.

        Args:
            audio_data: Raw audio bytes (supports FLAC, MP3, M4A, MPEG, MPGA, OGG, WAV, WEBM)
            filename: Filename with extension for content type detection
            language: Optional ISO-639-1 language code (e.g., "zh", "en")
            prompt: Optional context/spelling hints (max 224 tokens)

        Returns:
            GroqASRResult with transcribed text and duration

        Raises:
            Exception: If API call fails
        """
        headers = {
            "Authorization": f"Bearer {self.api_key}",
        }

        # Build multipart form data
        files = {
            "file": (filename, audio_data),
        }

        data = {
            "model": self.model,
            "response_format": "verbose_json",
        }

        if language:
            data["language"] = language

        if prompt:
            data["prompt"] = prompt

        request_url = self._get_request_url()
        using_proxy = bool(self.proxy_url)

        logger.debug(
            f"Groq ASR request: model={self.model}, "
            f"audio_size={len(audio_data)} bytes, "
            f"language={language}, "
            f"using_proxy={using_proxy}"
        )

        # Use global client for connection reuse (avoids ~20s delay on connection close)
        client = _get_http_client()
        try:
            response = await client.post(
                request_url,
                headers=headers,
                files=files,
                data=data,
            )

            if response.status_code != 200:
                error_text = response.text
                logger.error(f"Groq ASR error: status={response.status_code}, body={error_text}")
                raise Exception(f"Groq ASR API error: {response.status_code} - {error_text}")

            result = response.json()
            logger.debug(f"Groq ASR response: {result}")

            # Extract duration from response
            duration = result.get("duration", 0.0)
            text = result.get("text", "")
            detected_language = result.get("language")

            return GroqASRResult(
                text=text.strip(),
                duration=duration,
                language=detected_language,
            )

        except httpx.TimeoutException:
            logger.error("Groq ASR request timeout")
            raise Exception("Speech recognition request timeout")
        except httpx.RequestError as e:
            logger.error(f"Groq ASR request error: {e}")
            raise Exception(f"Speech recognition request failed: {e}")


async def transcribe_audio(
    audio_data: bytes,
    filename: str = "audio.webm",
    language: Optional[str] = None,
    model: str = "whisper-large-v3-turbo",
) -> GroqASRResult:
    """
    Convenience function for one-shot transcription.

    Args:
        audio_data: Raw audio bytes
        filename: Filename with extension
        language: Optional language hint
        model: Whisper model to use

    Returns:
        GroqASRResult with transcribed text and duration
    """
    client = GroqASRClient(model=model)
    return await client.transcribe(audio_data, filename, language)
