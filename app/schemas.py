"""Pydantic v2 request, directive, and response schemas for GridWise API.

Matches the canonical BUP CSE Fest 2026 GridWise contract.
"""

from __future__ import annotations

from typing import Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


DirectiveType = Literal[
    "solar_reduction",
    "minimum_battery_reserve",
    "no_charge_window",
    "no_discharge_window",
    "max_grid_window",
    "no_op",
]

BatteryAction = Literal["charge", "discharge", "idle"]


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------


class HourInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hour: int = Field(..., ge=0, le=23, description="Hour index 0..23.")
    demand_kwh: float = Field(..., ge=0.0, description="Electricity demand in kWh.")
    solar_kwh: float = Field(..., ge=0.0, description="Forecast solar generation in kWh.")
    tariff_bdt_per_kwh: float = Field(..., ge=0.0, description="Grid electricity tariff in BDT/kWh.")


class BatteryConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    capacity_kwh: float = Field(..., ge=0.0, description="Maximum battery energy capacity in kWh.")
    initial_energy_kwh: float = Field(..., ge=0.0, description="Starting battery energy in kWh.")
    minimum_energy_kwh: float = Field(..., ge=0.0, description="Base minimum battery energy in kWh.")
    max_charge_kwh_per_hour: float = Field(..., ge=0.0, description="Max charging energy per hour in kWh.")
    max_discharge_kwh_per_hour: float = Field(..., ge=0.0, description="Max discharging energy per hour in kWh.")

    @model_validator(mode="after")
    def validate_energy_bounds(self) -> BatteryConfig:
        if self.minimum_energy_kwh > self.capacity_kwh:
            raise ValueError("minimum_energy_kwh cannot exceed capacity_kwh.")
        if self.initial_energy_kwh < self.minimum_energy_kwh:
            raise ValueError("initial_energy_kwh cannot be below minimum_energy_kwh.")
        if self.initial_energy_kwh > self.capacity_kwh:
            raise ValueError("initial_energy_kwh cannot exceed capacity_kwh.")
        return self


class OptimizeEnergyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str = Field(..., min_length=1, description="Unique scenario identifier echoed in response.")
    operator_notes: list[str] = Field(
        ...,
        min_length=1,
        max_length=3,
        description="Array of 1-3 non-empty natural-language operator notes.",
    )
    hours: list[HourInput] = Field(
        ...,
        min_length=24,
        max_length=24,
        description="Exactly 24 unique hourly entries covering hours 0..23.",
    )
    battery: BatteryConfig

    @field_validator("scenario_id")
    @classmethod
    def validate_scenario_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("scenario_id must be a non-empty string.")
        return value

    @field_validator("operator_notes")
    @classmethod
    def validate_operator_notes(cls, notes: list[str]) -> list[str]:
        for idx, note in enumerate(notes):
            if not isinstance(note, str) or not note.strip():
                raise ValueError(f"operator_notes[{idx}] must be a non-empty string.")
        return notes

    @field_validator("hours")
    @classmethod
    def validate_hours(cls, hours: list[HourInput]) -> list[HourInput]:
        hour_ids = [h.hour for h in hours]
        if set(hour_ids) != set(range(24)):
            raise ValueError("hours must contain exactly 24 unique entries for hours 0 through 23.")
        return hours


# ---------------------------------------------------------------------------
# Directive schemas (shared contract between Person 1 and Person 2)
# ---------------------------------------------------------------------------


def _validate_sorted_unique_hours(hours: list[int]) -> list[int]:
    if not hours:
        raise ValueError("hours must be a non-empty list of integers in 0..23.")
    for h in hours:
        if isinstance(h, bool) or not isinstance(h, int) or h < 0 or h > 23:
            raise ValueError(f"Invalid hour value {h!r}; must be an integer 0..23.")
    if len(set(hours)) != len(hours):
        raise ValueError("hours must contain unique integers.")
    if hours != sorted(hours):
        raise ValueError("hours must be in strictly ascending order.")
    return hours


class SolarReductionAdjustment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hours: list[int]
    factor: float = Field(..., ge=0.0, le=1.0, description="Usable solar fraction remaining (0.0 to 1.0).")

    @field_validator("hours")
    @classmethod
    def check_hours(cls, v: list[int]) -> list[int]:
        return _validate_sorted_unique_hours(v)


class MinimumBatteryReserveAdjustment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hours: list[int]
    minimum_energy_kwh: float = Field(..., ge=0.0, description="Minimum required battery energy in kWh.")

    @field_validator("hours")
    @classmethod
    def check_hours(cls, v: list[int]) -> list[int]:
        return _validate_sorted_unique_hours(v)


