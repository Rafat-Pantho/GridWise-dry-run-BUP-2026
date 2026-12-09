"""Environment-backed application settings.

Secrets are represented as ``SecretStr`` and are never logged or returned by an
API response.  All deployment-specific values are environment variables so the
same image can run on Render or Google Cloud Run.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "GridWise API"
    environment: Literal["local", "test", "production"] = "local"
    log_level: str = "INFO"

    host: str = "0.0.0.0"
    port: int = Field(default=8000, ge=1, le=65_535)

    # Gemini API.  The model is deliberately configurable: the team can change
    # it without a code change.  See README for the Gemma 4 E4B availability
    # caveat.
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemma-4-26b-a4b-it"
    gemini_api_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    llm_timeout_seconds: float = Field(
        default=8.0,
        gt=0,
        le=8,
        validation_alias=AliasChoices(
            "GEMINI_TIMEOUT_SECONDS", "LLM_TIMEOUT_SECONDS"
        ),
    )
    llm_max_retries: int = Field(
        default=2,
        ge=0,
        le=2,
        validation_alias=AliasChoices("GEMINI_MAX_RETRIES", "LLM_MAX_RETRIES"),
    )
    llm_retry_base_delay_seconds: float = Field(
        default=0.25, ge=0, le=5
    )
    llm_retry_max_delay_seconds: float = Field(default=2.0, ge=0, le=10)
    llm_structured_output: bool = True
    gemini_temperature: float = Field(default=0.0, ge=0, le=2)
    gemini_max_output_tokens: int = Field(
        default=1024,
        ge=128,
        le=8192,
        validation_alias=AliasChoices("GEMINI_MAX_OUTPUT_TOKENS"),
    )

    solver_name: str = "HiGHS"
    optimization_time_limit_seconds: float = Field(default=10.0, gt=0, le=30)

    def gemini_api_key_value(self) -> str | None:
        """Return the raw key only at the call site that needs it."""
        if self.gemini_api_key is None:
            return None
        value = self.gemini_api_key.get_secret_value().strip()
        return value or None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
