"""Optimizer boundary.

The LLM never computes the schedule.  It only produces validated directives.
The optimizer receives the original scenario plus those validated directives and
returns a plan; a teammate can replace this module without touching the LLM or
API layers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.schemas.directives import DirectiveInterpretation
from app.schemas.request import OptimizeEnergyRequest
from app.schemas.response import HourlyPlanEntry


@dataclass(frozen=True, slots=True)
class OptimizationInput:
    scenario: OptimizeEnergyRequest
    directives: tuple[DirectiveInterpretation, ...]


@dataclass(frozen=True, slots=True)
class OptimizationResult:
    hourly_plan: list[HourlyPlanEntry]
    total_grid_kwh: float
    total_cost_bdt: float
    peak_grid_kwh: float
    plan_summary: str


class EnergyOptimizer(Protocol):
    def solve(self, data: OptimizationInput) -> OptimizationResult:
        """Return a valid cost-minimizing 24-hour plan."""
        ...
