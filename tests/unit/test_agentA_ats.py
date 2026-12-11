"""Agent A: word boundaries, ATS scoring, embeddings, upload extraction, UUID validation."""

import httpx
import pytest

from backend.core.schemas import ResumeProfile, Skill
from backend.graphs.ats_graph import _load_profile, ats_pipeline
from backend.services.ats_engine import (
    _education_score,
    _semantic_score,
    calculate_ats_score,
)
from backend.services.embeddings import EmbeddingService
from backend.services.resume_parser import (
    _extract_skills,
    extract_text_from_bytes,
    find_skills_in_text,
)

JD = "We need a Python and Docker engineer with Kubernetes and PostgreSQL. 3 years of experience."
RESUME = "Senior engineer. Built services in Python and Docker with PostgreSQL. Email a@b.com"


def test_word_boundaries():
    assert "java" not in find_skills_in_text("expert in javascript")
    assert "java" in find_skills_in_text("expert in Java, and more")
    assert "go" not in find_skills_in_text("uses mongo daily")
    assert "go" in find_skills_in_text("written in Go.")
    names = [s.name for s in _extract_skills("c++, c# and node.js plus .net")]
    assert "c++" in names and "c#" in names and "node.js" in names or "node" in names


def test_education_no_substring():
    from backend.core.schemas import Education
    prof = ResumeProfile(education=[Education(institution="X", degree="Diploma in Management", field="Business")])
    assert _education_score(prof) == 40.0


def test_semantic_differs_from_keyword():
    rep = calculate_ats_score(RESUME, JD, ResumeProfile(skills=[Skill(name="python", category="technical")]))
    assert rep.semantic_score != rep.keyword_score
    assert 0 <= rep.overall_score <= 100
    assert _semantic_score("python docker", "gardening roses") == 0.0


def test_skill_score_positive_and_missing_real_skills():
    rep = calculate_ats_score(RESUME, JD, ResumeProfile(skills=[Skill(name="python", category="technical")]))
    assert rep.skill_score > 0
    assert "kubernetes" in rep.missing_skills
    assert "experience" not in rep.missing_skills


def test_embeddings_batch_refits():
    svc = EmbeddingService()
    svc.generate_embedding("alpha beta")
    a, b = svc.batch_embed(["gamma delta", "gamma epsilon"])
    assert len(a) == len(b) and any(a)


def test_load_profile_ignores_extra_keys():
    p = _load_profile({"skills": [{"name": "python", "category": "technical"}], "_embedding": [0.1], "bogus": 1})
    assert p.skills[0].name == "python"


@pytest.mark.asyncio
async def test_pipeline_uses_profile_and_flags_llm(monkeypatch):
    import backend.graphs.ats_graph as g

    async def boom(*a, **k):
        raise RuntimeError("All LLM models failed")

    monkeypatch.setattr(g._router, "complete", boom)
    import uuid
    res = await ats_pipeline.ainvoke({
        "user_id": uuid.uuid4(), "resume_id": uuid.uuid4(), "job_id": uuid.uuid4(),
        "resume_text": RESUME, "job_description": JD,
        "resume_profile": {"skills": [{"name": "python", "category": "technical"}], "years_experience": 5, "_embedding": [1]},
    })
    r = res["report"]
    assert r["llm_explanation_available"] is False
    assert r["experience_score"] == 100.0
    assert r["recommendations"] and r["recommendations"][0]


def test_extract_bad_pdf_raises():
    with pytest.raises(ValueError):
        extract_text_from_bytes(b"%PDF-garbage", "x.pdf")


def test_extract_pdf_and_docx():
    import io
    import fitz
    from docx import Document
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), "Python developer resume")
    pdf = doc.tobytes()
    assert "Python" in extract_text_from_bytes(pdf, "r.pdf")
    d = Document()
    d.add_paragraph("Docker engineer resume")
    buf = io.BytesIO()
    d.save(buf)
    assert "Docker" in extract_text_from_bytes(buf.getvalue(), "r.docx")


@pytest.mark.asyncio
async def test_bad_pipeline_id_422():
    from backend.main import app
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/api/jobs/status/not-a-uuid")
    assert r.status_code == 422
