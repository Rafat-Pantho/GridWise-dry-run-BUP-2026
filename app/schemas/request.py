"""Request schema for POST /optimize-energy.

Canonical source: Section 07 of the official Problem Statement.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.schemas.directives import NonNegativeFinite

OperatorNote = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=2_000),
]


class HourlyInput(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)

    hour: Annotated[int, Field(strict=True, ge=0, le=23)]
    demand_kwh: NonNegativeFinite
    solar_kwh: NonNegativeFinite
    tariff_bdt_per_kwh: NonNegativeFinite


class BatteryInput(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)

    capacity_kwh: NonNegativeFinite
    initial_energy_kwh: NonNegativeFinite
    minimum_energy_kwh: NonNegativeFinite
    max_charge_kwh_per_hour: NonNegativeFinite
    max_discharge_kwh_per_hour: NonNegativeFinite

    @model_validator(mode="after")
    def _energy_bounds_must_be_consistent(self) -> "BatteryInput":
        if self.minimum_energy_kwh > self.initial_energy_kwh:
            raise ValueError(
                "minimum_energy_kwh must not exceed initial_energy_kwh"
            )
        if self.initial_energy_kwh > self.capacity_kwh:
            raise ValueError("initial_energy_kwh must not exceed capacity_kwh")
        return self


class OptimizeEnergyRequest(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)

    scenario_id: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    operator_notes: list[OperatorNote] = Field(min_length=1, max_length=3)
    hours: list[HourlyInput] = Field(min_length=24, max_length=24)
    battery: BatteryInput

    @model_validator(mode="after")
    def _hours_must_cover_the_full_day(self) -> "OptimizeEnergyRequest":
        observed = [entry.hour for entry in self.hours]
        if len(set(observed)) != 24 or set(observed) != set(range(24)):
            raise ValueError("hours must contain each of 0..23 exactly once")
        return self
