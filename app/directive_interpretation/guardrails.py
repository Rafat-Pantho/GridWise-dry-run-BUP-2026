"""Deterministic validation boundary for model-produced directives."""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import TypeAdapter, ValidationError

from app.directive_interpretation.normalization import (
    NormalizationError,
    normalize_directive_payloads,
)
from app.llm.exceptions import LLMValidationError
from app.schemas.directives import DirectiveInterpretation, SUPPORTED_DIRECTIVE_TYPES

logger = logging.getLogger(__name__)
_DIRECTIVE_ADAPTER = TypeAdapter(DirectiveInterpretation)


class GuardrailError(ValueError):
    """Untrusted directive data failed deterministic validation."""

    code = "directive_guardrail_error"
    public_message = "The interpreted directives failed validation."


def validate_directives(
    raw_directives: Sequence[Mapping[str, Any]],
    *,
    expected_note_count: int,
    battery_capacity_kwh: float,
) -> list[DirectiveInterpretation]:
    """Normalize harmless hour ordering/duplicates, then strictly validate.

    This function never fills fields, changes meaning, clamps values, or
    translates an invalid result to no_op. Invalid model output fails closed.
    """
    started = time.perf_counter()
    try:
        if len(raw_directives) != expected_note_count:
            raise GuardrailError("interpretation count does not match note count")

        for index, raw in enumerate(raw_directives):
            if not isinstance(raw, Mapping):
                raise GuardrailError("each interpretation must be an object")
            directive_type = raw.get("directive_type")
            if directive_type not in SUPPORTED_DIRECTIVE_TYPES:
                raise GuardrailError("unsupported directive type")
            note_index = raw.get("note_index")
            if type(note_index) is not int or note_index != index:
                raise GuardrailError("note_index must match original note order")

        normalized = normalize_directive_payloads(raw_directives)
        directives = [
            _DIRECTIVE_ADAPTER.validate_python(item) for item in normalized
        ]

        if not math.isfinite(battery_capacity_kwh) or battery_capacity_kwh < 0:
            raise GuardrailError("battery capacity must be finite and non-negative")

        for directive in directives:
            if directive.directive_type == "minimum_battery_reserve":
                adjustment = directive.structured_adjustment
                if adjustment.minimum_energy_kwh > battery_capacity_kwh:
                    raise GuardrailError(
                        "minimum reserve exceeds battery capacity"
                    )

        _log_validation(started, "success")
        return directives
    except (GuardrailError, NormalizationError, ValidationError, TypeError, ValueError) as exc:
        _log_validation(started, "rejected")
        raise LLMValidationError("directive guardrails rejected model output") from exc


def _log_validation(started: float, outcome: str) -> None:
    logger.info(
        "directive_guardrail_validation_completed",
        extra={
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            "outcome": outcome,
        },
    )
