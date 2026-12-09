from __future__ import annotations

import logging

import httpx
import pytest
import respx

from app.config import Settings
from app.llm.client import GeminiClient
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

BASE_URL = "https://gemini.test/v1beta"
MODEL_PATH = "/models/gemma-4-26b-a4b-it:generateContent"
SECRET = "test-secret-not-for-logs"


def make_settings(**overrides) -> Settings:
    values = {
        "_env_file": None,
        "gemini_api_key": SECRET,
        "gemini_api_base_url": BASE_URL,
        "gemini_model": "gemma-4-26b-a4b-it",
        "llm_timeout_seconds": 0.1,
        "llm_max_retries": 2,
        "llm_retry_base_delay_seconds": 0,
        "llm_retry_max_delay_seconds": 0,
        "gemini_temperature": 0,
        "gemini_max_output_tokens": 777,
    }
    values.update(overrides)
    return Settings(**values)


def response_with_text(text: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "candidates": [
                {"content": {"role": "model", "parts": [{"text": text}]}}
            ]
        },
    )


@pytest.mark.asyncio
async def test_success_uses_generate_content_request_and_extracts_text(caplog):
    async with httpx.AsyncClient() as transport:
        client = GeminiClient(make_settings(), http_client=transport)
        with respx.mock(base_url=BASE_URL) as router:
            route = router.post(MODEL_PATH).mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "candidates": [
                            {
                                "content": {
                                    "parts": [
                                        {"text": '{"directive_interpretation":'},
                                        {"text": "[]}"},
                                    ]
                                }
                            }
                        ]
                    },
                )
            )
            caplog.set_level(logging.INFO)
            result = await client.generate_text(
                "interpret notes", system_instruction="system role"
            )

    assert result == '{"directive_interpretation":[]}'
    request = route.calls[0].request
    assert request.headers["x-goog-api-key"] == SECRET
    assert SECRET not in str(request.url)
    payload = request.read()
    import json

    body = json.loads(payload)
    assert body["contents"] == [
        {"role": "user", "parts": [{"text": "interpret notes"}]}
    ]
    assert body["systemInstruction"] == {"parts": [{"text": "system role"}]}
    assert body["generationConfig"] == {
        "temperature": 0,
        "maxOutputTokens": 777,
        "responseMimeType": "application/json",
    }
    assert "llm_request_completed" in caplog.text
    assert SECRET not in caplog.text


@pytest.mark.asyncio
async def test_json_mode_can_be_disabled():
    async with httpx.AsyncClient() as transport:
        client = GeminiClient(
            make_settings(llm_structured_output=False), http_client=transport
        )
        with respx.mock(base_url=BASE_URL) as router:
            route = router.post(MODEL_PATH).mock(
                return_value=response_with_text("text")
            )
            await client.generate_text("prompt")

    import json

    assert "responseMimeType" not in json.loads(route.calls[0].request.content)[
        "generationConfig"
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"candidates": []},
        {"candidates": [{"content": {"parts": []}}]},
    ],
)
async def test_missing_candidate_content_or_text_is_controlled(body):
    async with httpx.AsyncClient() as transport:
        client = GeminiClient(make_settings(), http_client=transport)
        with respx.mock(base_url=BASE_URL) as router:
            router.post(MODEL_PATH).mock(return_value=httpx.Response(200, json=body))
            with pytest.raises(LLMEmptyResponseError):
                await client.generate_text("prompt")


@pytest.mark.asyncio
async def test_malformed_http_json_response_is_controlled():
    async with httpx.AsyncClient() as transport:
        client = GeminiClient(make_settings(), http_client=transport)
        with respx.mock(base_url=BASE_URL) as router:
            router.post(MODEL_PATH).mock(
                return_value=httpx.Response(200, content=b"not-json")
            )
            with pytest.raises(LLMMalformedResponseError):
                await client.generate_text("prompt")


@pytest.mark.asyncio
async def test_http_429_retries_then_succeeds():
    async with httpx.AsyncClient() as transport:
        client = GeminiClient(make_settings(), http_client=transport)
        with respx.mock(base_url=BASE_URL) as router:
            route = router.post(MODEL_PATH).mock(
                side_effect=[httpx.Response(429), response_with_text("ok")]
            )
            assert await client.generate_text("prompt") == "ok"
    assert route.call_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [500, 502, 503, 504])
async def test_temporary_server_statuses_retry_up_to_configured_limit(status):
    async with httpx.AsyncClient() as transport:
        client = GeminiClient(
            make_settings(llm_max_retries=2), http_client=transport
        )
        with respx.mock(base_url=BASE_URL) as router:
            route = router.post(MODEL_PATH).mock(
                return_value=httpx.Response(status)
            )
            with pytest.raises(LLMProviderError):
                await client.generate_text("prompt")
    assert route.call_count == 3


