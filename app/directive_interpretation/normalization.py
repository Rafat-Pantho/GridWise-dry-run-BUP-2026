"""Deterministic normalization helpers for untrusted directive payloads.

Normalization is deliberately narrow.  It repairs only representations that do
not change meaning (duplicate hours and ordering).  It never clamps ranges,
invents missing values, changes ``applies``, or rewrites a directive type; those
remain guardrail failures.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any


class NormalizationError(ValueError):
    """A raw directive value cannot be normalized safely."""


def normalize_hours(values: Sequence[Any]) -> list[int]:
    """Return unique, ascending integer hours.

    Non-integer and non-finite values are rejected rather than coerced.  Range
    checking (0..23) is intentionally left to the Pydantic schema so invalid
    hours fail validation instead of being silently clamped.
    """
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise NormalizationError("hours must be an array")

    hours: list[int] = []
    for value in values:
        if type(value) is not int:
            raise NormalizationError("each hour must be an integer")
        hours.append(value)
    return sorted(set(hours))


def normalize_directive_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Copy a raw directive payload and normalize only its hours array."""
    normalized = dict(payload)
    adjustment = normalized.get("structured_adjustment")
    if isinstance(adjustment, Mapping):
        adjustment_copy = dict(adjustment)
        if "hours" in adjustment_copy:
            adjustment_copy["hours"] = normalize_hours(adjustment_copy["hours"])
        normalized["structured_adjustment"] = adjustment_copy
    return normalized


def normalize_directive_payloads(
    payloads: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Normalize each payload while preserving the original input order."""
    return [normalize_directive_payload(payload) for payload in payloads]
