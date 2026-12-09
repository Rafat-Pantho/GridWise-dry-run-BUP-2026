"""FastAPI application factory and safe error handling."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.config import get_settings
from app.optimizer.constraints import DirectiveValidationError
from app.optimizer.solver import OptimizationInfeasibleError
from app.directive_interpretation.interpreter import GeminiDirectiveInterpreter
from app.llm.client import GeminiClient
from app.llm.exceptions import LLMError
from app.services.optimization_service import PipelineNotReadyError

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        gemini_client = GeminiClient(settings)
        app.state.gemini_client = gemini_client
        app.state.directive_interpreter = GeminiDirectiveInterpreter(gemini_client)
        try:
            yield
        finally:
            await gemini_client.aclose()

    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
    app.include_router(router)

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = exc.errors()
        if any(error.get("type") == "json_invalid" for error in errors):
            return JSONResponse(
                status_code=400,
                content={"detail": "Malformed JSON request body."},
            )
        return JSONResponse(
            status_code=422,
            content={"detail": jsonable_encoder(errors)},
        )

    @app.exception_handler(DirectiveValidationError)
    async def directive_validation_handler(
        request: Request, exc: DirectiveValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": f"Invalid directive interpretation: {exc}"},
        )

    @app.exception_handler(OptimizationInfeasibleError)
    async def optimization_infeasible_handler(
        request: Request, exc: OptimizationInfeasibleError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": f"Infeasible optimization problem: {exc}"},
        )

    @app.exception_handler(LLMError)
    async def llm_error_handler(request: Request, exc: LLMError) -> JSONResponse:
        logger.warning("LLM pipeline failed", extra={"error_code": exc.code})
        status_code = 500 if exc.code in {
            "llm_malformed_response",
            "llm_validation_error",
        } else 503
        return JSONResponse(
            status_code=status_code,
            content={"detail": exc.public_message},
        )

    @app.exception_handler(PipelineNotReadyError)
    async def pipeline_not_ready_handler(
        request: Request, exc: PipelineNotReadyError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"detail": exc.public_message},
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        # Log only the exception type. Exception strings and tracebacks can
        # accidentally contain sensitive request/provider details.
        logger.error(
            "Unhandled application error",
            extra={"error_type": type(exc).__name__},
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error."},
        )

    return app


app = create_app()
