"""LangGraph StateGraph for ATS scoring and optimization.

Workflow:
    calculate_deterministic_score -> generate_llm_explanation -> build_report
    (keyword extraction happens inside the scoring engine)

Score is fully deterministic; LLM only produces the human-readable explanation.
"""

from __future__ import annotations

import logging
from typing import Any, Literal

from langgraph.graph import END, START, StateGraph

from pydantic import ValidationError

from backend.core.schemas import ATSReport, ResumeProfile
from backend.core.state import ATSState
from backend.services.ats_engine import calculate_ats_score
from backend.services.llm_service import ModelRouter, TaskCategory

logger = logging.getLogger(__name__)

_router = ModelRouter()


class _ATSGraphState(ATSState, total=False):
    """ATSState plus the resume profile (ATSState itself is defined elsewhere)."""

    resume_profile: dict[str, Any]


def _load_profile(profile_data: dict | None) -> ResumeProfile:
    """Build a ResumeProfile from a stored dict, ignoring extra keys such as ``_embedding``."""
    if not profile_data:
        return ResumeProfile()
    known = {k: v for k, v in profile_data.items() if k in ResumeProfile.model_fields}
    try:
        return ResumeProfile(**known)
    except ValidationError as exc:
        # Drop only the offending top-level fields and keep the rest
        bad = {str(e["loc"][0]) for e in exc.errors() if e.get("loc")}
        logger.warning("Resume profile fields invalid, ignoring: %s", sorted(bad))
        try:
            return ResumeProfile(**{k: v for k, v in known.items() if k not in bad})
        except ValidationError:
            return ResumeProfile()


# ── Nodes ──────────────────────────────────────────────────────────────────────


async def calculate_deterministic_score_node(state: _ATSGraphState) -> dict:
    """Run the deterministic ATS scoring engine."""
    resume_text = state.get("resume_text", "")
    job_desc = state.get("job_description", "")
    profile_data = state.get("resume_profile") or {}

    if not resume_text or not job_desc:
        return {
            "deterministic_score": {
                "overall": 0.0,
                "error": "Missing resume text or job description",
            }
        }

    try:
        profile = _load_profile(profile_data)
        report = calculate_ats_score(resume_text, job_desc, profile)

        return {
            "deterministic_score": {
                "overall": report.overall_score,
                "keyword": report.keyword_score,
                "skill": report.skill_score,
                "experience": report.experience_score,
                "semantic": report.semantic_score,
                "education": report.education_score,
                "missing_keywords": report.missing_keywords,
                "missing_skills": report.missing_skills,
                "recommendations": report.recommendations,
            }
        }
    except Exception as exc:
        logger.error("ATS scoring failed: %s", exc)
        return {"deterministic_score": {"overall": 0.0, "error": str(exc)}}


async def generate_llm_explanation_node(state: ATSState) -> dict:
    """Use LLM to generate a human-readable explanation of the ATS scores."""
    scores = state.get("deterministic_score", {})
    missing_kw = scores.get("missing_keywords", [])
    missing_skills = scores.get("missing_skills", [])

    prompt = (
        f"ATS Score Analysis:\n"
        f"Overall: {scores.get('overall', 0):.0f}%\n"
        f"Keyword: {scores.get('keyword', 0):.0f}%\n"
        f"Skill: {scores.get('skill', 0):.0f}%\n"
        f"Experience: {scores.get('experience', 0):.0f}%\n"
        f"Education: {scores.get('education', 0):.0f}%\n"
        f"Missing keywords: {', '.join(missing_kw[:10])}\n"
        f"Missing skills: {', '.join(missing_skills[:10])}\n\n"
        "Provide a brief explanation of why this score was given and "
        "3-5 actionable recommendations to improve the resume for this role."
    )

    try:
        result = await _router.complete(
            messages=[{"role": "user", "content": prompt}],
            category=TaskCategory.ATS_EXPLANATION,
        )
        return {"llm_explanation": {"text": str(result), "scores": scores}}
    except Exception as exc:
        logger.warning("LLM explanation failed: %s", exc)
        # Do not echo the exception text: it may contain provider details
        return {"llm_explanation": {"text": "", "scores": scores, "error": "LLM unavailable"}}


async def build_report_node(state: ATSState) -> dict:
    """Assemble the final ATSReport from deterministic scores and LLM explanation."""
    scores = state.get("deterministic_score", {})
    explanation = state.get("llm_explanation", {})

    llm_text = (explanation.get("text") or "").strip()
    rule_recs = [r for r in scores.get("recommendations", []) if r]
    recommendations = ([llm_text] if llm_text else []) + rule_recs

    report = ATSReport(
        overall_score=scores.get("overall", 0.0),
        keyword_score=scores.get("keyword", 0.0),
        skill_score=scores.get("skill", 0.0),
        experience_score=scores.get("experience", 0.0),
        semantic_score=scores.get("semantic", 0.0),
        education_score=scores.get("education", 0.0),
        missing_keywords=scores.get("missing_keywords", []),
        missing_skills=scores.get("missing_skills", []),
        recommendations=recommendations,
    )

    logger.info(
        "ATS report built: overall=%.1f%% user=%s job=%s",
        report.overall_score,
        state.get("user_id"),
        state.get("job_id"),
    )

    report_dict = report.model_dump()
    report_dict["llm_explanation_available"] = bool(llm_text)
    return {"report": report_dict}


async def error_node(state: ATSState) -> dict:
    """Handle pipeline errors."""
    logger.error(
        "ATS pipeline failed for user=%s job=%s",
        state.get("user_id"),
        state.get("job_id"),
    )
    return {"report": ATSReport(overall_score=0.0).model_dump()}


# ── Routing ────────────────────────────────────────────────────────────────────


def route_after_score(state: ATSState) -> Literal["generate_llm_explanation", "build_report"]:
    """Skip LLM explanation if scoring failed entirely."""
    scores = state.get("deterministic_score", {})
    if scores.get("error"):
        return "build_report"
    return "generate_llm_explanation"


# ── Graph ──────────────────────────────────────────────────────────────────────


def build_ats_graph() -> StateGraph:
    """Construct the ATS scoring and analysis workflow."""
    graph = StateGraph(_ATSGraphState)

    # Nodes
    graph.add_node("calculate_deterministic_score", calculate_deterministic_score_node)
    graph.add_node("generate_llm_explanation", generate_llm_explanation_node)
    graph.add_node("build_report", build_report_node)
    graph.add_node("error_node", error_node)

    # Edges
    graph.add_edge(START, "calculate_deterministic_score")
    graph.add_conditional_edges(
        "calculate_deterministic_score",
        route_after_score,
        {
            "generate_llm_explanation": "generate_llm_explanation",
            "build_report": "build_report",
        },
    )
    graph.add_edge("generate_llm_explanation", "build_report")
    graph.add_edge("build_report", END)
    graph.add_edge("error_node", END)

    return graph


# Compiled graph instance
ats_pipeline = build_ats_graph().compile()
