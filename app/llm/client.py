"""Gemini HTTPX client.

Implemented in the LLM client stage.  It will use ``GEMINI_API_KEY`` and
``GEMINI_MODEL``, bounded retries with exponential backoff and jitter, strict
timeouts, connection reuse, and safe provider-independent exceptions.
"""
