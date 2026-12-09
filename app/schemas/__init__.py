"""Shared Pydantic contracts for the GridWise API."""

from app.schemas.directives import (
    SUPPORTED_DIRECTIVE_TYPES,
    DirectiveInterpretation,
    MaxGridWindowAdjustment,
    MaxGridWindowInterpretation,
    MinimumBatteryReserveAdjustment,
    MinimumBatteryReserveInterpretation,
    NoChargeWindowAdjustment,
    NoChargeWindowInterpretation,
    NoDischargeWindowAdjustment,
    NoDischargeWindowInterpretation,
    NoOpInterpretation,
    SolarReductionAdjustment,
    SolarReductionInterpretation,
)
from app.schemas.request import BatteryInput, HourlyInput, OptimizeEnergyRequest
from app.schemas.response import (
    HealthResponse,
    HourlyPlanEntry,
    OptimizeEnergyResponse,
)

__all__ = [
    "BatteryInput",
    "DirectiveInterpretation",
    "HealthResponse",
    "HourlyInput",
    "HourlyPlanEntry",
    "MaxGridWindowAdjustment",
    "MaxGridWindowInterpretation",
    "MinimumBatteryReserveAdjustment",
    "MinimumBatteryReserveInterpretation",
    "NoChargeWindowAdjustment",
    "NoChargeWindowInterpretation",
    "NoDischargeWindowAdjustment",
    "NoDischargeWindowInterpretation",
    "NoOpInterpretation",
    "OptimizeEnergyRequest",
    "OptimizeEnergyResponse",
    "SUPPORTED_DIRECTIVE_TYPES",
    "SolarReductionAdjustment",
    "SolarReductionInterpretation",
]
