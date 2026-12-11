"""Shared exception types."""

from __future__ import annotations

import re


class LLMUnavailableError(RuntimeError):
    """Raised when every configured LLM model failed (bad key, unknown model, quota, outage).

    API routes should catch this and answer HTTP 502 with a short, key-free message.
    Subclasses RuntimeError so older ``except RuntimeError`` handlers keep working.
    """


_GENERIC_LLM_DETAIL = "The AI service is unavailable. Please try again."
_KEY_RE = re.compile(r"(gsk_|sk-|AIza)[A-Za-z0-9_\-\*\.]*")


def llm_error_detail(exc: BaseException) -> str:
    """Key-free 502 detail for an LLM failure, unwrapping chained exceptions."""
    seen: set[int] = set()
    stack: list[BaseException | None] = [exc]
    depth = 0
    while stack and depth < 20:
        cur = stack.pop(0)
        depth += 1
        if cur is None or id(cur) in seen:
            continue
        seen.add(id(cur))
        if isinstance(cur, LLMUnavailableError):
            return _KEY_RE.sub("***", f"LLM unavailable: {cur}")
        stack.extend([cur.__cause__, cur.__context__])
    return _GENERIC_LLM_DETAIL
