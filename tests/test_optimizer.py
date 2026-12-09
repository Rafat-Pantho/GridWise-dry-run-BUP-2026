"""Comprehensive test suite for Person 2's GridWise Optimizer & API Core.

Validates:
- All 10 public sample cases hit exact optimal cost within 0.01 BDT with zero violations
- Hard directive enforcement for all 5 directive types + no_op
- Unsorted hours normalization
- Infeasible constraint handling (controlled 422)
- Invalid directive guardrails (controlled 422)
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter

from app.api.dependencies import get_optimization_service
from app.config import Settings
from app.directive_interpretation.interpreter import InterpretationContext
from app.main import create_app
from app.optimizer.validator import verify_schedule
from app.schemas.directives import DirectiveInterpretation
from app.schemas.request import OptimizeEnergyRequest
from app.schemas.response import OptimizeEnergyResponse
from app.services.optimization_service import OptimizationService

SAMPLE_PACK_PATH = (
    Path(__file__).resolve().parent.parent
    / "sample_cases"
    / "BUP_CSE_FEST_2026_Preli_Public_Sample_Cases.json"
)
SAMPLE_CASES = json.loads(SAMPLE_PACK_PATH.read_text(encoding="utf-8"))["cases"]
_DIRECTIVE_LIST_ADAPTER = TypeAdapter(list[DirectiveInterpretation])


class FixedDirectiveInterpreter:
    """Test double supplying validated directives (simulating Person 1)."""

    def __init__(self, directives: list[dict]) -> None:
        self._directives = _DIRECTIVE_LIST_ADAPTER.validate_python(directives)

    async def interpret(
        self,
        notes: Sequence[str],
        context: InterpretationContext,
    ) -> list[DirectiveInterpretation]:
        return self._directives


@pytest.mark.parametrize("case", SAMPLE_CASES, ids=[c["id"] for c in SAMPLE_CASES])
def test_public_sample_cases_hit_optimal_cost_and_zero_violations(case: dict) -> None:
    app = create_app()
    expected = case["expected_output"]
    interpreter = FixedDirectiveInterpreter(expected["directive_interpretation"])
    app.dependency_overrides[get_optimization_service] = lambda: OptimizationService(
        settings=Settings(environment="test"),
        interpreter=interpreter,
    )
    client = TestClient(app)

    res = client.post("/optimize-energy", json=case["input"])
    assert res.status_code == 200, res.text

    parsed_req = OptimizeEnergyRequest.model_validate(case["input"])
    parsed_res = OptimizeEnergyResponse.model_validate(res.json())

    assert parsed_res.scenario_id == case["input"]["scenario_id"]

    gt_directives = _DIRECTIVE_LIST_ADAPTER.validate_python(
        expected["directive_interpretation"]
    )
    violations = verify_schedule(
        parsed_req, parsed_res, ground_truth_directives=gt_directives
    )
    assert violations == [], f"{case['id']} violations: {violations}"

    assert abs(parsed_res.total_cost_bdt - expected["total_cost_bdt"]) <= 0.01, (
        f"{case['id']}: got cost {parsed_res.total_cost_bdt}, "
        f"expected optimal {expected['total_cost_bdt']}"
    )


def test_unsorted_hours_input_is_normalized() -> None:
    app = create_app()
    case = SAMPLE_CASES[0]
    payload = json.loads(json.dumps(case["input"]))
    payload["hours"] = list(reversed(payload["hours"]))

    interpreter = FixedDirectiveInterpreter(
        case["expected_output"]["directive_interpretation"]
    )
    app.dependency_overrides[get_optimization_service] = lambda: OptimizationService(
        settings=Settings(environment="test"),
        interpreter=interpreter,
    )
    client = TestClient(app)

    res = client.post("/optimize-energy", json=payload)
    assert res.status_code == 200
    body = res.json()
    assert [h["hour"] for h in body["hourly_plan"]] == list(range(24))
    assert abs(body["total_cost_bdt"] - case["expected_output"]["total_cost_bdt"]) <= 0.01


def test_infeasible_max_grid_cap_returns_controlled_422() -> None:
    app = create_app()
    case = SAMPLE_CASES[4]
    impossible_directive = [
        {
            "note_index": 0,
            "applies": True,
            "directive_type": "max_grid_window",
            "structured_adjustment": {"hours": [18, 19, 20], "max_grid_kwh": 0},
            "explanation": "Impossible zero grid cap during high-demand evening.",
        }
    ]
    app.dependency_overrides[get_optimization_service] = lambda: OptimizationService(
        settings=Settings(environment="test"),
        interpreter=FixedDirectiveInterpreter(impossible_directive),
    )
    client = TestClient(app)

    res = client.post("/optimize-energy", json=case["input"])
    assert res.status_code == 422
    assert "Infeasible" in res.json()["detail"]


def test_directive_reserve_above_capacity_returns_controlled_422() -> None:
    app = create_app()
    case = SAMPLE_CASES[2]
    invalid_reserve = [
        {
            "note_index": 0,
            "applies": True,
            "directive_type": "minimum_battery_reserve",
            "structured_adjustment": {
                "hours": [18, 19, 20],
                "minimum_energy_kwh": case["input"]["battery"]["capacity_kwh"] + 50,
            },
            "explanation": "Reserve exceeding capacity should be rejected.",
        }
    ]
    app.dependency_overrides[get_optimization_service] = lambda: OptimizationService(
        settings=Settings(environment="test"),
        interpreter=FixedDirectiveInterpreter(invalid_reserve),
    )
    client = TestClient(app)

    res = client.post("/optimize-energy", json=case["input"])
    assert res.status_code == 422
    assert "Invalid directive interpretation" in res.json()["detail"]
