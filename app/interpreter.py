"""Pluggable interface for Person 1's LLM directive interpreter & guardrails.

To stitch Person 1's implementation into the API:
1. Implement a class with `async def interpret(self, request: OptimizeEnergyRequest) -> list[DirectiveInterpretation]`
   (matching the `DirectiveInterpreter` protocol below).
2. Return your instance from `get_default_interpreter()` (or override FastAPI's
   `get_interpreter` dependency in `app.main` / tests).

Note: The official GridWise challenge REQUIRES a language-capable generative model
in this path for final submission. `NoOpDirectiveInterpreter` is strictly a local
development stub until Person 1's LLM module is connected.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from app.schemas import DirectiveInterpretation, OptimizeEnergyRequest


class InterpreterError(RuntimeError):
    """Raised when the LLM interpreter fails or times out."""


@runtime_checkable
class DirectiveInterpreter(Protocol):
    """Contract between Person 1 (LLM + Guardrails) and Person 2 (API + Optimizer)."""

    async def interpret(
        self,
        request: OptimizeEnergyRequest,
    ) -> list[DirectiveInterpretation]:
        """Interpret every note in `request.operator_notes` into a validated directive.

        Must return exactly `len(request.operator_notes)` items in `note_index`
        order `0..N-1`.
        """
        ...


class NoOpDirectiveInterpreter:
    """Safe placeholder interpreter used before Person 1's LLM module is wired in."""

    async def interpret(
        self,
        request: OptimizeEnergyRequest,
    ) -> list[DirectiveInterpretation]:
        return [
            DirectiveInterpretation(
                note_index=idx,
                applies=False,
                directive_type="no_op",
                structured_adjustment=None,
                explanation=(
                    "Placeholder no-op interpreter active; connect Person 1's LLM "
                    "interpreter in app/interpreter.py."
                ),
            )
            for idx in range(len(request.operator_notes))
        ]


def get_default_interpreter() -> DirectiveInterpreter:
    """Factory returning the active DirectiveInterpreter instance.

    Person 1: replace `NoOpDirectiveInterpreter()` with your LLM interpreter here.
    """
    return NoOpDirectiveInterpreter()
