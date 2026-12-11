"""LangGraph StateGraph for job discovery, normalization, and matching.

Workflow:
    extract_keywords -> collect_from_sources -> normalize_jobs -> deduplicate ->
    embed_jobs -> filter_candidates -> score_matches -> generate_recommendations

Parallel source collection via JobSourceManager. Deterministic scoring; LLM only for final explanation.
"""

from __future__ import annotations

import logging
import uuid
from typing import Literal

from langgraph.graph import END, START, StateGraph

from backend.core.schemas import Job, JobMatch, ResumeProfile
from backend.core.state import JobState
import re

from backend.services.embeddings import (
    batch_embed,
    minmax_scale,
    tfidf_similarities,
)
from backend.services.job_deduplicator import deduplicate
from backend.services.resume_parser import find_skills_in_text
from backend.services.job_normalizer import (
    GENERIC_QUERY_WORDS,
    REMOTE_HINT_WORDS,
    role_tokens,
    extract_skills_from_description,
    normalize_generic_job,
    normalize_linkedin_job,
)
from backend.services.job_sources.manager import JobSourceManager
from backend.services.llm_service import ModelRouter, TaskCategory

logger = logging.getLogger(__name__)

_router = ModelRouter()
_source_manager = JobSourceManager()
_source_manager.register_default_sources()


# ── Nodes ──────────────────────────────────────────────────────────────────────


async def extract_keywords_node(state: JobState) -> dict:
    """Extract search keywords from the target role description and/or resume profile."""
    target = state.get("target_role", "")
    profile = state.get("resume_profile", {}) or {}

    # Pull skills directly from the resume profile when available
    resume_skills = [
        s.get("name", "")
        for s in profile.get("skills", [])
        if isinstance(s, dict) and s.get("name")
    ]

    raw_words = re.findall(r"[a-z0-9][a-z0-9+#.\-]*", (target or "").lower())
    # Generic words describe work mode, not the role: strip them from the role text
    clean_target = " ".join(w for w in (target or "").split() if w.lower() not in GENERIC_QUERY_WORDS).strip()

    keywords = extract_skills_from_description(clean_target)
    keywords = list(dict.fromkeys(keywords))

    if clean_target and clean_target.lower() not in [k.lower() for k in keywords]:
        keywords.insert(0, clean_target)

    if not keywords:
        # Only generic words (e.g. "Remote"): fall back to resume-derived keywords
        keywords = list(dict.fromkeys(resume_skills[:8]))
        if not keywords:
            keywords = ["software engineer"]
    else:
        for skill in resume_skills:
            if skill.lower() not in [k.lower() for k in keywords]:
                keywords.append(skill)

    # Cap keyword count to keep queries focused
    keywords = keywords[:20]

    return {"query_keywords": keywords}


async def collect_from_sources_node(state: JobState) -> dict:
    """Query all registered job sources in parallel with failure isolation."""
    keywords = state.get("query_keywords", [])
    location = state.get("user_location", "")
    parts = list(keywords)
    if location and not _is_all_locations(location):
        parts.append(location)
    query = " ".join(parts)
    if not query:
        return {"source_results": {}}

    try:
        jobs = await _source_manager.collect_jobs(query=query, limit=50)
    except Exception as exc:
        logger.error("Job collection failed: %s", exc)
        raise RuntimeError(f"Failed to collect jobs from sources: {exc}") from exc

    # Group jobs by source
    source_map: dict[str, list[dict]] = {}
    for job in jobs:
        source_map.setdefault(job.source, []).append(job.model_dump())

    return {"source_results": source_map}


async def normalize_jobs_node(state: JobState) -> dict:
    """Normalize raw job listings from each source into Job schema.

    Sources already return normalized ``Job`` objects — those are passed
    through unchanged so fields like ``source_url`` are preserved. Only truly
    raw listings get run through the source normalizer.
    """
    raw_results = state.get("source_results", {})
    normalized: list[dict] = []

    normalizers = {
        "linkedin": normalize_linkedin_job,
    }

    for source_name, raw_jobs in raw_results.items():
        normalizer = normalizers.get(source_name, normalize_generic_job)
        for raw in raw_jobs:
            try:
                if isinstance(raw, dict) and raw.get("created_at") is not None:
                    normalized.append(raw)
                    continue
                job = normalizer(raw)
                normalized.append(job.model_dump())
            except Exception as exc:
                logger.warning("Failed to normalize job from %s: %s", source_name, exc)

    return {"normalized_jobs": normalized}


