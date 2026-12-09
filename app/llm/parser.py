"""Parse model text into raw directive objects; guardrails remain authoritative."""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Mapping
from typing import Any

from app.llm.exceptions import LLMMalformedResponseError, LLMValidationError

logger = logging.getLogger(__name__)
_FENCE_PATTERN = re.compile(r"\A\s*```(?:json)?\s*(.*?)\s*```\s*\Z", re.IGNORECASE | re.DOTALL)


def parse_interpretations(text: str) -> list[Mapping[str, Any]]:
    """Parse JSON envelope and return raw interpretation dictionaries.

    This is syntax/shape extraction only. Directive semantics are validated
    separately in ``directive_interpretation.guardrails``.
    """
    started = time.perf_counter()
    if not isinstance(text, str) or not text.strip():
        raise LLMMalformedResponseError("model output was empty")

    candidate = text.strip()
    fenced = _FENCE_PATTERN.fullmatch(candidate)
    if fenced:
        candidate = fenced.group(1).strip()

    try:
        parsed = json.loads(candidate)
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        _log_parse(started, "malformed_json")
        raise LLMMalformedResponseError("model output was not valid JSON") from exc

    if not isinstance(parsed, dict):
        _log_parse(started, "invalid_top_level")
        raise LLMValidationError("top-level output must be a JSON object")
    interpretations = parsed.get("directive_interpretation")
    if not isinstance(interpretations, list):
        _log_parse(started, "missing_interpretations")
        raise LLMValidationError(
            "JSON object must contain a directive_interpretation array"
        )
    if any(not isinstance(item, dict) for item in interpretations):
        _log_parse(started, "invalid_entry_shape")
        raise LLMValidationError("each interpretation must be a JSON object")

    _log_parse(started, "success")
    return interpretations


def _log_parse(started: float, outcome: str) -> None:
    logger.info(
        "llm_json_parse_completed",
        extra={
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            "outcome": outcome,
        },
    )
