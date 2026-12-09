"""Independent schedule replay and constraint verifier.

Replays an OptimizeEnergyResponse hour-by-hour against the request and ground-truth
directives using the official 0.01 kWh / 0.01 BDT tolerance.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.optimizer.constraints import compile_hard_constraints
from app.schemas.directives import DirectiveInterpretation
from app.schemas.request import OptimizeEnergyRequest
from app.schemas.response import OptimizeEnergyResponse

TOLERANCE = 0.01


def verify_schedule(
    request: OptimizeEnergyRequest,
    response: OptimizeEnergyResponse,
    ground_truth_directives: Sequence[DirectiveInterpretation] | None = None,
    tolerance: float = TOLERANCE,
) -> list[str]:
    """Return a list of constraint violation messages (empty list == fully valid)."""
    violations: list[str] = []

    if response.scenario_id != request.scenario_id:
        violations.append(
            f"scenario_id mismatch: expected {request.scenario_id!r}, got {response.scenario_id!r}"
        )

    directives = (
        ground_truth_directives
        if ground_truth_directives is not None
        else response.directive_interpretation
    )
    compiled = compile_hard_constraints(request.hours, request.battery, directives)

    if len(response.hourly_plan) != 24:
        violations.append(f"hourly_plan must have 24 entries, got {len(response.hourly_plan)}")
        return violations

    expected_hours = [item.hour for item in response.hourly_plan]
    if expected_hours != list(range(24)):
        violations.append(f"hourly_plan hours must be 0..23 in order, got {expected_hours}")
        return violations

    soc = float(request.battery.initial_energy_kwh)
    capacity = float(request.battery.capacity_kwh)

    for item in response.hourly_plan:
        h = item.hour
        demand = float(compiled.hours[h].demand_kwh)
        eff_solar = compiled.effective_solar_kwh[h]
        min_e = compiled.min_battery_energy_kwh[h]
        max_c = compiled.max_charge_kwh[h]
        max_d = compiled.max_discharge_kwh[h]
        max_g = compiled.max_grid_kwh[h]

        if item.grid_kwh < -tolerance:
            violations.append(f"Hour {h}: negative grid_kwh ({item.grid_kwh})")
        if item.solar_used_kwh < -tolerance:
            violations.append(f"Hour {h}: negative solar_used_kwh ({item.solar_used_kwh})")
        if item.solar_used_kwh > eff_solar + tolerance:
            violations.append(
                f"Hour {h}: solar_used_kwh ({item.solar_used_kwh}) exceeds effective solar ({eff_solar})"
            )
        if max_g is not None and item.grid_kwh > max_g + tolerance:
            violations.append(
                f"Hour {h}: grid_kwh ({item.grid_kwh}) exceeds max_grid_window cap ({max_g})"
            )

        if item.battery_action == "charge":
            charge = item.battery_kwh
            discharge = 0.0
            if charge > max_c + tolerance:
                violations.append(
                    f"Hour {h}: charge ({charge}) exceeds max_charge ({max_c})"
                )
        elif item.battery_action == "discharge":
            charge = 0.0
            discharge = item.battery_kwh
            if discharge > max_d + tolerance:
                violations.append(
                    f"Hour {h}: discharge ({discharge}) exceeds max_discharge ({max_d})"
                )
        else:
            charge = 0.0
            discharge = 0.0
            if abs(item.battery_kwh) > tolerance:
                violations.append(
                    f"Hour {h}: idle action has non-zero battery_kwh ({item.battery_kwh})"
                )

        # Energy balance
        lhs = item.grid_kwh + item.solar_used_kwh + discharge
        rhs = demand + charge
        if abs(lhs - rhs) > tolerance:
            violations.append(
                f"Hour {h}: energy balance violated (supply={lhs:.4f} != demand+charge={rhs:.4f})"
            )

        # SoC transition & bounds
        expected_soc = soc + charge - discharge
        if abs(item.battery_energy_after_kwh - expected_soc) > tolerance:
            violations.append(
                f"Hour {h}: battery_energy_after_kwh ({item.battery_energy_after_kwh}) "
                f"!= expected ({expected_soc:.4f})"
            )
        if item.battery_energy_after_kwh < min_e - tolerance:
            violations.append(
                f"Hour {h}: SoC ({item.battery_energy_after_kwh}) below min reserve ({min_e})"
            )
        if item.battery_energy_after_kwh > capacity + tolerance:
            violations.append(
                f"Hour {h}: SoC ({item.battery_energy_after_kwh}) exceeds capacity ({capacity})"
            )
        soc = item.battery_energy_after_kwh

    # End-of-day neutrality
    if abs(soc - float(request.battery.initial_energy_kwh)) > tolerance:
        violations.append(
            f"End-of-day neutrality violated: hour 23 SoC ({soc}) != initial ({request.battery.initial_energy_kwh})"
        )

    # Summary totals agreement
    recalc_grid = sum(item.grid_kwh for item in response.hourly_plan)
    recalc_cost = sum(
        item.grid_kwh * float(compiled.hours[item.hour].tariff_bdt_per_kwh)
        for item in response.hourly_plan
    )
    recalc_peak = max(item.grid_kwh for item in response.hourly_plan)

    if abs(response.total_grid_kwh - recalc_grid) > tolerance:
        violations.append(
            f"total_grid_kwh mismatch: reported {response.total_grid_kwh} vs recalculated {recalc_grid:.4f}"
        )
    if abs(response.total_cost_bdt - recalc_cost) > tolerance:
        violations.append(
            f"total_cost_bdt mismatch: reported {response.total_cost_bdt} vs recalculated {recalc_cost:.4f}"
        )
    if abs(response.peak_grid_kwh - recalc_peak) > tolerance:
        violations.append(
            f"peak_grid_kwh mismatch: reported {response.peak_grid_kwh} vs recalculated {recalc_peak:.4f}"
        )

    return violations