async def deduplicate_node(state: JobState) -> dict:
    """Remove duplicate job listings across sources."""
    normalized = state.get("normalized_jobs", [])
    if not normalized:
        return {"deduplicated_jobs": []}

    jobs = [Job(**d) for d in normalized]
    unique = deduplicate(jobs)
    return {"deduplicated_jobs": [j.model_dump() for j in unique]}


async def embed_jobs_node(state: JobState) -> dict:
    """Generate embeddings for deduplicated jobs for semantic matching."""
    deduped = state.get("deduplicated_jobs", [])
    if not deduped:
        return {"candidate_jobs": []}

    # Build text representations for embedding
    texts = []
    for job_data in deduped:
        parts = [job_data.get("title", ""), job_data.get("company", "")]
        parts.extend(job_data.get("skills", []))
        desc = job_data.get("description", "")[:300]
        parts.append(desc)
        texts.append(" ".join(parts))

    try:
        embeddings = batch_embed(texts)
        for job_data, emb in zip(deduped, embeddings):
            job_data["_embedding"] = emb
    except Exception as exc:
        logger.warning("Job embedding failed: %s", exc)

    return {"candidate_jobs": deduped}


_ALL_LOCATIONS = {"all countries", "all", "worldwide", "global", "everywhere"}


def _is_all_locations(loc: str) -> bool:
    """Check if the location means 'show all' (no filtering)."""
    return loc.lower().strip() in _ALL_LOCATIONS


async def filter_candidates_node(state: JobState) -> dict:
    """Pre-filter candidates based on basic criteria (remove obviously irrelevant).

    Location filtering:
    - 'All Countries' / 'All' / 'Worldwide' → no location filtering (show everything)
    - Specific location → strict match (remote jobs always pass)
    - Empty location → treat as 'All Countries'
    """
    candidates = state.get("candidate_jobs", [])
    keywords = [k.lower() for k in state.get("query_keywords", [])]
    user_location = state.get("user_location", "").lower().strip()
    show_all_locations = _is_all_locations(user_location) or not user_location

    # Relevance terms come from the searched role (not the resume skills);
    # fall back to all keywords when the role is only generic words.
    target = state.get("target_role", "") or ""
    role_terms = list(dict.fromkeys(role_tokens(target) + [k.lower() for k in extract_skills_from_description(target)]))
    terms = role_terms or keywords
    wants_remote = any(w in REMOTE_HINT_WORDS for w in re.findall(r"[a-z0-9\-]+", target.lower()))

    def _words(text: str) -> set[str]:
        return set(re.findall(r"[a-z0-9+#.\-]+", text))

    def _matches(text_words: set[str], text_raw: str, term: str) -> bool:
        if " " in term:
            return term in text_raw
        return term in text_words or term.rstrip("s") in text_words or term + "s" in text_words

    strict: list[dict] = []
    loose: list[dict] = []
    for job_data in candidates:
        title = (job_data.get("title", "") or "").lower()
        skills = [s.lower() for s in job_data.get("skills", [])]
        desc = (job_data.get("description", "") or "").lower()[:500]

        ts_raw = f"{title} {' '.join(skills)}"
        ts_words = _words(ts_raw)
        if any(_matches(ts_words, ts_raw, t) for t in terms):
            strict.append(job_data)
            loose.append(job_data)
            continue
        full_raw = f"{ts_raw} {desc}"
        if any(t in full_raw for t in terms):
            loose.append(job_data)

    # Prefer title/skills matches when there are enough; else allow description matches
    pool = strict if len(strict) >= 3 else loose
    if wants_remote:
        remote_pool = [j for j in pool if j.get("remote")]
        if remote_pool:
            pool = remote_pool

    filtered = []
    for job_data in pool:
        # Location filter
        if not show_all_locations:
            job_location = (job_data.get("location", "") or "").lower()
            is_remote = job_data.get("remote", False)
            if not is_remote:
                if not job_location:
                    # No location listed — skip (user asked for a specific place)
                    continue
                # Normalize for comparison: strip common suffixes
                def _loc_key(loc: str) -> str:
                    return loc.replace(", ", ",").replace(" metro area", "").replace(" area", "").strip()
                ul = _loc_key(user_location)
                jl = _loc_key(job_location)
                # Require at least one to contain the other, or share a city token
                if not (ul in jl or jl in ul):
                    ul_tokens = set(t.strip() for t in ul.split(",") if len(t.strip()) > 2)
                    jl_tokens = set(t.strip() for t in jl.split(",") if len(t.strip()) > 2)
                    if not (ul_tokens & jl_tokens):
                        continue

        filtered.append(job_data)

    return {"candidate_jobs": filtered}


