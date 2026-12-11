"""Tests for job data cleaning, skill extraction, scoring and generic-word handling."""

import asyncio
import uuid

from backend.graphs.job_graph import (
    extract_keywords_node,
    filter_candidates_node,
    score_matches_node,
)
from backend.services.job_normalizer import (
    _extract_skills_from_text,
    clean_description,
    normalize_generic_job,
)
from backend.services.job_sources.remoteok import RemoteOKSource


def run(coro):
    return asyncio.run(coro)


def test_clean_description_strips_html_and_mojibake():
    out = clean_description("<h3>Company</h3><p>willÂ\xa0you.Â\xa0</p>")
    assert "<" not in out and "Â" not in out and "\xa0" not in out
    assert "  " not in out
    assert out.startswith("Company ")


def test_clean_description_none_and_entities():
    assert clean_description(None) == ""
    assert clean_description("a &amp; b<script>x()</script>") == "a & b"


def test_normalizer_applies_clean():
    job = normalize_generic_job({"title": "Dev", "description": "<p>PythonÂ\xa0rocks</p>"})
    assert "<" not in job.description and "Â" not in job.description


def test_skill_word_boundaries():
    skills = _extract_skills_from_text("I like javascript and mongodb")
    assert "javascript" in skills
    for bad in ("java", "go", "r"):
        assert bad not in skills


def _profile():
    return {"skills": [{"name": n} for n in ("python", "pytorch", "machine learning", "sql")]}


def _job(title, desc="", skills=None, remote=True):
    return {"id": str(uuid.uuid4()), "title": title, "description": desc, "skills": skills or [],
            "location": "Remote", "remote": remote}


def test_scoring_differs_relevant_vs_irrelevant():
    state = {
        "target_role": "machine learning engineer", "resume_profile": _profile(),
        "user_location": "All Countries", "query_keywords": ["machine learning engineer"],
        "candidate_jobs": [
            _job("Machine Learning Engineer", "Build pytorch models in python", ["python", "pytorch"]),
            _job("Business Development Manager", "Grow sales accounts and partnerships", []),
        ],
    }
    out = run(score_matches_node(state))["matched_jobs"]
    by = {j["title"]: j["match"]["overall_score"] for j in out}
    assert by["Machine Learning Engineer"] > by["Business Development Manager"]
    for j in out:
        assert 0 <= j["match"]["overall_score"] <= 1


def test_no_skills_job_not_default_half():
    state = {
        "target_role": "data analyst", "resume_profile": _profile(),
        "user_location": "All Countries", "query_keywords": ["data analyst"],
        "candidate_jobs": [
            _job("Data Analyst", "SQL and python reporting", ["sql", "python"]),
            _job("Data Analyst II", "", []),
            _job("Office Manager", "", []),
        ],
    }
    out = {j["title"]: j["match"] for j in run(score_matches_node(state))["matched_jobs"]}
    assert out["Data Analyst"]["overall_score"] != out["Data Analyst II"]["overall_score"]
    assert out["Data Analyst II"]["overall_score"] > out["Office Manager"]["overall_score"]
    assert out["Data Analyst II"]["skill_score"] != 0.5


def test_generic_target_not_kept_as_keyword():
    kw = run(extract_keywords_node({"target_role": "Remote", "resume_profile": _profile()}))["query_keywords"]
    assert "remote" not in [k.lower() for k in kw]
    assert kw  # resume-derived fallback
    kw2 = run(extract_keywords_node({"target_role": "Remote jobs", "resume_profile": {}}))["query_keywords"]
    assert kw2 == ["software engineer"]


def test_filter_prefers_title_over_description():
    cands = [_job(f"Python Developer {i}") for i in range(3)] + [
        _job("Business Development Manager", "we use python sometimes")
    ]
    out = run(filter_candidates_node({
        "target_role": "python developer", "query_keywords": ["python developer"],
        "user_location": "All Countries", "candidate_jobs": cands,
    }))["candidate_jobs"]
    assert all("Business" not in j["title"] for j in out)


def test_remoteok_filter_ignores_description(monkeypatch):
    import httpx
    data = [
        {"legal": "x"},
        {"position": "Business Development Manager", "description": "python python", "tags": ["sales"], "id": 1},
        {"position": "Python Developer", "description": "x", "tags": ["python"], "id": 2},
    ]

    class Resp:
        def raise_for_status(self): pass
        def json(self): return data

    class Client:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass
        async def get(self, url): return Resp()

    monkeypatch.setattr(httpx, "AsyncClient", Client)
    jobs = run(RemoteOKSource()._fetch_raw("python developer", 10))
    assert [j.title for j in jobs] == ["Python Developer"]
    generic = run(RemoteOKSource()._fetch_raw("remote jobs", 1))
    assert len(generic) == 1
