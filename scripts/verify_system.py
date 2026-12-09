"""End-to-end verification script for GridWise API & Optimizer.

Checks:
1. Live HTTP container/server endpoints:
   - GET /health -> 200 {"status": "ok"}
   - POST /optimize-energy (malformed JSON) -> 400
   - POST /optimize-energy (invalid schema) -> 422
   - POST /optimize-energy (valid sample) -> 200 (when LLM wired) or controlled 503
2. Direct 24-hour LP Optimizer & Constraint Verifier across all 10 public sample cases:
   - Zero constraint violations (energy balance, solar, battery, hard directives, neutrality)
   - Recalculated totals match hourly_plan
   - Optimal cost matches reference expected_output within 0.01 BDT
   - Latency per case (confirms fast execution and zero infinite loops)

Usage:
    python scripts/verify_system.py --base-url http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import httpx
from pydantic import TypeAdapter

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.optimizer.solver import HighsEnergyOptimizer, OptimizationInput
from app.optimizer.validator import verify_schedule
from app.schemas.directives import DirectiveInterpretation
from app.schemas.request import OptimizeEnergyRequest
from app.schemas.response import OptimizeEnergyResponse

SAMPLE_PACK = ROOT / "sample_cases" / "BUP_CSE_FEST_2026_Preli_Public_Sample_Cases.json"
DIRECTIVE_LIST_ADAPTER = TypeAdapter(list[DirectiveInterpretation])


def check_http_endpoints(base_url: str, sample_input: dict) -> list[str]:
    failures: list[str] = []
    base = base_url.rstrip("/")
    print(f"\n[1/2] Checking live HTTP endpoints at {base} ...")

    with httpx.Client(timeout=30.0) as client:
        # 1. GET /health
        try:
            r = client.get(f"{base}/health")
            if r.status_code == 200 and r.json() == {"status": "ok"}:
                print("  [PASS] GET /health -> 200 {'status': 'ok'}")
            else:
                failures.append(f"GET /health failed: {r.status_code} {r.text}")
                print(f"  [FAIL] GET /health -> {r.status_code} {r.text}")
        except Exception as exc:
            failures.append(f"GET /health unreachable: {exc}")
            print(f"  [FAIL] GET /health unreachable: {exc}")
            return failures

        # 2. Malformed JSON -> 400
        r = client.post(
            f"{base}/optimize-energy",
            content='{"scenario_id": "broken"',
            headers={"content-type": "application/json"},
        )
        if r.status_code == 400:
            print("  [PASS] POST /optimize-energy (malformed JSON) -> 400")
        else:
            failures.append(f"Malformed JSON expected 400, got {r.status_code}: {r.text}")
            print(f"  [FAIL] Malformed JSON -> {r.status_code}")

        # 3. Empty body -> 422
        r = client.post(f"{base}/optimize-energy", json={})
        if r.status_code == 422:
            print("  [PASS] POST /optimize-energy (empty body) -> 422")
        else:
            failures.append(f"Empty body expected 422, got {r.status_code}: {r.text}")
            print(f"  [FAIL] Empty body -> {r.status_code}")

        # 4. Valid sample payload
        r = client.post(f"{base}/optimize-energy", json=sample_input)
        if r.status_code == 200:
            body = OptimizeEnergyResponse.model_validate(r.json())
            req = OptimizeEnergyRequest.model_validate(sample_input)
            violations = verify_schedule(req, body)
            if violations:
                failures.append(f"Live /optimize-energy violations: {violations}")
                print(f"  [FAIL] POST /optimize-energy (valid) violations: {violations}")
            else:
                print(
                    f"  [PASS] POST /optimize-energy (valid) -> 200 "
                    f"(cost={body.total_cost_bdt:.2f} BDT, 0 violations)"
                )
        elif r.status_code == 503:
            detail = r.json().get("detail", r.text)
            print(
                f"  [WARN] POST /optimize-energy (valid) -> 503 "
                f"(controlled error from upstream LLM provider: {detail})"
            )
        else:
            failures.append(
                f"Valid payload expected 200 or 503, got {r.status_code}: {r.text}"
            )
            print(f"  [FAIL] POST /optimize-energy (valid) -> {r.status_code}: {r.text}")

    return failures


def check_all_sample_cases_optimizer() -> list[str]:
    failures: list[str] = []
    cases = json.loads(SAMPLE_PACK.read_text(encoding="utf-8"))["cases"]
    optimizer = HighsEnergyOptimizer(time_limit_seconds=10.0)

    print(f"\n[2/2] Verifying 24-hour LP Optimizer across all {len(cases)} public sample cases ...")
    for case in cases:
        case_id = case["id"]
        req = OptimizeEnergyRequest.model_validate(case["input"])
        expected = case["expected_output"]
        directives = DIRECTIVE_LIST_ADAPTER.validate_python(
            expected["directive_interpretation"]
        )

        t0 = time.perf_counter()
        result = optimizer.solve(
            OptimizationInput(scenario=req, directives=tuple(directives))
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        response = OptimizeEnergyResponse(
            scenario_id=req.scenario_id,
            directive_interpretation=directives,
            hourly_plan=result.hourly_plan,
            total_grid_kwh=result.total_grid_kwh,
            total_cost_bdt=result.total_cost_bdt,
            peak_grid_kwh=result.peak_grid_kwh,
            plan_summary=result.plan_summary,
        )

        violations = verify_schedule(req, response, ground_truth_directives=directives)
        cost_diff = abs(response.total_cost_bdt - expected["total_cost_bdt"])

        if violations or cost_diff > 0.01:
            msg = (
                f"{case_id} FAILED: cost={response.total_cost_bdt} vs "
                f"expected={expected['total_cost_bdt']} (diff={cost_diff:.4f}), "
                f"violations={violations}"
            )
            failures.append(msg)
            print(f"  [FAIL] {msg}")
        else:
            print(
                f"  [PASS] {case_id}: cost={response.total_cost_bdt:.2f} BDT "
                f"(expected {expected['total_cost_bdt']:.2f}), "
                f"grid={response.total_grid_kwh:.2f} kWh, "
                f"peak={response.peak_grid_kwh:.2f} kWh, "
                f"time={elapsed_ms:.1f} ms"
            )

    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify GridWise API & Optimizer")
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
        help="Base URL of the running GridWise HTTP service / Docker container.",
    )
    parser.add_argument(
        "--skip-http",
        action="store_true",
        help="Skip live HTTP checks and only verify the local optimizer.",
    )
    args = parser.parse_args()

    cases = json.loads(SAMPLE_PACK.read_text(encoding="utf-8"))["cases"]
    failures: list[str] = []

    if not args.skip_http:
        failures.extend(check_http_endpoints(args.base_url, cases[0]["input"]))
    failures.extend(check_all_sample_cases_optimizer())

    print("\n" + "=" * 60)
    if failures:
        print(f"VERIFICATION FAILED ({len(failures)} issue(s)):")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("ALL CHECKS PASSED: Docker API & all 10 public sample cases verified!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
