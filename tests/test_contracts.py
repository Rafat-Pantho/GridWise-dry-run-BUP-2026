from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from app.schemas.directives import DirectiveInterpretation
from app.schemas.request import OptimizeEnergyRequest
from app.schemas.response import OptimizeEnergyResponse

DIRECTIVE_ADAPTER = TypeAdapter(DirectiveInterpretation)


def _solar_payload(**adjustment: Any) -> dict[str, Any]:
    return {
        "note_index": 0,
        "applies": True,
        "directive_type": "solar_reduction",
        "structured_adjustment": {"hours": [12, 13], **adjustment},
        "explanation": "test",
    }


def test_every_public_sample_request_matches_the_request_contract(
    sample_cases: list[dict[str, Any]],
) -> None:
    for case in sample_cases:
        OptimizeEnergyRequest.model_validate(case["input"])


def test_every_public_sample_interpretation_matches_the_directive_contract(
    sample_cases: list[dict[str, Any]],
) -> None:
    for case in sample_cases:
        for raw in case["expected_output"]["directive_interpretation"]:
            DIRECTIVE_ADAPTER.validate_python(raw)


def test_every_public_sample_response_matches_the_response_contract(
    sample_cases: list[dict[str, Any]],
) -> None:
    for case in sample_cases:
        OptimizeEnergyResponse.model_validate(case["expected_output"])


def test_no_op_requires_false_and_null_adjustment() -> None:
    DIRECTIVE_ADAPTER.validate_python(
        {
            "note_index": 1,
            "applies": False,
            "directive_type": "no_op",
            "structured_adjustment": None,
            "explanation": "irrelevant",
        }
    )

    with pytest.raises(ValidationError):
        DIRECTIVE_ADAPTER.validate_python(
            {
                "note_index": 0,
                "applies": True,
                "directive_type": "no_op",
                "structured_adjustment": None,
                "explanation": "wrong",
            }
        )

    with pytest.raises(ValidationError):
        DIRECTIVE_ADAPTER.validate_python(
            {
                "note_index": 0,
                "applies": False,
                "directive_type": "no_op",
                "structured_adjustment": {"hours": [1]},
                "explanation": "wrong",
            }
        )


def test_non_no_op_requires_true() -> None:
    with pytest.raises(ValidationError):
        DIRECTIVE_ADAPTER.validate_python(
            {
                **_solar_payload(factor=0.2),
                "applies": False,
            }
        )


@pytest.mark.parametrize("factor", [0, 0.2, 1, 1.0])
def test_solar_factor_accepts_unit_interval(factor: float) -> None:
    DIRECTIVE_ADAPTER.validate_python(_solar_payload(factor=factor))


@pytest.mark.parametrize("factor", [-0.1, 1.01, float("nan"), float("inf")])
def test_solar_factor_rejects_out_of_range_or_non_finite(factor: float) -> None:
    with pytest.raises(ValidationError):
        DIRECTIVE_ADAPTER.validate_python(_solar_payload(factor=factor))


def test_solar_reduction_requires_factor() -> None:
    payload = _solar_payload()
    with pytest.raises(ValidationError):
        DIRECTIVE_ADAPTER.validate_python(payload)


@pytest.mark.parametrize(
    "hours",
    [
        [13, 12],
        [12, 12],
        [24],
        [-1],
        [12.5],
        [12.0],
        ["12"],
        [],
    ],
)
def test_invalid_hour_lists_are_rejected(hours: list[Any]) -> None:
    with pytest.raises(ValidationError):
        DIRECTIVE_ADAPTER.validate_python(_solar_payload(hours=hours, factor=0.2))


def test_unexpected_adjustment_field_is_rejected() -> None:
    with pytest.raises(ValidationError):
        DIRECTIVE_ADAPTER.validate_python(
            _solar_payload(factor=0.2, unexpected="value")
        )


def test_missing_required_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        DIRECTIVE_ADAPTER.validate_python(
            {
                "note_index": 0,
                "applies": True,
                "directive_type": "solar_reduction",
                "structured_adjustment": {"factor": 0.2},
                "explanation": "missing hours",
            }
        )


@pytest.mark.parametrize(
    "directive_type, adjustment",
    [
        ("minimum_battery_reserve", {"hours": [18], "minimum_energy_kwh": -1}),
        ("max_grid_window", {"hours": [18], "max_grid_kwh": -1}),
        ("no_charge_window", {"hours": [18], "extra": 1}),
    ],
)
def test_invalid_numeric_or_extra_adjustment_values_are_rejected(
    directive_type: str, adjustment: dict[str, Any]
) -> None:
    with pytest.raises(ValidationError):
        DIRECTIVE_ADAPTER.validate_python(
            {
                "note_index": 0,
                "applies": True,
                "directive_type": directive_type,
                "structured_adjustment": adjustment,
                "explanation": "test",
            }
        )


def test_unknown_directive_type_is_rejected() -> None:
    with pytest.raises(ValidationError):
        DIRECTIVE_ADAPTER.validate_python(
            {
                "note_index": 0,
                "applies": True,
                "directive_type": "reduce_everything",
                "structured_adjustment": {"hours": [1]},
                "explanation": "test",
            }
        )


def test_response_rejects_out_of_order_note_indices(
    sample_case: dict[str, Any],
) -> None:
    payload = deepcopy(sample_case["expected_output"])
    interpretations = payload["directive_interpretation"]
    assert len(interpretations) >= 2
    interpretations[0]["note_index"], interpretations[1]["note_index"] = (
        interpretations[1]["note_index"],
        interpretations[0]["note_index"],
    )

    with pytest.raises(ValidationError):
        OptimizeEnergyResponse.model_validate(payload)


def test_response_rejects_duplicate_plan_hours(
    sample_case: dict[str, Any],
) -> None:
    payload = deepcopy(sample_case["expected_output"])
    payload["hourly_plan"][-1]["hour"] = 0

    with pytest.raises(ValidationError):
        OptimizeEnergyResponse.model_validate(payload)


def test_response_rejects_idle_action_with_non_zero_battery(
    sample_case: dict[str, Any],
) -> None:
    payload = deepcopy(sample_case["expected_output"])
    idle_entry = next(
        entry
        for entry in payload["hourly_plan"]
        if entry["battery_action"] == "idle"
    )
    idle_entry["battery_kwh"] = 1

    with pytest.raises(ValidationError):
        OptimizeEnergyResponse.model_validate(payload)


def test_response_rejects_out_of_order_hourly_plan(
    sample_case: dict[str, Any],
) -> None:
    payload = deepcopy(sample_case["expected_output"])
    payload["hourly_plan"].reverse()

    with pytest.raises(ValidationError):
        OptimizeEnergyResponse.model_validate(payload)
