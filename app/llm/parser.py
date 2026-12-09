"""LLM response parsing.

Implemented in the prompt/parser stage.  The parser will strip optional Markdown
fences, reject non-JSON content, and hand raw objects to deterministic
normalization and guardrails.
"""
