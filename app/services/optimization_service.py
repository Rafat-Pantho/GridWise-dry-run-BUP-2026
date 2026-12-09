"""Application service that orchestrates interpretation and optimization.

This file is intentionally the only place where the LLM boundary and optimizer
boundary meet.  The implementation is wired in the LLM/optimizer stages.
"""

from __future__ import annotations

from app.config import Settings
from app.schemas.request import OptimizeEnergyRequest
from app.schemas.response import OptimizeEnergyResponse


class PipelineNotReadyError(RuntimeError):
    """The interpretation/optimization pipeline is not implemented yet."""

    public_message = "The optimization pipeline is not available yet."


class OptimizationService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def optimize(
        self, request: OptimizeEnergyRequest
    ) -> OptimizeEnergyResponse:
        raise PipelineNotReadyError
