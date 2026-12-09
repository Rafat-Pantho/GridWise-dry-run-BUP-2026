"""24-hour GridWise cost-minimization solver using SciPy HiGHS LP.

Minimizes total grid electricity cost (BDT) across hours 0..23 subject to:
- Hourly energy balance (zero unmet demand)
- Effective solar availability bounds (after solar_reduction directives)
- Battery SoC transitions, capacity/reserve bounds (including minimum_battery_reserve)
- Charge/discharge rate limits (including no_charge_window / no_discharge_window)
- Grid import caps (max_grid_window)
- Non-negativity of all energy flows
- End-of-day battery neutrality (hour 23 ending SoC == initial_energy_kwh)
- Exact summary totals recalculated directly from the final hourly_plan
"""

from __future__ import annotations

import numpy as np
from scipy.optimize import linprog

from app.directives import (
    CompiledConstraints,
    compile_hard_constraints,
    validate_directives_for_request,
)
from app.schemas import (
    DirectiveInterpretation,
    HourlyPlanItem,
    OptimizeEnergyRequest,
    OptimizeEnergyResponse,
)

NUM_HOURS = 24
ACTION_EPS = 1e-6
CYCLE_TIEBREAKER = 1e-8
ROUND_DIGITS = 4


class OptimizationInfeasibleError(RuntimeError):
    """Raised when no feasible 24-hour schedule satisfies all hard constraints."""


def _clean_float(value: float, digits: int = ROUND_DIGITS) -> float:
    rounded = round(float(value), digits)
    return 0.0 if abs(rounded) < 10 ** (-digits) else rounded


def _build_plan_summary(
    directives: list[DirectiveInterpretation],
    total_grid_kwh: float,
    total_cost_bdt: float,
    peak_grid_kwh: float,
) -> str:
    applied_types = [d.directive_type for d in directives if d.applies]
    if applied_types:
        applied_str = ", ".join(dict.fromkeys(applied_types))
        return (
            f"Applied operational directives ({applied_str}) and minimized 24-hour grid cost "
            f"to {total_cost_bdt:.2f} BDT ({total_grid_kwh:.2f} kWh total grid import, "
            f"{peak_grid_kwh:.2f} kWh peak) while maintaining end-of-day battery neutrality."
        )
    return (
        f"No operational directives applied; minimized 24-hour grid cost to "
        f"{total_cost_bdt:.2f} BDT ({total_grid_kwh:.2f} kWh total grid import, "
        f"{peak_grid_kwh:.2f} kWh peak) while maintaining end-of-day battery neutrality."
    )