async def score_matches_node(state: JobState) -> dict:
    """Score each candidate against the resume using deterministic metrics + semantic similarity."""
    candidates = state.get("candidate_jobs", [])
    if not candidates:
        return {"matched_jobs": []}

    # Use the resume profile skills as the baseline for matching
    profile = state.get("resume_profile", {}) or {}
    resume_skill_names = [
        s.get("name", "")
        for s in profile.get("skills", [])
        if isinstance(s, dict) and s.get("name")
    ]
    if not resume_skill_names:
        # Fall back to query keywords when no resume profile available
        resume_skill_names = state.get("query_keywords", [])

    resume_skills = set(s.lower() for s in resume_skill_names)
    user_location = state.get("user_location", "").lower().strip()
    target = state.get("target_role", "") or ""
    target_words = list(dict.fromkeys(role_tokens(target)))

    def _job_text(j: dict) -> str:
        return f"{j.get('title', '')} {' '.join(j.get('skills', []))} {(j.get('description', '') or '')[:1000]}"

    # Semantic: ONE tf-idf over query + all candidates, then min-max across candidates
    query_text = " ".join([target] + sorted(resume_skills)[:25] + [str(profile.get("summary", "") or "")[:300]]).strip()
    semantic_raw: list[float] = [0.0] * len(candidates)
    if query_text:
        try:
            semantic_raw = tfidf_similarities(query_text, [_job_text(j) for j in candidates])
        except Exception as exc:
            logger.warning("Semantic scoring failed: %s", exc)
    semantic_scaled = minmax_scale(semantic_raw)

    matched: list[dict] = []

    for idx, job_data in enumerate(candidates):
        job_skills = set(s.lower() for s in job_data.get("skills", []))
        title = (job_data.get("title", "") or "").lower()
        if not job_skills:
            job_skills = set(find_skills_in_text(job_data.get("title", "") or ""))
            job_skills = {s.lower() for s in job_skills}

        # Skill overlap score (unknown when the job has no identifiable skills)
        overlap: float | None = None
        if job_skills:
            overlap = min(len(resume_skills & job_skills) / len(job_skills), 1.0)

        # Title score: target-role words present in the job title
        title_score: float | None = None
        if target_words:
            title_words = set(re.findall(r"[a-z0-9+#.\-]+", title))
            hits = sum(
                1 for w in target_words
                if w in title_words or w.rstrip("s") in title_words or w + "s" in title_words
            )
            title_score = hits / len(target_words)

        semantic_score = semantic_scaled[idx] if idx < len(semantic_scaled) else 0.0

        # Location score: compare job location against user preference
        is_remote = job_data.get("remote", False)
        job_location = (job_data.get("location", "") or "").lower()

        if _is_all_locations(user_location):
            # User wants all locations — neutral score for everyone
            location_score = 0.8
        elif is_remote:
            location_score = 0.95
        elif user_location and job_location:
            def _loc_key(loc: str) -> str:
                return loc.replace(", ", ",").replace(" metro area", "").replace(" area", "").strip()
            ul = _loc_key(user_location)
            jl = _loc_key(job_location)
            if ul in jl or jl in ul:
                location_score = 1.0
            else:
                ul_tokens = set(t.strip() for t in ul.split(",") if len(t.strip()) > 2)
                jl_tokens = set(t.strip() for t in jl.split(",") if len(t.strip()) > 2)
                location_score = 1.0 if (ul_tokens & jl_tokens) else 0.3
        else:
            location_score = 0.7  # unknown location — neutral

        # Composite score
        terms_w = [
            (overlap, 0.35),
            (title_score, 0.25),
            (semantic_score, 0.25),
            (location_score, 0.15),
        ]
        known = [(v, w) for v, w in terms_w if v is not None]
        total_w = sum(w for _, w in known) or 1.0
        overall = sum(v * w for v, w in known) / total_w
        overall = max(0.0, min(1.0, overall))

        missing = list(job_skills - resume_skills)

        # Ensure the job dict has a stable UUID for the analyze endpoint
        if not job_data.get("id"):
            job_data["id"] = str(uuid.uuid4())

        match = JobMatch(
            job_id=job_data["id"],
            overall_score=round(overall, 3),
            skill_score=round(overlap or 0.0, 3),
            experience_score=0.8,  # default; would need DB data
            seniority_score=0.8,
            location_score=round(location_score, 3),
            salary_score=0.8,
            semantic_score=round(semantic_score, 3),
            missing_skills=missing,
        )

        job_data["match"] = match.model_dump()
        matched.append(job_data)

    # Sort by overall score descending
    matched.sort(key=lambda j: j["match"]["overall_score"], reverse=True)

    return {"matched_jobs": matched}


