"""Stable interface between directive interpretation and the optimizer.

The implementation is added in a later stage.  Keeping the protocol here lets
the optimizer and API be developed independently.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from app.schemas.directives import DirectiveInterpretation


@dataclass(frozen=True, slots=True)
class InterpretationContext:
    """Scenario facts an interpreter may need to resolve a note."""

    battery_capacity_kwh: float


class DirectiveInterpreter(Protocol):
    async def interpret(
        self,
        notes: Sequence[str],
        context: InterpretationContext,
    ) -> list[DirectiveInterpretation]:
        """Return exactly one interpretation per note, in input order."""
        ...
