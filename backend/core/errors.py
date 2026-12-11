"""Shared exception types."""

from __future__ import annotations


class LLMUnavailableError(RuntimeError):
    """Raised when every configured LLM model failed (bad key, unknown model, quota, outage).

    API routes should catch this and answer HTTP 502 with a short, key-free message.
    Subclasses RuntimeError so older ``except RuntimeError`` handlers keep working.
    """