async def generate_recommendations_node(state: JobState) -> dict:
    """Use LLM to generate a natural-language recommendation summary."""
    matched = state.get("matched_jobs", [])
    user_location = state.get("user_location", "")

    if not matched:
        if _is_all_locations(user_location):
            return {"recommendations": ["No jobs found matching your criteria. Try broadening your search keywords."]}
        else:
            return {"recommendations": [f"No jobs available for this role in {user_location}. Try a different location, search remotely, or broaden your keywords."]}

    top_jobs = matched[:5]
    job_summaries = []
    for i, job in enumerate(top_jobs, 1):
        match = job.get("match", {})
        job_summaries.append(
            f"{i}. {job.get('title', 'N/A')} at {job.get('company', 'N/A')} "
            f"(score: {match.get('overall_score', 0):.0%}, "
            f"missing: {', '.join(match.get('missing_skills', [])[:3])})"
        )

    location_context = ""
    if user_location and not _is_all_locations(user_location):
        location_context = f"Location preference: {user_location}\n"

    prompt = (
        f"Target role: {state.get('target_role', 'software engineer')}\n"
        f"{location_context}"
        f"Top {len(top_jobs)} matched jobs:\n" + "\n".join(job_summaries)
        + "\n\nProvide 2-3 brief strategic recommendations for the user."
    )

    try:
        result = await _router.complete(
            messages=[{"role": "user", "content": prompt}],
            category=TaskCategory.CAREER_STRATEGY,
        )
        recommendations = [line.strip() for line in str(result).split("\n") if line.strip()]
        return {"recommendations": recommendations}
    except Exception as exc:
        # Recommendations are optional; never fail the whole job search over them
        logger.warning("LLM recommendation failed (non-fatal): %s", type(exc).__name__)
        return {"recommendations": []}


async def error_node(state: JobState) -> dict:
    """Handle pipeline errors."""
    logger.error("Job pipeline failed for user=%s", state.get("user_id"))
    return {"recommendations": ["Job search pipeline encountered an error. Please try again."]}


# ── Routing ────────────────────────────────────────────────────────────────────


def route_after_collect(state: JobState) -> Literal["normalize_jobs", "error_node"]:
    """Branch on whether sources returned results."""
    if not state.get("source_results"):
        return "error_node"
    return "normalize_jobs"


def route_after_filter(state: JobState) -> Literal["score_matches", "error_node"]:
    """Branch on whether filtering yielded candidates."""
    if not state.get("candidate_jobs"):
        return "error_node"
    return "score_matches"


# ── Graph ──────────────────────────────────────────────────────────────────────


def build_job_graph() -> StateGraph:
    """Construct the job discovery and matching workflow."""
    graph = StateGraph(JobState)

    # Nodes
    graph.add_node("extract_keywords", extract_keywords_node)
    graph.add_node("collect_from_sources", collect_from_sources_node)
    graph.add_node("normalize_jobs", normalize_jobs_node)
    graph.add_node("deduplicate", deduplicate_node)
    graph.add_node("embed_jobs", embed_jobs_node)
    graph.add_node("filter_candidates", filter_candidates_node)
    graph.add_node("score_matches", score_matches_node)
    graph.add_node("generate_recommendations", generate_recommendations_node)
    graph.add_node("error_node", error_node)

    # Edges
    graph.add_edge(START, "extract_keywords")
    graph.add_edge("extract_keywords", "collect_from_sources")
    graph.add_conditional_edges(
        "collect_from_sources",
        route_after_collect,
        {"normalize_jobs": "normalize_jobs", "error_node": "error_node"},
    )
    graph.add_edge("normalize_jobs", "deduplicate")
    graph.add_edge("deduplicate", "embed_jobs")
    graph.add_edge("embed_jobs", "filter_candidates")
    graph.add_conditional_edges(
        "filter_candidates",
        route_after_filter,
        {"score_matches": "score_matches", "error_node": "error_node"},
    )
    graph.add_edge("score_matches", "generate_recommendations")
    graph.add_edge("generate_recommendations", END)
    graph.add_edge("error_node", END)

    return graph


# Compiled graph instance
job_pipeline = build_job_graph().compile()
