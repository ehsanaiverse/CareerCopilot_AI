"""Career plan PDF export: builder robustness + endpoint status codes."""

from __future__ import annotations

import uuid

import httpx
import pymupdf
import pytest

from backend.core.store import _career_plans, store_generic
from backend.security.auth import GUEST_USER
from backend.services.plan_pdf import build_plan_pdf


def _text(pdf: bytes) -> str:
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    return "\n".join(page.get_text() for page in doc)


FULL_PLAN = {
    "current_state": "Python developer with 4 years of experience",
    "target_state": "Senior machine learning engineer",
    "skill_gaps": [{"skill": "PyTorch", "priority": 1}, "MLOps"],
    "learning_priorities": ["Master Python", "Deep learning"],
    "roadmap_steps": [
        {"step": 1, "title": "Foundations", "duration": "4 weeks",
         "topics": ["Linear algebra"], "resources": ["Course A"], "practice": "Build a classifier"},
    ],
    "portfolio_projects": [
        {"name": "Recommender", "difficulty": "medium", "description": "Build one",
         "technologies": ["Python", "SQL"], "estimated_time": "3 weeks"},
    ],
    "application_strategy": {"networking": ["Attend meetups"], "job_search": ["Apply weekly"]},
}


def test_full_plan_is_a_pdf_with_expected_content():
    pdf = build_plan_pdf("Machine Learning Engineer", FULL_PLAN)
    assert pdf.startswith(b"%PDF")
    text = _text(pdf)
    for expected in ("Career Plan", "Machine Learning Engineer", "Roadmap", "Foundations",
                     "PyTorch", "Recommender", "Networking"):
        assert expected in text


@pytest.mark.parametrize("plan", [{}, None, "just a string", {"roadmap_steps": None, "skill_gaps": None},
                                  {"roadmap_steps": ["plain text step", 5, None], "skill_gaps": [None, 3],
                                   "application_strategy": "not a dict", "llm_used": False}])
def test_empty_or_odd_plans_do_not_crash(plan):
    pdf = build_plan_pdf("Data Engineer", plan)
    assert pdf.startswith(b"%PDF")
    assert "Career Plan" in _text(pdf)


def test_empty_plan_explains_itself():
    assert "no detailed sections" in _text(build_plan_pdf("X", {}))


def test_non_ascii_text_is_rendered():
    plan = {"current_state": "Café résumé — “smart quotes” • naïve Привет Ωmega"}
    text = _text(build_plan_pdf("Ingénieur données", plan))
    for token in ("Café", "résumé", "—", "“smart quotes”", "naïve", "Привет", "Ingénieur"):
        assert token in text


def test_markup_in_plan_text_is_escaped_not_interpreted():
    text = _text(build_plan_pdf("<b>Role</b>", {"current_state": "<script>alert(1)</script>"}))
    assert "<script>alert(1)</script>" in text
    assert "<b>Role</b>" in text


@pytest.fixture
async def client():
    from backend.main import app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def test_endpoint_bad_id_is_422(client):
    assert (await client.get("/api/career/plan/not-a-uuid/pdf")).status_code == 422


async def test_endpoint_unknown_id_is_404(client):
    assert (await client.get(f"/api/career/plan/{uuid.uuid4()}/pdf")).status_code == 404


async def test_endpoint_returns_pdf_for_stored_plan(client):
    pid = uuid.uuid4()
    store_generic(_career_plans, pid, {"user_id": GUEST_USER.id, "target_role": "ML Engineer", "plan": FULL_PLAN})
    resp = await client.get(f"/api/career/plan/{pid}/pdf")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.content.startswith(b"%PDF")


async def test_endpoint_hides_other_users_plans(client):
    pid = uuid.uuid4()
    store_generic(_career_plans, pid, {"user_id": uuid.uuid4(), "target_role": "x", "plan": {}})
    assert (await client.get(f"/api/career/plan/{pid}/pdf")).status_code == 404
