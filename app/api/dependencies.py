"""FastAPI dependencies shared by routes and tests."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from app.config import Settings, get_settings
from app.services.optimization_service import OptimizationService


def get_app_settings() -> Settings:
    return get_settings()


SettingsDep = Annotated[Settings, Depends(get_app_settings)]


def get_optimization_service(settings: SettingsDep) -> OptimizationService:
    return OptimizationService(settings)


OptimizationServiceDep = Annotated[
    OptimizationService, Depends(get_optimization_service)
]
