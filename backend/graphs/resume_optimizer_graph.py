"""Resume optimization pipeline graph — runs the LLM chain to tailor a resume."""

from __future__ import annotations

import json
import logging
from typing import Any, TypedDict

from langgraph.graph import StateGraph, END

from backend.services.llm_service import ModelRouter, TaskCategory

logger = logging.getLogger(__name__)


class ResumeOptimizerState(TypedDict, total=False):
    """State for the resume optimization pipeline."""

    user_id: Any
    resume_id: Any
    job_id: Any
    resume_text: str
    resume_profile: dict
    job_description: str
    job_title: str
    company_name: str
    target_keywords: list
    optimized: dict
    stripped: list
    error: str | None
    error_kind: str | None  # "llm" when the model was unavailable


_PROMPT = """You tailor resumes to job descriptions.

Rewrite the candidate's resume so it highlights the experience and skills most
relevant to the target role. STRICT RULES:
- Do NOT invent experience, employers, dates, degrees, skills or achievements.
  Use only facts present in the resume below.
- You may reorder, rephrase and emphasise existing content and mirror the job's wording
  where the candidate genuinely has that skill.
- Return ONLY a JSON object, no prose, with these keys:
  "contact": {{"name","email","phone","linkedin","github","website"}} (empty string if unknown),
  "headline": string,
  "summary": string,
  "skills": [string],
  "experience": [{{"title","company","location","start_date","end_date","is_current","bullets":[string]}}],
  "projects": [{{"name","description","bullets":[string],"technologies":[string]}}] (only if in the resume),
  "education": [{{"degree","field","institution","gpa","start_date","end_date"}}],
  "certifications": [{{"name","issuer","date_obtained"}}],
  "target_role": string,
  "target_company": string,
  "keywords": [string] (job keywords that the candidate genuinely matches)

RESUME:
{resume}

JOB TITLE: {title}
COMPANY: {company}
JOB DESCRIPTION:
{jd}
"""

_LIST_KEYS = ("skills", "experience", "projects", "education", "certifications", "keywords")


def _normalise(data: dict, title: str, company: str) -> dict:
    out = dict(data)
    for key in _LIST_KEYS:
        if not isinstance(out.get(key), list):
            out[key] = []
    if not isinstance(out.get("contact"), dict):
        out["contact"] = {}
    for key in ("headline", "summary"):
        if not isinstance(out.get(key), str):
            out[key] = ""
    out["target_role"] = str(out.get("target_role") or title or "")
    out["target_company"] = str(out.get("target_company") or company or "")
    return out


def _build_resume_optimizer_graph():
    """Build and compile the LangGraph pipeline for resume optimization."""

    graph = StateGraph(ResumeOptimizerState)

    async def generate_optimized(state: ResumeOptimizerState) -> dict:
        prompt = _PROMPT.format(
            resume=(state.get("resume_text") or "")[:12000],
            title=state.get("job_title") or "N/A",
            company=state.get("company_name") or "N/A",
            jd=(state.get("job_description") or "N/A")[:6000],
        )
        try:
            result = await ModelRouter().complete(
                messages=[{"role": "user", "content": prompt}],
                category=TaskCategory.RESUME_REWRITE,
            )
        except Exception as exc:
            logger.error("Resume optimisation LLM call failed: %s", type(exc).__name__)
            from backend.core.errors import llm_error_detail

            return {"error": llm_error_detail(exc), "error_kind": "llm"}

        text = result if isinstance(result, str) else str(result)
        try:
            data = json.loads(ModelRouter._extract_json(text))
        except (json.JSONDecodeError, TypeError):
            return {"error": "The model returned an unreadable response", "error_kind": "llm"}
        if not isinstance(data, dict):
            return {"error": "The model returned an unreadable response", "error_kind": "llm"}

        return {
            "optimized": _normalise(data, state.get("job_title", ""), state.get("company_name", "")),
            "stripped": [],
        }

    graph.add_node("generate_optimized", generate_optimized)
    graph.set_entry_point("generate_optimized")
    graph.add_edge("generate_optimized", END)

    return graph.compile()


resume_optimizer_pipeline = _build_resume_optimizer_graph()
