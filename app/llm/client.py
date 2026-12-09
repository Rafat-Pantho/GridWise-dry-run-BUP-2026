"""Async, reusable Gemini generateContent client.

The client is provider-specific at the transport edge. Consumers depend only on
``TextGenerationClient.generate_text`` and can replace this adapter for a
self-hosted Gemma model without changing interpretation or guardrails.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Protocol
from urllib.parse import quote

import httpx

from app.config import Settings
from app.llm.exceptions import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMEmptyResponseError,
    LLMMalformedResponseError,
    LLMProviderError,
    LLMRateLimitError,
    LLMRequestError,
    LLMTimeoutError,
)

logger = logging.getLogger(__name__)


class TextGenerationClient(Protocol):
    async def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: str | None = None,
    ) -> str:
        """Generate text from one prompt."""
        ...


class GeminiClient:
    """Call Gemini's ``models.generateContent`` endpoint asynchronously.

    Pass a shared ``httpx.AsyncClient`` to reuse its connection pool. When no
    transport is injected, this class creates exactly one client and reuses it
    across calls; close it with ``aclose`` or use the async context manager.
    """

    RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        random_value: Callable[[], float] = random.random,
    ) -> None:
        self._settings = settings
        self._http_client = http_client or httpx.AsyncClient(
            timeout=httpx.Timeout(settings.llm_timeout_seconds),
            limits=httpx.Limits(max_connections=50, max_keepalive_connections=20),
        )
        self._owns_http_client = http_client is None
        self._sleep = sleep
        self._random_value = random_value

    async def __aenter__(self) -> "GeminiClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_http_client and not self._http_client.is_closed:
            await self._http_client.aclose()

    async def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: str | None = None,
    ) -> str:
        api_key = self._settings.gemini_api_key_value()
        if not api_key:
            raise LLMConfigurationError("GEMINI_API_KEY is not configured")
        if not self._settings.gemini_model.strip():
            raise LLMConfigurationError("GEMINI_MODEL is empty")
        if not prompt.strip():
            raise LLMRequestError("prompt must not be empty")

        model = quote(self._settings.gemini_model.strip(), safe="-_.")
        base_url = self._settings.gemini_api_base_url.rstrip("/")
        url = f"{base_url}/models/{model}:generateContent"
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": self._settings.gemini_temperature,
                "maxOutputTokens": self._settings.gemini_max_output_tokens,
            },
        }
        if system_instruction:
            payload["systemInstruction"] = {
                "parts": [{"text": system_instruction}]
            }
        if self._settings.llm_structured_output:
            # Gemini API JSON mode. Avoid responseSchema: the selected Gemma
            # model's support for schema-constrained output is not assumed.
            payload["generationConfig"]["responseMimeType"] = "application/json"

        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        }
        started = time.perf_counter()
        retries = self._settings.llm_max_retries

        for attempt in range(retries + 1):
            try:
                response = await self._http_client.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=httpx.Timeout(self._settings.llm_timeout_seconds),
                )
            except httpx.TimeoutException as exc:
                if attempt < retries:
                    await self._wait_before_retry(attempt, None)
                    continue
                self._log_completion(started, attempt + 1, "timeout")
                raise LLMTimeoutError("Gemini request timed out") from exc
            except httpx.RequestError as exc:
                if attempt < retries:
                    await self._wait_before_retry(attempt, None)
                    continue
                self._log_completion(started, attempt + 1, "connection_error")
                raise LLMProviderError("Gemini connection failed") from exc

            if response.status_code in self.RETRYABLE_STATUS_CODES:
                if attempt < retries:
                    await self._wait_before_retry(
                        attempt, response.headers.get("Retry-After")
                    )
                    continue
                self._log_completion(
                    started, attempt + 1, f"http_{response.status_code}"
                )
                if response.status_code == 429:
                    raise LLMRateLimitError("Gemini rate limit persisted")
                raise LLMProviderError(
                    f"Gemini transient HTTP status {response.status_code}"
                )

            if response.status_code in {401, 403}:
                self._log_completion(started, attempt + 1, "authentication_error")
                raise LLMAuthenticationError(
                    f"Gemini authentication or permission status {response.status_code}"
                )
            if response.status_code == 400:
                self._log_completion(started, attempt + 1, "invalid_request")
                raise LLMRequestError("Gemini rejected request with HTTP 400")
            if not response.is_success:
                self._log_completion(
                    started, attempt + 1, f"http_{response.status_code}"
                )
                raise LLMProviderError(
                    f"Gemini returned unexpected HTTP status {response.status_code}"
                )

            try:
                data = response.json()
            except (ValueError, httpx.DecodingError) as exc:
                self._log_completion(started, attempt + 1, "invalid_json_response")
                raise LLMMalformedResponseError(
                    "Gemini response body was not valid JSON"
                ) from exc

            try:
                text = self._extract_text(data)
            except (LLMEmptyResponseError, LLMMalformedResponseError):
                self._log_completion(started, attempt + 1, "invalid_provider_response")
                raise
            self._log_completion(started, attempt + 1, "success")
            return text

        # The loop always returns or raises; this guards static analysis.
        raise LLMProviderError("Gemini request exhausted retry budget")

    async def _wait_before_retry(
        self, attempt: int, retry_after_header: str | None
    ) -> None:
        delay = self._retry_delay(attempt, retry_after_header)
        logger.info(
            "llm_retry_scheduled",
            extra={"provider": "gemini", "attempt": attempt + 1, "delay_ms": round(delay * 1000)},
        )
        await self._sleep(delay)

    def _retry_delay(self, attempt: int, retry_after_header: str | None) -> float:
        max_delay = self._settings.llm_retry_max_delay_seconds
        if retry_after_header:
            try:
                retry_after = float(retry_after_header)
                if retry_after >= 0:
                    return min(retry_after, max_delay)
            except ValueError:
                pass

        exponential_cap = min(
            self._settings.llm_retry_base_delay_seconds * (2**attempt), max_delay
        )
        jitter = min(max(self._random_value(), 0.0), 1.0)
        return exponential_cap * jitter

    @staticmethod
    def _extract_text(data: Any) -> str:
        """Read text from Gemini GenerateContentResponse candidates/parts."""
        if not isinstance(data, Mapping):
            raise LLMMalformedResponseError("Gemini response was not a JSON object")
        candidates = data.get("candidates")
        if not isinstance(candidates, list):
            raise LLMEmptyResponseError("Gemini response had no candidates")
        if not candidates:
            raise LLMEmptyResponseError("Gemini response had an empty candidate list")

        candidate = candidates[0]
        if not isinstance(candidate, Mapping):
            raise LLMMalformedResponseError("Gemini candidate had an invalid shape")
        content = candidate.get("content")
        if not isinstance(content, Mapping):
            raise LLMEmptyResponseError("Gemini candidate had no content")
        parts = content.get("parts")
        if not isinstance(parts, list):
            raise LLMEmptyResponseError("Gemini candidate content had no parts")

        # Skip model thinking/reasoning parts (e.g. Gemma 4 / Gemini thinking
        # models emit {"text": "...", "thought": true} before the final JSON).
        text_parts = [
            part["text"]
            for part in parts
            if isinstance(part, Mapping)
            and not part.get("thought", False)
            and isinstance(part.get("text"), str)
            and part["text"].strip()
        ]
        text = "".join(text_parts).strip()
        if not text:
            raise LLMEmptyResponseError("Gemini candidate contained no text")
        return text

    @staticmethod
    def _log_completion(started: float, attempts: int, outcome: str) -> None:
        logger.info(
            "llm_request_completed",
            extra={
                "provider": "gemini",
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                "attempts": attempts,
                "outcome": outcome,
            },
        )
