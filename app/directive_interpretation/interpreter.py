"""LLM-backed operator-note interpreter with deterministic post-validation."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from app.directive_interpretation.guardrails import validate_directives
from app.llm.client import TextGenerationClient
from app.llm.exceptions import LLMValidationError
from app.llm.parser import parse_interpretations
from app.llm.prompts import SYSTEM_INSTRUCTION, build_interpretation_prompt
from app.schemas.directives import DirectiveInterpretation

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class InterpretationContext:
    """Scenario facts an interpreter may use for explicit conversions."""

    battery_capacity_kwh: float


class DirectiveInterpreter(Protocol):
    async def interpret(
        self,
        notes: Sequence[str],
        context: InterpretationContext,
    ) -> list[DirectiveInterpretation]:
        """Return exactly one interpretation per note, in input order."""
        ...


class GeminiDirectiveInterpreter:
    """Interpret all notes in a single model request and guard its output."""

    def __init__(self, client: TextGenerationClient) -> None:
        self._client = client

    async def interpret(
        self,
        notes: Sequence[str],
        context: InterpretationContext,
    ) -> list[DirectiveInterpretation]:
        if not 1 <= len(notes) <= 3:
            raise LLMValidationError("expected one to three operator notes")
        if any(not isinstance(note, str) or not note.strip() for note in notes):
            raise LLMValidationError("operator notes must be non-empty strings")

        prompt = build_interpretation_prompt(
            notes,
            battery_capacity_kwh=context.battery_capacity_kwh,
        )
        output_text = await self._client.generate_text(
            prompt,
            system_instruction=SYSTEM_INSTRUCTION,
        )
        raw_directives = parse_interpretations(output_text)
        validated = validate_directives(
            raw_directives,
            expected_note_count=len(notes),
            battery_capacity_kwh=context.battery_capacity_kwh,
        )
        return validated
