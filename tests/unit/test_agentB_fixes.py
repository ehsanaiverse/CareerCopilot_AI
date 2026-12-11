"""Agent B fixes: LLM routing, metrics, rate limit, chat/career helpers (no network)."""

import asyncio
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.core.errors import LLMUnavailableError
from backend.observability.metrics import metrics
from backend.services import llm_service
from backend.services.llm_service import ModelRouter, sanitize_error


def _router():
    return ModelRouter()


def test_fallback_never_returns_failed_model():
    r = _router()
    for provider, models in llm_service._PROVIDER_MODELS.items():
        for m in models:
            fb = r._fallback_model(m)
            assert fb != m
    assert r._fallback_model("groq/does-not-exist") in llm_service._PROVIDER_MODELS["groq"]


def test_stale_groq_models_removed():
    joined = " ".join(llm_service._PROVIDER_MODELS["groq"]) + " ".join(llm_service._COST_TABLE)
    assert "llama" not in joined and "mixtral" not in joined


def test_both_fail_raises_without_key():
    r = _router()
    calls = []

    async def boom(**kw):
        calls.append(kw["model"])
        raise Exception("Error code: 401 invalid_api_key gsk_ABCDEF1234567890secret")

    r._call_llm = boom
    with pytest.raises(LLMUnavailableError) as ei:
        asyncio.run(r.complete(messages=[{"role": "user", "content": "x"}], model=None, use_cache=False))
    assert "gsk_" not in str(ei.value)
    assert "invalid API key" in str(ei.value)
    assert len(calls) == 2 and calls[0] != calls[1]


def test_explicit_model_not_swapped():
    r = _router()
    calls = []

    async def boom(**kw):
        calls.append(kw["model"])
        raise Exception("model_not_found")

    r._call_llm = boom
    with pytest.raises(LLMUnavailableError) as ei:
        asyncio.run(r.complete(messages=[{"role": "user", "content": "x"}], model="groq/nope", use_cache=False))
    assert calls == ["groq/nope"]
    assert "model not found" in str(ei.value)


def test_sanitize():
    t = sanitize_error("bad key gsk_abc123XYZ and sk-proj-abcd and AIzaSyDEF")
    assert "gsk_" not in t and "sk-" not in t and "AIza" not in t


def test_metrics_after_mocked_call(monkeypatch):
    r = _router()
    fake = SimpleNamespace(content="hello world", usage_metadata={"input_tokens": 10, "output_tokens": 5})
    chat = SimpleNamespace(ainvoke=AsyncMock(return_value=fake))
    monkeypatch.setattr(r, "_build_chat_model", lambda *a, **k: chat)
    before = metrics.counter("total_llm_calls")
    tok = metrics.counter("total_tokens")
    out = asyncio.run(r.complete(messages=[{"role": "user", "content": "hi"}], model="groq/openai/gpt-oss-20b", use_cache=False))
    assert out == "hello world"
    assert metrics.counter("total_llm_calls") == before + 1
    assert metrics.counter("total_tokens") == tok + 15


def test_metrics_failure_and_estimate(monkeypatch):
    r = _router()
    chat = SimpleNamespace(ainvoke=AsyncMock(side_effect=Exception("429 rate limit")))
    monkeypatch.setattr(r, "_build_chat_model", lambda *a, **k: chat)
    before = metrics.counter("total_llm_calls")
    with pytest.raises(LLMUnavailableError) as ei:
        asyncio.run(r.complete(messages=[{"role": "user", "content": "hi"}], model="groq/x", use_cache=False))
    assert "rate limited" in str(ei.value)
    assert metrics.counter("total_llm_calls") == before + 1


def test_stream_raises_when_all_fail(monkeypatch):
    r = _router()

    class Bad:
        def astream(self, m):
            raise Exception("401 gsk_zzzzzzzz")

    monkeypatch.setattr(r, "_build_chat_model", lambda *a, **k: Bad())

    async def run():
        return [c async for c in r.stream("hi", model="groq/openai/gpt-oss-20b")]

    with pytest.raises(LLMUnavailableError) as ei:
        asyncio.run(run())
    assert "gsk_" not in str(ei.value)


def test_rate_limiter_in_memory_and_429_json(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.security import rate_limit as rl

    lim = rl.RateLimiter(max_requests=2, window_seconds=60)
    monkeypatch.setattr(rl, "rate_limiter", lim)
    app = FastAPI()
    app.add_middleware(rl.RateLimitMiddleware)

    @app.get("/x")
    def x():
        return {"ok": 1}

    c = TestClient(app)
    assert c.get("/x").status_code == 200
    assert c.get("/x").status_code == 200
    r = c.get("/x")
    assert r.status_code == 429
    assert r.json() == {"detail": "Too many requests"}
    assert r.headers["Retry-After"] == "60"
    # different forwarded client is not limited
    assert c.get("/x", headers={"X-Forwarded-For": "9.9.9.9, 1.1.1.1"}).status_code == 200


def test_inmemory_evicts_empty_keys():
    from backend.security.rate_limit import InMemoryRateLimiter

    l = InMemoryRateLimiter(1, 60)
    l.remaining("nobody")
    assert "nobody" not in l._hits


def test_career_plan_context_string():
    from backend.core.store import _career_plans, store_generic
    from backend.graphs.chat_graph import _get_career_plan_context

    uid = uuid.uuid4()
    assert asyncio.run(_get_career_plan_context({"user_id": uid})) == "no plan yet"
    store_generic(_career_plans, uuid.uuid4(), {"user_id": uid, "target_role": "Data Analyst",
                  "plan": {"current_state": "x", "skill_gaps": [{"skill": "sql"}]}})
    out = asyncio.run(_get_career_plan_context({"user_id": uid}))
    assert isinstance(out, str) and "Data Analyst" in out and "sql" in out


def test_ml_role_detection():
    from backend.graphs.career_graph import _is_ml_role

    assert _is_ml_role("Machine Learning Engineer") and _is_ml_role("AI Engineer")
    assert not _is_ml_role("Plumber") and not _is_ml_role("Email Marketer")


def test_current_state_text():
    from backend.graphs.career_graph import _current_state_text

    t = _current_state_text({"summary": "Dev", "skills": [{"name": "python"}], "years_experience": 3})
    assert "Dev" in t and "python" in t and "3" in t


def test_html_not_ml():
    from backend.graphs.career_graph import _is_ml_role

    assert not _is_ml_role("HTML developer")
    assert _is_ml_role("ML Engineer")
