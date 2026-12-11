import uuid

import httpx
import pytest

from backend.api import admin as admin_mod
from backend.api import interview as interview_mod
from backend.core import store
from backend.core.config import Settings
from backend.core.schemas import UserProfile
from backend.main import app
from backend.security.auth import GUEST_USER


def client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_history_shape_and_order():
    uid = GUEST_USER.id
    old, new, other = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    store.store_generic(store._interviews, old, {
        "user_id": uid, "job_role": "Dev", "scores": [], "total_questions": 15,
        "created_at": "2020-01-01T00:00:00+00:00"})
    store.store_generic(store._cover_letters, new, {
        "user_id": uid, "company_name": "Acme", "job_title": "Eng", "content": "hi",
        "created_at": "2030-01-01T00:00:00+00:00"})
    store.store_generic(store._cover_letters, other, {
        "user_id": uuid.uuid4(), "company_name": "Secret", "created_at": "2031-01-01T00:00:00+00:00"})
    try:
        async with client() as c:
            r = await c.get("/api/history")
        assert r.status_code == 200
        items = r.json()["items"]
        assert set(items[0]) == {"id", "type", "title", "summary", "created_at"}
        ids = [i["id"] for i in items]
        assert str(other) not in ids
        assert ids.index(str(new)) < ids.index(str(old))
        assert next(i for i in items if i["id"] == str(new))["type"] == "cover_letter"
    finally:
        for s, k in ((store._interviews, old), (store._cover_letters, new), (store._cover_letters, other)):
            s.pop(k, None)


async def test_reviews_hide_email():
    async with client() as c:
        r = await c.post("/api/reviews", json={
            "name": "A", "email": "a@b.com", "review": "great", "profession": "dev"})
        assert r.status_code == 201
        assert "email" not in r.json() and "user_id" not in r.json()
        r = await c.get("/api/reviews")
    for item in r.json()["reviews"]:
        assert "email" not in item and "user_id" not in item
        assert "review_id" in item and "name" in item


async def test_admin_token(monkeypatch):
    async with client() as c:
        monkeypatch.setattr(admin_mod, "get_settings", lambda: Settings(admin_token=""))
        assert (await c.get("/api/admin/stats", headers={"X-Admin-Token": "x"})).status_code == 403
        monkeypatch.setattr(admin_mod, "get_settings", lambda: Settings(admin_token="secret"))
        assert (await c.get("/api/admin/stats")).status_code == 403
        assert (await c.get("/api/admin/stats", headers={"X-Admin-Token": "bad"})).status_code == 403
        r = await c.get("/api/admin/stats", headers={"X-Admin-Token": "secret"})
        assert r.status_code == 200
        assert (await c.get("/api/health")).status_code == 200


def test_question_cleaning_strips_difficulty():
    qs = interview_mod._parse_questions(
        "[technical] [medium] Explain how you would design a cache\n"
        "medium Explain how you would shard a database\n"
        "behavioral hard Tell me about a conflict\n")
    assert qs[0]["question"] == "Explain how you would design a cache"
    assert qs[1]["question"] == "Explain how you would shard a database"
    assert qs[2]["question"] == "Tell me about a conflict"
    assert qs[2]["category"] == "behavioral" and qs[2]["difficulty"] == "hard"


def test_evaluation_score_parsing():
    assert interview_mod._parse_evaluation("**Score:** 7/10\nSTRENGTHS:\n- a")["score"] == 7
    assert interview_mod._parse_evaluation("SCORE: 9\n")["score"] == 9


async def test_bad_uuid_422():
    async with client() as c:
        assert (await c.post("/api/applications", json={"job_id": "nope"})).status_code == 422
        assert (await c.post("/api/interviews", json={"resume_id": "nope"})).status_code == 422
        assert (await c.patch("/api/applications/nope", json={"status": "applied"})).status_code == 422


async def test_application_patch_updates():
    async with client() as c:
        r = await c.post("/api/applications", json={})
        aid = r.json()["id"]
        r = await c.patch(f"/api/applications/{aid}", json={"status": "applied", "notes": "n"})
        assert r.status_code == 200 and r.json()["status"] == "applied"
        assert (await c.patch(f"/api/applications/{uuid.uuid4()}", json={})).status_code == 404


async def test_interview_ownership_and_llm_failure(monkeypatch):
    sid = uuid.uuid4()
    store.store_generic(store._interviews, sid, {
        "user_id": uuid.uuid4(), "questions": [{"question": "q"}], "scores": [], "answers": []})
    async with client() as c:
        assert (await c.get(f"/api/interviews/{sid}")).status_code == 404
        assert (await c.post(f"/api/interviews/{sid}/answer",
                             json={"question_index": 0, "answer": "x"})).status_code == 404

    async def boom(*a, **k):
        raise RuntimeError("All LLM models failed")

    monkeypatch.setattr(interview_mod._router, "complete", boom)
    async with client() as c:
        assert (await c.post("/api/interviews", json={"job_role": "dev"})).status_code == 502
    mine = uuid.uuid4()
    store.store_generic(store._interviews, mine, {
        "user_id": GUEST_USER.id, "questions": [{"question": "q"}], "scores": [], "answers": []})
    async with client() as c:
        assert (await c.post(f"/api/interviews/{mine}/answer",
                             json={"question_index": 0, "answer": "x"})).status_code == 502
        assert (await c.post(f"/api/interviews/{mine}/answer",
                             json={"question_index": 5, "answer": "x"})).status_code == 422
        assert (await c.post(f"/api/interviews/{mine}/answer",
                             json={"question_index": 0, "answer": "x" * 6000})).status_code == 422


def test_optimizer_pipeline_compiled():
    from backend.graphs.resume_optimizer_graph import resume_optimizer_pipeline
    assert hasattr(resume_optimizer_pipeline, "ainvoke")
