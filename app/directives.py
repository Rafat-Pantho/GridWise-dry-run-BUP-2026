"""Deterministic directive validation and hard-constraint compilation.

Translates Person 1's validated `directive_interpretation` list into concrete
per-hour optimization bounds before the LP solver runs.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas import (
    BatteryConfig,
    DirectiveInterpretation,
    HourInput,
    MaxGridWindowAdjustment,
    MinimumBatteryReserveAdjustment,
    NoChargeWindowAdjustment,
    NoDischargeWindowAdjustment,
    SolarReductionAdjustment,
)


class DirectiveValidationError(ValueError):
    """Raised when directive_interpretation violates deterministic guardrails."""


@dataclass(frozen=True)
class CompiledConstraints:
    """Per-hour hard constraints ready for the 24-hour optimization solver."""

    hours: list[HourInput]  # sorted 0..23
    effective_solar_kwh: list[float]  # len 24
    min_battery_energy_kwh: list[float]  # len 24
    max_charge_kwh: list[float]  # len 24
    max_discharge_kwh: list[float]  # len 24
    max_grid_kwh: list[float | None]  # len 24, None = uncapped


def validate_directives_for_request(
    operator_notes: list[str],
    battery: BatteryConfig,
    directives: list[DirectiveInterpretation],
) -> list[DirectiveInterpretation]:
    """Deterministically verify directive_interpretation against request context.

    Checks:
    - Exactly one entry per operator_note, in note_index order 0..N-1.
    - All schema-level invariants (no_op -> applies=False & null adjustment;
      non-no_op -> applies=True & matching adjustment shape; hours unique 0..23 ascending).
    - minimum_battery_reserve <= battery.capacity_kwh.
    """
    expected_count = len(operator_notes)
    if len(directives) != expected_count:
        raise DirectiveValidationError(
            f"Expected {expected_count} directive_interpretation entries, got {len(directives)}."
        )

    validated: list[DirectiveInterpretation] = []
    for expected_idx, item in enumerate(directives):
        if not isinstance(item, DirectiveInterpretation):
            item = DirectiveInterpretation.model_validate(item)

        if item.note_index != expected_idx:
            raise DirectiveValidationError(
                f"directive_interpretation[{expected_idx}] has note_index={item.note_index}; "
                f"must be strictly sequential 0..{expected_count - 1}."
            )

        if item.directive_type == "minimum_battery_reserve":
            assert isinstance(item.structured_adjustment, MinimumBatteryReserveAdjustment)
            if item.structured_adjustment.minimum_energy_kwh > battery.capacity_kwh:
                raise DirectiveValidationError(
                    f"minimum_battery_reserve ({item.structured_adjustment.minimum_energy_kwh} kWh) "
                    f"exceeds battery capacity ({battery.capacity_kwh} kWh)."
                )

        validated.append(item)

    return validated


def compile_hard_constraints(
    hours: list[HourInput],
    battery: BatteryConfig,
    directives: list[DirectiveInterpretation],
) -> CompiledConstraints:
    """Compile base GridWise physics + hard directives into per-hour arrays (0..23)."""
    sorted_hours = sorted(hours, key=lambda h: h.hour)
    if [h.hour for h in sorted_hours] != list(range(24)):
        raise DirectiveValidationError("hours must cover every integer 0..23 exactly once.")

    effective_solar = [float(h.solar_kwh) for h in sorted_hours]
    min_battery = [float(battery.minimum_energy_kwh)] * 24
    max_charge = [float(battery.max_charge_kwh_per_hour)] * 24
    max_discharge = [float(battery.max_discharge_kwh_per_hour)] * 24
    max_grid: list[float | None] = [None] * 24

    for directive in directives:
        if not directive.applies or directive.directive_type == "no_op":
            continue

        adj = directive.structured_adjustment
        if directive.directive_type == "solar_reduction":
            assert isinstance(adj, SolarReductionAdjustment)
            for h in adj.hours:
                effective_solar[h] = effective_solar[h] * adj.factor

        elif directive.directive_type == "minimum_battery_reserve":
            assert isinstance(adj, MinimumBatteryReserveAdjustment)
            for h in adj.hours:
                min_battery[h] = max(min_battery[h], float(adj.minimum_energy_kwh))

        elif directive.directive_type == "no_charge_window":
            assert isinstance(adj, NoChargeWindowAdjustment)
            for h in adj.hours:
                max_charge[h] = 0.0

        elif directive.directive_type == "no_discharge_window":
            assert isinstance(adj, NoDischargeWindowAdjustment)
            for h in adj.hours:
                max_discharge[h] = 0.0

        elif directive.directive_type == "max_grid_window":
            assert isinstance(adj, MaxGridWindowAdjustment)
            for h in adj.hours:
                current = max_grid[h]
                cap = float(adj.max_grid_kwh)
                max_grid[h] = cap if current is None else min(current, cap)

    return CompiledConstraints(
        hours=sorted_hours,
        effective_solar_kwh=effective_solar,
        min_battery_energy_kwh=min_battery,
        max_charge_kwh=max_charge,
        max_discharge_kwh=max_discharge,
        max_grid_kwh=max_grid,
    )
