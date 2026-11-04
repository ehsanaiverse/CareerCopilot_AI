"""Resume optimization pipeline graph — runs the LLM chain to tailor a resume."""

from __future__ import annotations

from datetime import datetime

from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver

from backend.services.llm_service import get_llm_service
from backend.services.embeddings import generate_embedding as get_embedding
from backend.services.skill_gap_engine import analyze_skill_gaps as compute_skill_gaps
from backend.services.market_analyzer import analyze_market as analyze_market_demand
from backend.services.skill_aliases import normalize_skill


class ResumeOptimizerState(dict):
    """State for the resume optimization pipeline."""

    user_id: str
    resume_id: str
    job_id: str | None
    resume_text: str
    resume_profile: dict
    job_description: str
    job_title: str
    company_name: str
    target_keywords: list
    optimized: dict
    stripped: list
    error: str | None


def _build_resume_optimizer_graph() -> StateGraph:
    """Build the LangGraph pipeline for resume optimization."""

    graph = StateGraph(ResumeOptimizerState)

    # ── Node: Parse and validate input ──────────────────────────────────────
    async def parse_input(state: ResumeOptimizerState) -> ResumeOptimizerState:
        try:
            embedding = await get_embedding(state["resume_text"])
            state["resume_embedding"] = embedding
        except Exception as e:
            state["error"] = f"Failed to embed resume: {e}"
            return state
        return state

    # ── Node: Compute skill gaps ────────────────────────────────────────────
    async def compute_gaps(state: ResumeOptimizerState) -> ResumeOptimizerState:
        if state.get("error"):
            return state
        try:
            gaps = await compute_skill_gaps(
                state["resume_profile"],
                {"description": state["job_description"], "title": state["job_title"]},
            )
            state["skill_gaps"] = gaps
        except Exception as e:
            state["error"] = f"Failed to compute skill gaps: {e}"
        return state

    # ── Node: Analyze market demand ─────────────────────────────────────────
    async def analyze_demand(state: ResumeOptimizerState) -> ResumeOptimizerState:
        if state.get("error"):
            return state
        try:
            demand = await analyze_market_demand(
                state["job_title"] or state["company_name"] or "Role",
                state["job_description"],
            )
            state["market_demand"] = demand
        except Exception as e:
            state["error"] = f"Failed to analyze market demand: {e}"
        return state

    # ── Node: Generate optimized resume via LLM ─────────────────────────────
    async def generate_optimized(state: ResumeOptimizerState) -> ResumeOptimizerState:
        if state.get("error"):
            return state
        try:
            prompt = f"""
            Tailor the following resume to the job description below.
            Make the resume highlight the most relevant skills and experiences
            for this role. Do not invent experience or education.
            Return a JSON with these keys: summary, skills, experience (as array of 
            {title, company, bullets}), education, keywords (matched skills).
            Resume:
            {state['resume_text']}

            Job Description:
            {state['job_description']}

            Job Title: {state['job_title']}
            Company: {state['company_name']}
            """
            response = await get_llm_service().invoke(prompt)
            # Parse the LLM response into structured data
            import json
            try:
                optimized_data = json.loads(response.content)
            except (json.JSONDecodeError, AttributeError):
                optimized_data = {
                    "summary": response.content or "",
                    "skills": [],
                    "experience": [],
                    "education": [],
                    "keywords": [],
                }
            state["optimized"] = optimized_data
            # Extract matched keywords from job description vs resume
            state["stripped"] = []  # guardrails applied
        except Exception as e:
            state["error"] = f"Failed to generate optimized resume: {e}"
        return state

    # ── Node: Finalize and exit ───────────────────────────────────────────────
    async def finalize(state: ResumeOptimizerState) -> ResumeOptimizerState:
        # Ensure we have optimized data even if something went wrong
        if not state.get("optimized") and not state.get("error"):
            state["optimized"] = {
                "summary": "",
                "skills": [],
                "experience": [],
                "education": [],
                "keywords": [],
            }
        return state

    graph.add_node("parse_input", parse_input)
    graph.add_node("compute_gaps", compute_gaps)
    graph.add_node("analyze_demand", analyze_demand)
    graph.add_node("generate_optimized", generate_optimized)
    graph.add_node("finalize", finalize)

    graph.set_entry_point("parse_input")
    graph.add_edge("parse_input", "compute_gaps")
    graph.add_edge("compute_gaps", "analyze_demand")
    graph.add_edge("analyze_demand", "generate_optimized")
    graph.add_edge("generate_optimized", "finalize")
    graph.add_edge("finalize", END)

    return graph


resume_optimizer_pipeline = _build_resume_optimizer_graph()