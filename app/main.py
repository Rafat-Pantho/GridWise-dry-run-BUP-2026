"""FastAPI HTTP service for GridWise LLM-Assisted Energy Optimization.

Exposes:
- GET  /health
- POST /optimize-energy
"""

from __future__ import annotations

import logging

from fastapi import Depends, FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.directives import DirectiveValidationError
from app.interpreter import (
    DirectiveInterpreter,
    InterpreterError,
    get_default_interpreter,
)
from app.optimizer import OptimizationInfeasibleError, solve_energy_schedule
from app.schemas import (
    HealthResponse,
    OptimizeEnergyRequest,
    OptimizeEnergyResponse,
)
from app.validator import verify_schedule

logger = logging.getLogger("gridwise.api")


def get_interpreter() -> DirectiveInterpreter:
    """FastAPI dependency returning the active DirectiveInterpreter.

    Override via `app.dependency_overrides[get_interpreter] = ...` in tests
    or swap `get_default_interpreter()` in `app/interpreter.py` when stitching
    Person 1's LLM interpreter.
    """
    return get_default_interpreter()


def create_app() -> FastAPI:
    app = FastAPI(
        title="GridWise Energy Optimization API",
        version="1.0.0",
        description=(
            "BUP CSE Fest 2026 GridWise HTTP service exposing GET /health and "
            "POST /optimize-energy."
        ),
    )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        # Controlled 422 response without leaking internal stack traces or secrets.
        safe_errors = [
            {
                "loc": list(err.get("loc", [])),
                "msg": str(err.get("msg", "Invalid input")),
                "type": str(err.get("type", "value_error")),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
<<<<<<< Updated upstream
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": "Invalid request payload.", "errors": safe_errors},
=======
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
>>>>>>> Stashed changes
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        _request: Request,
        exc: Exception,
    ) -> JSONResponse:
        logger.exception("Unhandled error while processing request: %s", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Internal server error."},
        )

    @app.get(
        "/health",
        response_model=HealthResponse,
        status_code=status.HTTP_200_OK,
        tags=["health"],
    )
    async def health() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.post(
        "/optimize-energy",
        response_model=OptimizeEnergyResponse,
        status_code=status.HTTP_200_OK,
        tags=["optimization"],
    )
    async def optimize_energy(
        payload: OptimizeEnergyRequest,
        interpreter: DirectiveInterpreter = Depends(get_interpreter),
    ) -> OptimizeEnergyResponse | JSONResponse:
        try:
            directives = await interpreter.interpret(payload)
        except InterpreterError as exc:
            logger.warning("Directive interpreter error for %s: %s", payload.scenario_id, exc)
            return JSONResponse(
                status_code=status.HTTP_502_BAD_GATEWAY,
                content={"detail": "Directive interpretation service failed."},
            )

        try:
            response = solve_energy_schedule(payload, directives)
        except DirectiveValidationError as exc:
            logger.warning("Directive validation failed for %s: %s", payload.scenario_id, exc)
            return JSONResponse(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                content={"detail": f"Invalid directive interpretation: {exc}"},
            )
        except OptimizationInfeasibleError as exc:
            logger.warning("Optimization infeasible for %s: %s", payload.scenario_id, exc)
            return JSONResponse(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                content={"detail": f"Infeasible optimization problem: {exc}"},
            )

        # Final deterministic self-check before returning
        violations = verify_schedule(payload, response)
        if violations:
            logger.error("Schedule verification failed for %s: %s", payload.scenario_id, violations)
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={"detail": "Generated schedule failed internal constraint verification."},
            )

        return response

    return app


app = create_app()