@pytest.mark.asyncio
async def test_exhausted_rate_limit_maps_to_rate_limit_error():
    async with httpx.AsyncClient() as transport:
        client = GeminiClient(
            make_settings(llm_max_retries=1), http_client=transport
        )
        with respx.mock(base_url=BASE_URL) as router:
            route = router.post(MODEL_PATH).mock(return_value=httpx.Response(429))
            with pytest.raises(LLMRateLimitError):
                await client.generate_text("prompt")
    assert route.call_count == 2


@pytest.mark.asyncio
async def test_zero_retry_setting_makes_one_attempt():
    async with httpx.AsyncClient() as transport:
        client = GeminiClient(
            make_settings(llm_max_retries=0), http_client=transport
        )
        with respx.mock(base_url=BASE_URL) as router:
            route = router.post(MODEL_PATH).mock(return_value=httpx.Response(503))
            with pytest.raises(LLMProviderError):
                await client.generate_text("prompt")
    assert route.call_count == 1


@pytest.mark.asyncio
async def test_timeout_retries_then_maps_to_timeout_error():
    async with httpx.AsyncClient() as transport:
        client = GeminiClient(make_settings(), http_client=transport)
        with respx.mock(base_url=BASE_URL) as router:
            route = router.post(MODEL_PATH).mock(
                side_effect=httpx.ReadTimeout("timeout")
            )
            with pytest.raises(LLMTimeoutError) as error:
                await client.generate_text("prompt")
    assert route.call_count == 3
    assert SECRET not in str(error.value)


@pytest.mark.asyncio
async def test_connection_error_retries_then_maps_to_provider_error():
    request = httpx.Request("POST", f"{BASE_URL}{MODEL_PATH}")
    async with httpx.AsyncClient() as transport:
        client = GeminiClient(make_settings(), http_client=transport)
        with respx.mock(base_url=BASE_URL) as router:
            route = router.post(MODEL_PATH).mock(
                side_effect=httpx.ConnectError("network unavailable", request=request)
            )
            with pytest.raises(LLMProviderError):
                await client.generate_text("prompt")
    assert route.call_count == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 403])
async def test_authentication_errors_are_not_retried_or_leaked(status, caplog):
    async with httpx.AsyncClient() as transport:
        client = GeminiClient(make_settings(), http_client=transport)
        with respx.mock(base_url=BASE_URL) as router:
            route = router.post(MODEL_PATH).mock(
                return_value=httpx.Response(status, text=SECRET)
            )
            caplog.set_level(logging.INFO)
            with pytest.raises(LLMAuthenticationError) as error:
                await client.generate_text("prompt")
    assert route.call_count == 1
    assert SECRET not in str(error.value)
    assert SECRET not in caplog.text


@pytest.mark.asyncio
async def test_bad_request_is_permanent_and_not_retried():
    async with httpx.AsyncClient() as transport:
        client = GeminiClient(make_settings(), http_client=transport)
        with respx.mock(base_url=BASE_URL) as router:
            route = router.post(MODEL_PATH).mock(
                return_value=httpx.Response(400, text=SECRET)
            )
            with pytest.raises(LLMRequestError) as error:
                await client.generate_text("prompt")
    assert route.call_count == 1
    assert SECRET not in str(error.value)


@pytest.mark.asyncio
async def test_missing_key_fails_before_network_request():
    async with httpx.AsyncClient() as transport:
        client = GeminiClient(
            make_settings(gemini_api_key=None), http_client=transport
        )
        with pytest.raises(LLMConfigurationError):
            await client.generate_text("prompt")


@pytest.mark.asyncio
async def test_unexpected_provider_response_shape_is_controlled():
    async with httpx.AsyncClient() as transport:
        client = GeminiClient(make_settings(), http_client=transport)
        with respx.mock(base_url=BASE_URL) as router:
            router.post(MODEL_PATH).mock(
                return_value=httpx.Response(200, json={"candidates": "wrong"})
            )
            with pytest.raises(LLMEmptyResponseError):
                await client.generate_text("prompt")


@pytest.mark.asyncio
async def test_owned_transport_is_reused_and_closed():
    client = GeminiClient(make_settings())
    transport = client._http_client
    assert transport.is_closed is False
    assert client._http_client is transport
    await client.aclose()
    assert transport.is_closed is True


@pytest.mark.asyncio
async def test_thought_parts_are_skipped_when_extracting_text():
    async with httpx.AsyncClient() as transport:
        client = GeminiClient(make_settings(), http_client=transport)
        with respx.mock(base_url=BASE_URL) as router:
            router.post(MODEL_PATH).mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "candidates": [
                            {
                                "content": {
                                    "parts": [
                                        {"text": "* Internal reasoning...", "thought": True},
                                        {"text": '{"directive_interpretation": []}'},
                                    ]
                                }
                            }
                        ]
                    },
                )
            )
            result = await client.generate_text("prompt")
    assert result == '{"directive_interpretation": []}'
