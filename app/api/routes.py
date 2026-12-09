"""HTTP routes required by the Problem Statement."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.dependencies import OptimizationServiceDep
from app.schemas.request import OptimizeEnergyRequest
from app.schemas.response import HealthResponse, OptimizeEnergyResponse

router = APIRouter()


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Readiness check",
)
async def health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.post(
    "/optimize-energy",
    response_model=OptimizeEnergyResponse,
    summary="Interpret operator notes and optimize the 24-hour schedule",
)
async def optimize_energy(
    request: OptimizeEnergyRequest,
    service: OptimizationServiceDep,
) -> OptimizeEnergyResponse:
    return await service.optimize(request)
