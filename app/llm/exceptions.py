"""Safe, provider-independent LLM error types.

API responses must never expose provider payloads, credentials, prompts, or
stack traces.  Each exception carries a safe public message and a stable code
that the API layer can map to a controlled response.
"""

from __future__ import annotations


class LLMError(Exception):
    """Base class for controlled LLM failures."""

    code = "llm_error"
    public_message = "The language model could not interpret the operator notes."

    def __init__(self, internal_message: str | None = None) -> None:
        super().__init__(internal_message or self.public_message)
        self.internal_message = internal_message


class LLMConfigurationError(LLMError):
    code = "llm_configuration_error"
    public_message = "The language model is not configured."


class LLMAuthenticationError(LLMError):
    code = "llm_authentication_error"
    public_message = "The language model provider rejected its credentials."


class LLMRequestError(LLMError):
    code = "llm_request_error"
    public_message = "The language model rejected the request configuration."


class LLMTimeoutError(LLMError):
    code = "llm_timeout"
    public_message = "The language model request timed out."


class LLMRateLimitError(LLMError):
    code = "llm_rate_limit"
    public_message = "The language model provider is rate limiting requests."


class LLMProviderError(LLMError):
    code = "llm_provider_error"
    public_message = "The language model provider is unavailable."


class LLMEmptyResponseError(LLMError):
    code = "llm_empty_response"
    public_message = "The language model returned an empty response."


class LLMMalformedResponseError(LLMError):
    code = "llm_malformed_response"
    public_message = "The language model returned malformed structured data."


class LLMValidationError(LLMError):
    code = "llm_validation_error"
    public_message = "The language model returned an invalid directive interpretation."
