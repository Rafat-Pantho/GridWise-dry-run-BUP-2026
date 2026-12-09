"""FastAPI dependencies shared by routes and tests."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from app.config import Settings, get_settings
from app.directive_interpretation.interpreter import DirectiveInterpreter
from app.services.optimization_service import OptimizationService


def get_app_settings() -> Settings:
    return get_settings()


SettingsDep = Annotated[Settings, Depends(get_app_settings)]


def get_directive_interpreter(request: Request) -> DirectiveInterpreter:
    return request.app.state.directive_interpreter


DirectiveInterpreterDep = Annotated[
    DirectiveInterpreter, Depends(get_directive_interpreter)
]


def get_optimization_service(
    settings: SettingsDep,
    interpreter: DirectiveInterpreterDep,
) -> OptimizationService:
    return OptimizationService(settings, interpreter=interpreter)


OptimizationServiceDep = Annotated[
    OptimizationService, Depends(get_optimization_service)
]