class NoChargeWindowAdjustment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hours: list[int]

    @field_validator("hours")
    @classmethod
    def check_hours(cls, v: list[int]) -> list[int]:
        return _validate_sorted_unique_hours(v)


class NoDischargeWindowAdjustment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hours: list[int]

    @field_validator("hours")
    @classmethod
    def check_hours(cls, v: list[int]) -> list[int]:
        return _validate_sorted_unique_hours(v)


class MaxGridWindowAdjustment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hours: list[int]
    max_grid_kwh: float = Field(..., ge=0.0, description="Maximum allowed grid import in kWh per hour.")

    @field_validator("hours")
    @classmethod
    def check_hours(cls, v: list[int]) -> list[int]:
        return _validate_sorted_unique_hours(v)


StructuredAdjustment = Union[
    SolarReductionAdjustment,
    MinimumBatteryReserveAdjustment,
    NoChargeWindowAdjustment,
    NoDischargeWindowAdjustment,
    MaxGridWindowAdjustment,
]


class DirectiveInterpretation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note_index: int = Field(..., ge=0)
    applies: bool
    directive_type: DirectiveType
    structured_adjustment: StructuredAdjustment | None = None
    explanation: str = Field(..., min_length=1)

    @model_validator(mode="before")
    @classmethod
    def coerce_adjustment_by_directive_type(cls, data: object) -> object:
        """Ensure structured_adjustment is parsed into the exact model for directive_type."""
        if not isinstance(data, dict):
            return data
        dtype = data.get("directive_type")
        adj = data.get("structured_adjustment")
        if dtype == "no_op":
            return data
        if isinstance(adj, dict):
            model_map = {
                "solar_reduction": SolarReductionAdjustment,
                "minimum_battery_reserve": MinimumBatteryReserveAdjustment,
                "no_charge_window": NoChargeWindowAdjustment,
                "no_discharge_window": NoDischargeWindowAdjustment,
                "max_grid_window": MaxGridWindowAdjustment,
            }
            target_cls = model_map.get(dtype)
            if target_cls is not None:
                data = dict(data)
                data["structured_adjustment"] = target_cls.model_validate(adj)
        return data

    @model_validator(mode="after")
    def validate_directive_consistency(self) -> DirectiveInterpretation:
        if not self.explanation.strip():
            raise ValueError("explanation must be a non-empty string.")

        if self.directive_type == "no_op":
            if self.applies is not False:
                raise ValueError("no_op directive must have applies=False.")
            if self.structured_adjustment is not None:
                raise ValueError("no_op directive must have structured_adjustment=None.")
            return self

        if self.applies is not True:
            raise ValueError(f"{self.directive_type} directive must have applies=True.")
        if self.structured_adjustment is None:
            raise ValueError(f"{self.directive_type} directive requires structured_adjustment.")

        expected_type = {
            "solar_reduction": SolarReductionAdjustment,
            "minimum_battery_reserve": MinimumBatteryReserveAdjustment,
            "no_charge_window": NoChargeWindowAdjustment,
            "no_discharge_window": NoDischargeWindowAdjustment,
            "max_grid_window": MaxGridWindowAdjustment,
        }[self.directive_type]

        if not isinstance(self.structured_adjustment, expected_type):
            raise ValueError(
                f"structured_adjustment for {self.directive_type} must match {expected_type.__name__}."
            )
        return self


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------


class HourlyPlanItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hour: int = Field(..., ge=0, le=23)
    grid_kwh: float = Field(..., ge=0.0)
    solar_used_kwh: float = Field(..., ge=0.0)
    battery_action: BatteryAction
    battery_kwh: float = Field(..., ge=0.0)
    battery_energy_after_kwh: float = Field(..., ge=0.0)

    @model_validator(mode="after")
    def validate_action_consistency(self) -> HourlyPlanItem:
        if self.battery_action == "idle" and self.battery_kwh != 0.0:
            raise ValueError("battery_kwh must be 0 when battery_action is 'idle'.")
        if self.battery_action in ("charge", "discharge") and self.battery_kwh <= 0.0:
            raise ValueError(f"battery_kwh must be > 0 when battery_action is '{self.battery_action}'.")
        return self


class OptimizeEnergyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    directive_interpretation: list[DirectiveInterpretation]
    hourly_plan: list[HourlyPlanItem] = Field(..., min_length=24, max_length=24)
    total_grid_kwh: float = Field(..., ge=0.0)
    total_cost_bdt: float = Field(..., ge=0.0)
    peak_grid_kwh: float = Field(..., ge=0.0)
    plan_summary: str = Field(..., min_length=1)


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