def solve_compiled(
    request: OptimizeEnergyRequest,
    compiled: CompiledConstraints,
    directives: list[DirectiveInterpretation],
) -> OptimizeEnergyResponse:
    """Solve the 24-hour LP from pre-compiled constraints and build the response."""
    battery = request.battery
    initial_e = float(battery.initial_energy_kwh)
    capacity = float(battery.capacity_kwh)

    # End-of-day neutrality requires initial_energy_kwh to satisfy hour-23 reserve.
    if initial_e < compiled.min_battery_energy_kwh[23] - 1e-9 or initial_e > capacity + 1e-9:
        raise OptimizationInfeasibleError(
            f"End-of-day neutrality (e[23]={initial_e}) conflicts with hour-23 battery bounds "
            f"[{compiled.min_battery_energy_kwh[23]}, {capacity}]."
        )

    # Variable layout (5 * 24 = 120 variables):
    #   0..23   : g[h]  (grid_kwh)
    #   24..47  : s[h]  (solar_used_kwh)
    #   48..71  : c[h]  (battery_charge_kwh)
    #   72..95  : d[h]  (battery_discharge_kwh)
    #   96..119 : e[h]  (battery_energy_after_kwh)
    n_vars = 5 * NUM_HOURS
    idx_g = lambda h: h
    idx_s = lambda h: NUM_HOURS + h
    idx_c = lambda h: 2 * NUM_HOURS + h
    idx_d = lambda h: 3 * NUM_HOURS + h
    idx_e = lambda h: 4 * NUM_HOURS + h

    # Objective: minimize sum(tariff[h] * g[h]) + tiny tie-breaker on battery throughput
    # so the solver avoids simultaneous charge/discharge or pointless zero-cost cycling.
    c_obj = np.zeros(n_vars, dtype=float)
    for h in range(NUM_HOURS):
        c_obj[idx_g(h)] = float(compiled.hours[h].tariff_bdt_per_kwh)
        c_obj[idx_c(h)] = CYCLE_TIEBREAKER
        c_obj[idx_d(h)] = CYCLE_TIEBREAKER

    # Variable bounds
    bounds: list[tuple[float, float | None]] = [(0.0, None)] * n_vars
    for h in range(NUM_HOURS):
        bounds[idx_g(h)] = (0.0, compiled.max_grid_kwh[h])
        bounds[idx_s(h)] = (0.0, compiled.effective_solar_kwh[h])
        bounds[idx_c(h)] = (0.0, compiled.max_charge_kwh[h])
        bounds[idx_d(h)] = (0.0, compiled.max_discharge_kwh[h])
        if h == NUM_HOURS - 1:
            # End-of-day battery neutrality: e[23] == initial_energy_kwh
            bounds[idx_e(h)] = (initial_e, initial_e)
        else:
            bounds[idx_e(h)] = (compiled.min_battery_energy_kwh[h], capacity)

    # Equality constraints:
    #   Rows 0..23  : energy balance:  g[h] + s[h] - c[h] + d[h] = demand[h]
    #   Rows 24..47 : battery SoC:     e[h] - e[h-1] - c[h] + d[h] = 0  (e[-1] = initial_e)
    a_eq = np.zeros((2 * NUM_HOURS, n_vars), dtype=float)
    b_eq = np.zeros(2 * NUM_HOURS, dtype=float)

    for h in range(NUM_HOURS):
        # Energy balance
        a_eq[h, idx_g(h)] = 1.0
        a_eq[h, idx_s(h)] = 1.0
        a_eq[h, idx_c(h)] = -1.0
        a_eq[h, idx_d(h)] = 1.0
        b_eq[h] = float(compiled.hours[h].demand_kwh)

        # Battery transition
        row = NUM_HOURS + h
        a_eq[row, idx_e(h)] = 1.0
        a_eq[row, idx_c(h)] = -1.0
        a_eq[row, idx_d(h)] = 1.0
        if h == 0:
            b_eq[row] = initial_e
        else:
            a_eq[row, idx_e(h - 1)] = -1.0
            b_eq[row] = 0.0

    result = linprog(
        c=c_obj,
        A_eq=a_eq,
        b_eq=b_eq,
        bounds=bounds,
        method="highs",
    )

    if not result.success or result.x is None:
        raise OptimizationInfeasibleError(
            f"LP solver failed to find a feasible schedule: {result.message}"
        )

    x = result.x

    # Build hourly_plan by netting charge/discharge and replaying SoC deterministically
    # so rounding never introduces drift between actions, energy balance, and SoC.
    hourly_plan: list[HourlyPlanItem] = []
    running_soc = initial_e

    for h in range(NUM_HOURS):
        raw_s = float(np.clip(x[idx_s(h)], 0.0, compiled.effective_solar_kwh[h]))
        raw_c = max(0.0, float(x[idx_c(h)]))
        raw_d = max(0.0, float(x[idx_d(h)]))

        net_battery = raw_c - raw_d
        if net_battery > ACTION_EPS:
            action = "charge"
            batt_kwh = _clean_float(net_battery)
            charge_val = batt_kwh
            discharge_val = 0.0
        elif net_battery < -ACTION_EPS:
            action = "discharge"
            batt_kwh = _clean_float(-net_battery)
            charge_val = 0.0
            discharge_val = batt_kwh
        else:
            action = "idle"
            batt_kwh = 0.0
            charge_val = 0.0
            discharge_val = 0.0

        # Ensure exact end-of-day neutrality on hour 23 against any rounding dust
        if h == NUM_HOURS - 1:
            needed_delta = _clean_float(initial_e - running_soc)
            if needed_delta > ACTION_EPS:
                action = "charge"
                batt_kwh = needed_delta
                charge_val = batt_kwh
                discharge_val = 0.0
            elif needed_delta < -ACTION_EPS:
                action = "discharge"
                batt_kwh = _clean_float(-needed_delta)
                charge_val = 0.0
                discharge_val = batt_kwh
            else:
                action = "idle"
                batt_kwh = 0.0
                charge_val = 0.0
                discharge_val = 0.0

        solar_used = _clean_float(raw_s)
        demand = float(compiled.hours[h].demand_kwh)
        # Recompute grid_kwh from exact energy balance: g = demand + charge - solar - discharge
        grid_val = _clean_float(max(0.0, demand + charge_val - solar_used - discharge_val))
        running_soc = _clean_float(running_soc + charge_val - discharge_val)

        hourly_plan.append(
            HourlyPlanItem(
                hour=h,
                grid_kwh=grid_val,
                solar_used_kwh=solar_used,
                battery_action=action,
                battery_kwh=batt_kwh,
                battery_energy_after_kwh=running_soc,
            )
        )

    # Recalculate summary totals directly from the final hourly_plan (source of truth)
    total_grid_kwh = _clean_float(sum(item.grid_kwh for item in hourly_plan))
    total_cost_bdt = _clean_float(
        sum(
            item.grid_kwh * float(compiled.hours[item.hour].tariff_bdt_per_kwh)
            for item in hourly_plan
        )
    )
    peak_grid_kwh = _clean_float(max(item.grid_kwh for item in hourly_plan))
    plan_summary = _build_plan_summary(
        directives=directives,
        total_grid_kwh=total_grid_kwh,
        total_cost_bdt=total_cost_bdt,
        peak_grid_kwh=peak_grid_kwh,
    )

    return OptimizeEnergyResponse(
        scenario_id=request.scenario_id,
        directive_interpretation=directives,
        hourly_plan=hourly_plan,
        total_grid_kwh=total_grid_kwh,
        total_cost_bdt=total_cost_bdt,
        peak_grid_kwh=peak_grid_kwh,
        plan_summary=plan_summary,
    )


def solve_energy_schedule(
    request: OptimizeEnergyRequest,
    directives: list[DirectiveInterpretation],
) -> OptimizeEnergyResponse:
    """Validate directives, compile hard constraints, and solve the 24-hour LP."""
    validated_directives = validate_directives_for_request(
        operator_notes=request.operator_notes,
        battery=request.battery,
        directives=directives,
    )
    compiled = compile_hard_constraints(
        hours=request.hours,
        battery=request.battery,
        directives=validated_directives,
    )
    return solve_compiled(
        request=request,
        compiled=compiled,
        directives=validated_directives,
    )
