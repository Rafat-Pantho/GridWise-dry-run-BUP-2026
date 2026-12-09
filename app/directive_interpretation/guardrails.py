"""Deterministic directive guardrails.

Implementation lands with the LLM parser stage.  The guardrail validates the
one-entry-per-note mapping, directive type/applies semantics, hour lists,
numeric ranges, and scenario-specific limits (battery capacity) before the
optimizer receives any directive.
"""

from __future__ import annotations


class GuardrailError(ValueError):
    """Untrusted directive data failed deterministic validation."""

    code = "directive_guardrail_error"
    public_message = "The interpreted directives failed validation."
