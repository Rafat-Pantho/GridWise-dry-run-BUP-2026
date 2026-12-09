"""Response schema for POST /optimize-energy.

Canonical source: Section 10 of the official Problem Statement.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.directives import DirectiveInterpretation, NonNegativeFinite


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = "ok"


class HourlyPlanEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    hour: Annotated[int, Field(strict=True, ge=0, le=23)]
    grid_kwh: NonNegativeFinite
    solar_used_kwh: NonNegativeFinite
    battery_action: Literal["charge", "discharge", "idle"]
    battery_kwh: NonNegativeFinite
    battery_energy_after_kwh: NonNegativeFinite

    @model_validator(mode="after")
    def _idle_action_has_zero_energy(self) -> "HourlyPlanEntry":
        if self.battery_action == "idle" and self.battery_kwh != 0:
            raise ValueError("battery_kwh must be 0 when battery_action is idle")
        return self


class OptimizeEnergyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    scenario_id: str
    directive_interpretation: list[DirectiveInterpretation] = Field(
        min_length=1, max_length=3
    )
    hourly_plan: list[HourlyPlanEntry] = Field(min_length=24, max_length=24)
    total_grid_kwh: NonNegativeFinite
    total_cost_bdt: NonNegativeFinite
    peak_grid_kwh: NonNegativeFinite
    plan_summary: str = Field(max_length=2_000)

    @model_validator(mode="after")
    def _machine_checkable_shape(self) -> "OptimizeEnergyResponse":
        indices = [item.note_index for item in self.directive_interpretation]
        if indices != list(range(len(indices))):
            raise ValueError(
                "directive_interpretation must be in note_index order "
                "starting at 0 with no gaps"
            )

        hours = [entry.hour for entry in self.hourly_plan]
        if hours != list(range(24)):
            raise ValueError(
                "hourly_plan must contain hours 0..23 in ascending order"
            )
        return self
