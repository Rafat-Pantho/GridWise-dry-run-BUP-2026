"""Comprehensive test suite for Person 2's GridWise Optimizer & API Core.

Validates:
- GET /health readiness contract
- POST /optimize-energy against all 10 public sample cases (exact optimal cost + zero violations)
- Hard directive enforcement for all 5 directive types + no_op
- Input validation, directive guardrails, infeasibility, and controlled error handling
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.interpreter import InterpreterError
from app.main import create_app, get_interpreter
from app.schemas import (
    DirectiveInterpretation,
    OptimizeEnergyRequest,
    OptimizeEnergyResponse,
)
from app.validator import verify_schedule

SAMPLE_PACK_PATH = (
    Path(__file__).resolve().parent.parent
    / "BUP_CSE_FEST_2026_Preli_Public_Sample_Cases.json"
)
SAMPLE_CASES = json.loads(SAMPLE_PACK_PATH.read_text(encoding="utf-8"))["cases"]


class FixedDirectiveInterpreter:
    """Test double that supplies a fixed list of directives (simulating Person 1)."""

    def __init__(self, directives: list[dict]) -> None:
        self._directives = [
            DirectiveInterpretation.model_validate(d) for d in directives
        ]

    async def interpret(
        self,
        request: OptimizeEnergyRequest,
    ) -> list[DirectiveInterpretation]:
        return self._directives


class FailingInterpreter:
    async def interpret(
        self,
        request: OptimizeEnergyRequest,
    ) -> list[DirectiveInterpretation]:
        raise InterpreterError("Simulated upstream LLM timeout")


def test_health_endpoint() -> None:
    app = create_app()
    client = TestClient(app)
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


@pytest.mark.parametrize("case", SAMPLE_CASES, ids=[c["id"] for c in SAMPLE_CASES])
def test_public_sample_cases_hit_optimal_cost_and_zero_violations(case: dict) -> None:
    app = create_app()
    expected = case["expected_output"]
    app.dependency_overrides[get_interpreter] = lambda: FixedDirectiveInterpreter(
        expected["directive_interpretation"]
    )
    client = TestClient(app)

    res = client.post("/optimize-energy", json=case["input"])
    assert res.status_code == 200, res.text

    body = res.json()
    parsed_req = OptimizeEnergyRequest.model_validate(case["input"])
    parsed_res = OptimizeEnergyResponse.model_validate(body)

    assert parsed_res.scenario_id == case["input"]["scenario_id"]

    gt_directives = [
        DirectiveInterpretation.model_validate(d)
        for d in expected["directive_interpretation"]
    ]
    violations = verify_schedule(parsed_req, parsed_res, ground_truth_directives=gt_directives)
    assert violations == [], f"{case['id']} violations: {violations}"

    # Verify recalculated cost matches reference optimal cost within 0.01 BDT
    assert abs(parsed_res.total_cost_bdt - expected["total_cost_bdt"]) <= 0.01, (
        f"{case['id']}: got cost {parsed_res.total_cost_bdt}, "
        f"expected optimal {expected['total_cost_bdt']}"
    )


def test_default_noop_interpreter_works_end_to_end() -> None:
    app = create_app()
    client = TestClient(app)
    sample = SAMPLE_CASES[0]["input"]
    res = client.post("/optimize-energy", json=sample)
    assert res.status_code == 200
    parsed_req = OptimizeEnergyRequest.model_validate(sample)
    parsed_res = OptimizeEnergyResponse.model_validate(res.json())
    assert len(parsed_res.directive_interpretation) == len(sample["operator_notes"])
    assert all(d.directive_type == "no_op" and not d.applies for d in parsed_res.directive_interpretation)
    assert verify_schedule(parsed_req, parsed_res) == []


def test_unsorted_hours_input_is_normalized() -> None:
    app = create_app()
    case = SAMPLE_CASES[0]
    payload = json.loads(json.dumps(case["input"]))
    payload["hours"] = list(reversed(payload["hours"]))

    app.dependency_overrides[get_interpreter] = lambda: FixedDirectiveInterpreter(
        case["expected_output"]["directive_interpretation"]
    )
    client = TestClient(app)
    res = client.post("/optimize-energy", json=payload)
    assert res.status_code == 200
    body = res.json()
    assert [h["hour"] for h in body["hourly_plan"]] == list(range(24))
    assert abs(body["total_cost_bdt"] - case["expected_output"]["total_cost_bdt"]) <= 0.01


def test_invalid_payloads_return_controlled_422() -> None:
    app = create_app()
    client = TestClient(app)

    # Malformed JSON
    res_bad_json = client.post(
        "/optimize-energy",
        content="{not-valid-json",
        headers={"Content-Type": "application/json"},
    )
    assert res_bad_json.status_code == 422

    # Missing hours (only 23)
    bad_hours = json.loads(json.dumps(SAMPLE_CASES[0]["input"]))
    bad_hours["hours"] = bad_hours["hours"][:23]
    res_hours = client.post("/optimize-energy", json=bad_hours)
    assert res_hours.status_code == 422

    # Invalid battery bounds (initial > capacity)
    bad_batt = json.loads(json.dumps(SAMPLE_CASES[0]["input"]))
    bad_batt["battery"]["initial_energy_kwh"] = bad_batt["battery"]["capacity_kwh"] + 10
    res_batt = client.post("/optimize-energy", json=bad_batt)
    assert res_batt.status_code == 422


def test_infeasible_max_grid_cap_returns_controlled_422() -> None:
    app = create_app()
    case = SAMPLE_CASES[4]  # has 1 note
    impossible_directive = [
        {
            "note_index": 0,
            "applies": True,
            "directive_type": "max_grid_window",
            "structured_adjustment": {"hours": [18, 19, 20], "max_grid_kwh": 0},
            "explanation": "Impossible zero grid cap during high-demand evening.",
        }
    ]
    app.dependency_overrides[get_interpreter] = lambda: FixedDirectiveInterpreter(
        impossible_directive
    )
    client = TestClient(app)
    res = client.post("/optimize-energy", json=case["input"])
    assert res.status_code == 422
    assert "Infeasible" in res.json()["detail"]


def test_interpreter_failure_returns_controlled_502() -> None:
    app = create_app()
    app.dependency_overrides[get_interpreter] = lambda: FailingInterpreter()
    client = TestClient(app)
    res = client.post("/optimize-energy", json=SAMPLE_CASES[0]["input"])
    assert res.status_code == 502
    assert "detail" in res.json()
