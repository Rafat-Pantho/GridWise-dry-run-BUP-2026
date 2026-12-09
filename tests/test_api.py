from __future__ import annotations

from copy import deepcopy
from typing import Any

from app.api.dependencies import get_optimization_service
from app.llm.exceptions import LLMAuthenticationError
from app.schemas.response import OptimizeEnergyResponse


class _FakeOptimizationService:
    def __init__(self, response: OptimizeEnergyResponse) -> None:
        self._response = response

    async def optimize(self, request):
        return self._response


class _FailingOptimizationService:
    async def optimize(self, request):
        raise LLMAuthenticationError("provider details and secret must stay private")


def test_health_returns_exact_readiness_contract(client) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_valid_request_returns_the_canonical_response_shape(
    app,
    client,
    valid_request_payload: dict[str, Any],
    sample_case: dict[str, Any],
) -> None:
    expected = OptimizeEnergyResponse.model_validate(sample_case["expected_output"])
    app.dependency_overrides[get_optimization_service] = (
        lambda: _FakeOptimizationService(expected)
    )

    response = client.post("/optimize-energy", json=valid_request_payload)

    assert response.status_code == 200
    body = response.json()
    assert body["scenario_id"] == valid_request_payload["scenario_id"]
    assert len(body["directive_interpretation"]) == len(
        valid_request_payload["operator_notes"]
    )
    assert len(body["hourly_plan"]) == 24
    assert body["total_grid_kwh"] == sample_case["expected_output"]["total_grid_kwh"]


def test_malformed_json_returns_400_not_a_stack_trace(client) -> None:
    response = client.post(
        "/optimize-energy",
        content='{"scenario_id": "broken"',
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Malformed JSON request body."}


def test_empty_body_returns_422(client) -> None:
    response = client.post("/optimize-energy", json={})

    assert response.status_code == 422
    assert "detail" in response.json()


def test_llm_failure_is_controlled_and_provider_details_are_hidden(
    app, client, valid_request_payload: dict[str, Any]
) -> None:
    app.dependency_overrides[get_optimization_service] = (
        lambda: _FailingOptimizationService()
    )

    response = client.post("/optimize-energy", json=valid_request_payload)

    assert response.status_code == 503
    assert "provider details" not in response.text
    assert "secret" not in response.text
    assert response.json() == {
        "detail": "The language model provider rejected its credentials."
    }


def test_more_than_three_notes_is_rejected(
    client, valid_request_payload: dict[str, Any]
) -> None:
    payload = deepcopy(valid_request_payload)
    payload["operator_notes"] = ["a", "b", "c", "d"]

    response = client.post("/optimize-energy", json=payload)

    assert response.status_code == 422


def test_duplicate_hour_is_rejected(
    client, valid_request_payload: dict[str, Any]
) -> None:
    payload = deepcopy(valid_request_payload)
    payload["hours"][-1]["hour"] = 0

    response = client.post("/optimize-energy", json=payload)

    assert response.status_code == 422


def test_inconsistent_battery_bounds_are_rejected(
    client, valid_request_payload: dict[str, Any]
) -> None:
    payload = deepcopy(valid_request_payload)
    payload["battery"]["minimum_energy_kwh"] = payload["battery"]["capacity_kwh"] + 1

    response = client.post("/optimize-energy", json=payload)

    assert response.status_code == 422


def test_full_stitched_pipeline_from_interpreter_to_optimizer(
    app,
    client,
    valid_request_payload: dict[str, Any],
    sample_case: dict[str, Any],
) -> None:
    """Verify default OptimizationService wires DirectiveInterpreter -> HighsEnergyOptimizer."""
    import json
    from app.directive_interpretation.interpreter import GeminiDirectiveInterpreter

    class _StubTextClient:
        async def generate_text(self, prompt: str, *, system_instruction: str | None = None) -> str:
            return json.dumps(
                {
                    "directive_interpretation": sample_case["expected_output"][
                        "directive_interpretation"
                    ]
                }
            )

    app.state.directive_interpreter = GeminiDirectiveInterpreter(_StubTextClient())

    response = client.post("/optimize-energy", json=valid_request_payload)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["scenario_id"] == valid_request_payload["scenario_id"]
    assert abs(body["total_cost_bdt"] - sample_case["expected_output"]["total_cost_bdt"]) <= 0.01
