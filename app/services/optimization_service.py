"""Application service that orchestrates interpretation and optimization.

This file is intentionally the only place where the LLM boundary and optimizer
boundary meet. Person 1 wires their `DirectiveInterpreter` here (or passes it
via `app/api/dependencies.py`), and Person 2's `HighsEnergyOptimizer` solves
the 24-hour LP and verifies the schedule.
"""

from __future__ import annotations

from app.config import Settings
from app.directive_interpretation.interpreter import (
    DirectiveInterpreter,
    InterpretationContext,
)
from app.optimizer.solver import (
    EnergyOptimizer,
    HighsEnergyOptimizer,
    OptimizationInput,
)
from app.optimizer.validator import verify_schedule
from app.schemas.request import OptimizeEnergyRequest
from app.schemas.response import OptimizeEnergyResponse


class PipelineNotReadyError(RuntimeError):
    """The interpretation/optimization pipeline is not fully wired yet."""

    public_message = "The optimization pipeline is not available yet."


class OptimizationService:
    def __init__(
        self,
        settings: Settings,
        interpreter: DirectiveInterpreter | None = None,
        optimizer: EnergyOptimizer | None = None,
    ) -> None:
        self._settings = settings
        self._interpreter = interpreter
        self._optimizer: EnergyOptimizer = optimizer or HighsEnergyOptimizer(
            time_limit_seconds=settings.optimization_time_limit_seconds
        )

    async def optimize(
        self, request: OptimizeEnergyRequest
    ) -> OptimizeEnergyResponse:
        if self._interpreter is None:
            raise PipelineNotReadyError

        context = InterpretationContext(
            battery_capacity_kwh=float(request.battery.capacity_kwh)
        )
        directives = await self._interpreter.interpret(
            request.operator_notes, context
        )

        result = self._optimizer.solve(
            OptimizationInput(
                scenario=request,
                directives=tuple(directives),
            )
        )

        response = OptimizeEnergyResponse(
            scenario_id=request.scenario_id,
            directive_interpretation=list(directives),
            hourly_plan=result.hourly_plan,
            total_grid_kwh=result.total_grid_kwh,
            total_cost_bdt=result.total_cost_bdt,
            peak_grid_kwh=result.peak_grid_kwh,
            plan_summary=result.plan_summary,
        )

        violations = verify_schedule(request, response)
        if violations:
            raise RuntimeError(
                f"Generated schedule failed internal verification: {violations}"
            )

        return response
