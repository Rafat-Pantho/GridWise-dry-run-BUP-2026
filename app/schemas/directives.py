"""Canonical operator-directive schemas.

These models mirror Section 04 and Section 10.2 of the official Problem
Statement.  They are intentionally strict: the LLM output is untrusted and is
normalized/validated by deterministic guardrails before it reaches the
optimizer.
"""

from __future__ import annotations

from typing import Annotated, Literal, TypeAlias, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator

# JSON values are validated strictly.  In Pydantic strict mode a float field
# accepts an int (e.g. factor=1) but rejects numeric strings such as "0.2".
Hour = Annotated[int, Field(strict=True, ge=0, le=23)]
NonNegativeFinite = Annotated[float, Field(ge=0, allow_inf_nan=False)]
UnitInterval = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class _DirectiveBase(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
    )

    note_index: Annotated[int, Field(strict=True, ge=0)]
    applies: bool
    directive_type: str
    structured_adjustment: object | None
    explanation: str = Field(max_length=2_000)


class _WindowAdjustment(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    hours: list[Hour] = Field(min_length=1, max_length=24)

    @field_validator("hours")
    @classmethod
    def _hours_must_be_unique_and_sorted(cls, hours: list[int]) -> list[int]:
        if len(set(hours)) != len(hours):
            raise ValueError("hours must not contain duplicates")
        if hours != sorted(hours):
            raise ValueError("hours must be sorted in ascending order")
        return hours


class SolarReductionAdjustment(_WindowAdjustment):
    factor: UnitInterval


class MinimumBatteryReserveAdjustment(_WindowAdjustment):
    minimum_energy_kwh: NonNegativeFinite


class NoChargeWindowAdjustment(_WindowAdjustment):
    pass


class NoDischargeWindowAdjustment(_WindowAdjustment):
    pass


class MaxGridWindowAdjustment(_WindowAdjustment):
    max_grid_kwh: NonNegativeFinite


class NoOpInterpretation(_DirectiveBase):
    applies: Literal[False]
    directive_type: Literal["no_op"]
    structured_adjustment: None = None


class SolarReductionInterpretation(_DirectiveBase):
    applies: Literal[True]
    directive_type: Literal["solar_reduction"]
    structured_adjustment: SolarReductionAdjustment


class MinimumBatteryReserveInterpretation(_DirectiveBase):
    applies: Literal[True]
    directive_type: Literal["minimum_battery_reserve"]
    structured_adjustment: MinimumBatteryReserveAdjustment


class NoChargeWindowInterpretation(_DirectiveBase):
    applies: Literal[True]
    directive_type: Literal["no_charge_window"]
    structured_adjustment: NoChargeWindowAdjustment


class NoDischargeWindowInterpretation(_DirectiveBase):
    applies: Literal[True]
    directive_type: Literal["no_discharge_window"]
    structured_adjustment: NoDischargeWindowAdjustment


class MaxGridWindowInterpretation(_DirectiveBase):
    applies: Literal[True]
    directive_type: Literal["max_grid_window"]
    structured_adjustment: MaxGridWindowAdjustment


DirectiveInterpretation: TypeAlias = Annotated[
    Union[
        SolarReductionInterpretation,
        MinimumBatteryReserveInterpretation,
        NoChargeWindowInterpretation,
        NoDischargeWindowInterpretation,
        MaxGridWindowInterpretation,
        NoOpInterpretation,
    ],
    Field(discriminator="directive_type"),
]

SUPPORTED_DIRECTIVE_TYPES: frozenset[str] = frozenset(
    {
        "solar_reduction",
        "minimum_battery_reserve",
        "no_charge_window",
        "no_discharge_window",
        "max_grid_window",
        "no_op",
    }
)
