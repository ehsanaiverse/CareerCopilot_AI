"""LLM error reporting: llm_error_detail, classify_error, endpoint 502 details (no network)."""

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient

from backend.core.errors import LLMUnavailableError, llm_error_detail
from backend.services.llm_service import ModelRouter, classify_error


def test_detail_finds_wrapped_error():
    inner = LLMUnavailableError("model not found (model m)")
    try:
        try:
            raise inner
        except LLMUnavailableError as e:
            raise RuntimeError("Failed to generate cover letter: x") from e
    except RuntimeError as outer:
        assert "model not found" in llm_error_detail(outer)
        assert llm_error_detail(outer).startswith("LLM unavailable: ")


def test_detail_generic_for_unrelated():
    d = llm_error_detail(ValueError("secret stuff"))
    assert d == "The AI service is unavailable. Please try again."


def test_detail_masks_key():
    d = llm_error_detail(LLMUnavailableError("bad gsk_abc123DEF456 (model m)"))
    assert "gsk_abc123" not in d


def test_detail_cycle_safe():
    a, b = RuntimeError("a"), RuntimeError("b")
    a.__cause__, b.__cause__ = b, a
    assert "unavailable" in llm_error_detail(a).lower()


def test_classify_model_not_found():
    e = Exception("Error code: 404 - {'error': {'message': 'The model `x` does not exist...', 'code': 'model_not_found'}}")
    assert classify_error(e) == "model not found"


def test_classify_invalid_key():
    e = Exception("Error code: 401 - {'error': {'message': 'Invalid API Key', 'code': 'invalid_api_key'}}")
    assert classify_error(e).startswith("invalid API key")


def test_classify_rate_limit():
    e = Exception("Error code: 429 - {'error': {'message': 'Rate limit reached', 'code': 'rate_limit_exceeded'}}")
    assert classify_error(e) == "rate limited"


def test_classify_no_false_positive_on_words():
    assert classify_error(Exception("missing api key header permission note")) == "provider error"


@pytest.mark.asyncio
async def test_endpoints_surface_reason(monkeypatch):
    async def boom(self, *a, **k):
        raise LLMUnavailableError("model not found (model m)")

    monkeypatch.setattr(ModelRouter, "complete", boom)
    from backend.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.post("/api/cover-letters", json={"company_name": "A", "job_title": "B", "job_description": "x"})
        assert r.status_code == 502 and "model not found" in r.json()["detail"], r.text
        r = await c.post("/api/interviews", json={"job_role": "engineer"})
        assert r.status_code == 502 and "model not found" in r.json()["detail"], r.text
