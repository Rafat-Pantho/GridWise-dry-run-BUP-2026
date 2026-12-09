from __future__ import annotations

import pytest

from app.directive_interpretation.normalization import (
    NormalizationError,
    normalize_directive_payload,
    normalize_directive_payloads,
    normalize_hours,
)


def test_normalize_hours_deduplicates_and_sorts() -> None:
    assert normalize_hours([13, 12, 13, 0]) == [0, 12, 13]


@pytest.mark.parametrize("value", ["12", [12.0], [True], [None], [[12]]])
def test_normalize_hours_rejects_non_integer_values(value) -> None:
    with pytest.raises(NormalizationError):
        normalize_hours(value)


def test_normalize_payload_preserves_everything_else() -> None:
    payload = {
        "note_index": 2,
        "applies": True,
        "directive_type": "solar_reduction",
        "structured_adjustment": {"hours": [13, 12, 13], "factor": 0.2},
        "explanation": "normalized",
    }

    normalized = normalize_directive_payload(payload)

    assert normalized == {
        "note_index": 2,
        "applies": True,
        "directive_type": "solar_reduction",
        "structured_adjustment": {"hours": [12, 13], "factor": 0.2},
        "explanation": "normalized",
    }
    assert payload["structured_adjustment"]["hours"] == [13, 12, 13]


def test_normalize_payload_does_not_repair_invalid_applies_semantics() -> None:
    payload = {
        "note_index": 0,
        "applies": True,
        "directive_type": "no_op",
        "structured_adjustment": None,
        "explanation": "must be rejected by the guardrail",
    }

    assert normalize_directive_payload(payload) == payload


def test_normalize_payload_does_not_invent_missing_hours() -> None:
    payload = {
        "note_index": 0,
        "applies": True,
        "directive_type": "no_charge_window",
        "structured_adjustment": {},
        "explanation": "missing hours",
    }

    assert normalize_directive_payload(payload) == payload


def test_normalize_payloads_preserves_input_order() -> None:
    payloads = [
        {
            "note_index": 1,
            "applies": True,
            "directive_type": "no_charge_window",
            "structured_adjustment": {"hours": [3, 2]},
            "explanation": "",
        },
        {
            "note_index": 0,
            "applies": False,
            "directive_type": "no_op",
            "structured_adjustment": None,
            "explanation": "",
        },
    ]

    normalized = normalize_directive_payloads(payloads)

    assert [item["note_index"] for item in normalized] == [1, 0]
    assert normalized[0]["structured_adjustment"]["hours"] == [2, 3]
