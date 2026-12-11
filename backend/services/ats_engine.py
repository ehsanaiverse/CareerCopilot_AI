"""Deterministic ATS scoring: keyword coverage, skill coverage, experience, education, format."""

from __future__ import annotations

import math
import re
from collections import Counter

import numpy as np

from backend.core.schemas import ATSReport, ResumeProfile
from backend.services.embeddings import TFIDFVectorizer
from backend.services.resume_parser import find_skills_in_text
from backend.services.skill_aliases import normalize_skill

# ── Stopwords ─────────────────────────────────────────────────────────────────

_STOPWORDS: set[str] = {
    "a", "an", "the", "and", "or", "but", "is", "are", "was", "were", "be",
    "been", "being", "have", "has", "had", "do", "does", "did", "will", "would",
    "could", "should", "may", "might", "shall", "can", "need", "dare", "ought",
    "used", "to", "of", "in", "for", "on", "with", "at", "by", "from", "as",
    "into", "through", "during", "before", "after", "above", "below", "between",
    "out", "off", "over", "under", "again", "further", "then", "once", "here",
    "there", "when", "where", "why", "how", "all", "both", "each", "few",
    "more", "most", "other", "some", "such", "no", "nor", "not", "only", "own",
    "same", "so", "than", "too", "very", "just", "because", "if", "that",
    "this", "these", "those", "it", "its", "they", "them", "their", "what",
    "which", "who", "whom", "while", "we", "you", "your", "our", "my", "me",
    "he", "she", "him", "her", "about", "up", "also", "well", "back", "even",
    "still", "new", "like", "good", "make", "know", "take", "come", "see",
    "think", "want", "give", "use", "find", "tell", "ask", "work", "seem",
    "feel", "try", "leave", "call", "set", "move", "show", "help", "turn",
    "start", "run", "hold", "keep", "let", "begin", "get", "put", "end",
    "add", "go", "say", "said", "way", "many", "much", "any", "us",
}

_WORD_RE = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", re.IGNORECASE)


def _tokenize(text: str) -> list[str]:
    return [w.lower() for w in _WORD_RE.findall(text) if w.lower() not in _STOPWORDS and len(w) > 1]


def _extract_keywords(text: str, top_n: int = 40) -> list[str]:
    """TF-based keyword extraction (deterministic, no sklearn needed)."""
    tokens = _tokenize(text)
    counts = Counter(tokens)
    bigrams = [f"{tokens[i]} {tokens[i+1]}" for i in range(len(tokens) - 1)]
    bg_counts = Counter(bigrams)

    for bg, cnt in bg_counts.items():
        counts[bg] = cnt * 2

    return [word for word, _ in counts.most_common(top_n)]


# ── Score Components ──────────────────────────────────────────────────────────


def _contains_term(text_lower: str, term: str) -> bool:
    """Whole-word / whole-phrase containment (no substring hits inside other words)."""
    return re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text_lower) is not None


def _keyword_score(resume_text: str, job_keywords: list[str]) -> tuple[float, list[str]]:
    if not job_keywords:
        return 100.0, []

    resume_lower = resume_text.lower()
    present = [kw for kw in job_keywords if _contains_term(resume_lower, kw)]
    missing = [kw for kw in job_keywords if kw not in present]

    score = (len(present) / len(job_keywords)) * 100
    return round(score, 1), missing


def _skill_score(resume_skills: list[str], job_skills: list[str]) -> tuple[float, list[str]]:
    """Compare resume skills against the skills actually named in the job description."""
    resume_set = {normalize_skill(s) for s in resume_skills if s}
    job_list = list(dict.fromkeys(normalize_skill(s) for s in job_skills if s))

    if not job_list:
        return 100.0, []

    matched = [s for s in job_list if s in resume_set]
    missing = [s for s in job_list if s not in resume_set]
    return round(len(matched) / len(job_list) * 100, 1), missing


def _semantic_score(resume_text: str, job_text: str) -> float:
    """Cosine similarity (0-100) of resume and job text using a fresh TF-IDF fit on just those two."""
    if not resume_text.strip() or not job_text.strip():
        return 0.0
    vec = TFIDFVectorizer(max_features=5000).fit_transform([resume_text, job_text])
    a, b = vec[0], vec[1]
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    if na == 0 or nb == 0:
        return 0.0
    return round(max(0.0, min(100.0, float(np.dot(a, b) / (na * nb)) * 100)), 1)


def _experience_score(resume_profile: ResumeProfile, required_years: float = 3.0) -> float:
    years = resume_profile.years_experience
    if years >= required_years:
        return 100.0
    ratio = years / required_years if required_years > 0 else 1.0
    return round(min(ratio * 100, 95.0), 1)


_BACHELOR_RE = re.compile(
    r"(?<![a-z0-9])(?:bachelors?|b\.?\s?s\.?|b\.?\s?a\.?|b\.?\s?tech|b\.?\s?e\.?|b\.?\s?sc\.?)(?![a-z0-9])",
    re.IGNORECASE,
)
_MASTER_RE = re.compile(
    r"(?<![a-z0-9])(?:masters?|m\.?\s?s\.?|m\.?\s?a\.?|m\.?\s?tech|mba|m\.?\s?sc\.?)(?![a-z0-9])",
    re.IGNORECASE,
)
_PHD_RE = re.compile(r"(?<![a-z0-9])(?:ph\.?\s?d\.?|doctorate|doctoral)(?![a-z0-9])", re.IGNORECASE)


def _education_score(resume_profile: ResumeProfile, required_keywords: list[str] | None = None) -> float:
    if not resume_profile.education:
        return 30.0

    has_bachelor = any(_BACHELOR_RE.search(edu.degree or "") for edu in resume_profile.education)
    has_master = any(_MASTER_RE.search(edu.degree or "") for edu in resume_profile.education)
    has_phd = any(_PHD_RE.search(edu.degree or "") for edu in resume_profile.education)

    if has_phd:
        return 100.0
    if has_master:
        return 85.0
    if has_bachelor:
        return 70.0
    return 40.0


def _format_score(resume_profile: ResumeProfile, resume_text: str) -> float:
    score = 0.0
    max_score = 7.0

    if resume_profile.contact_info.email:
        score += 1
    if resume_profile.contact_info.phone or resume_profile.contact_info.linkedin:
        score += 1
    if resume_profile.summary:
        score += 1
    if resume_profile.skills:
        score += 1
    if resume_profile.experience:
        score += 1
    if resume_profile.education:
        score += 1
    text_len = len(resume_text)
    if 200 <= text_len <= 5000:
        score += 1

    return round((score / max_score) * 100, 1)


def _extract_required_years(job_description: str) -> float:
    patterns = [
        # Range first ("3 to 7", "3-7", "3\u20137"), otherwise the single-year pattern
        # would match only the trailing "7 years".
        re.compile(r"(\d+)\s*(?:to|-|\u2013|\u2014)\s*(\d+)\s*\+?\s*years?\s*(?:of\s+)?(?:experience|exp)", re.I),
        re.compile(r"(\d+)\+?\s*years?\s*(?:of\s+)?(?:experience|exp)", re.I),
    ]
    for pat in patterns:
        m = pat.search(job_description)
        if m:
            if m.lastindex and m.lastindex >= 2:
                return (float(m.group(1)) + float(m.group(2))) / 2
            return float(m.group(1))
    return 3.0


# ── Recommendations ───────────────────────────────────────────────────────────


def _generate_recommendations(
    kw_missing: list[str],
    skill_missing: list[str],
    scores: dict[str, float],
) -> list[str]:
    recs: list[str] = []

    if kw_missing:
        recs.append(
            f"Add these keywords to your resume: {', '.join(kw_missing[:8])}"
        )

    if skill_missing:
        recs.append(
            f"Highlight these skills if you have them: {', '.join(skill_missing[:6])}"
        )

    if scores.get("keyword", 100) < 50:
        recs.append("Rewrite your summary to mirror language from the job description.")

    if scores.get("format", 100) < 60:
        recs.append("Ensure your resume has: contact info, summary, skills, experience, and education sections.")

    if scores.get("experience", 100) < 50:
        recs.append("Quantify your experience with metrics (e.g., 'Led team of 5', 'Reduced latency by 40%').")

    if not recs:
        recs.append("Your resume is well-optimized for this job.")

    return recs


# ── Main API ──────────────────────────────────────────────────────────────────


def calculate_ats_score(
    resume_text: str,
    job_description: str,
    resume_profile: ResumeProfile,
) -> ATSReport:
    """
    Calculate a deterministic ATS score for a resume against a job description.
    No LLM involved — pure regex + TF keyword extraction + schema scoring.
    """
    job_keywords = _extract_keywords(job_description, top_n=40)
    # Resume skills: parsed profile plus any known skill named in the raw text
    skill_names = [s.name for s in resume_profile.skills] + find_skills_in_text(resume_text)
    job_skills = find_skills_in_text(job_description)

    kw_score, kw_missing = _keyword_score(resume_text, job_keywords)
    sk_score, sk_missing = _skill_score(skill_names, job_skills)
    sem_score = _semantic_score(resume_text, job_description)

    required_years = _extract_required_years(job_description)
    exp_score = _experience_score(resume_profile, required_years)
    edu_score = _education_score(resume_profile)
    fmt_score = _format_score(resume_profile, resume_text)

    scores = {
        "keyword": kw_score,
        "skill": sk_score,
        "experience": exp_score,
        "education": edu_score,
        "format": fmt_score,
        "semantic": sem_score,
    }

    # Weights sum to 1.0
    overall = (
        kw_score * 0.20
        + sk_score * 0.25
        + sem_score * 0.10
        + exp_score * 0.20
        + edu_score * 0.10
        + fmt_score * 0.15
    )
    overall = max(0.0, min(100.0, overall))

    recommendations = _generate_recommendations(kw_missing, sk_missing, scores)

    return ATSReport(
        overall_score=round(overall, 1),
        keyword_score=kw_score,
        skill_score=sk_score,
        experience_score=exp_score,
        semantic_score=sem_score,
        education_score=edu_score,
        missing_keywords=kw_missing,
        missing_skills=sk_missing,
        recommendations=recommendations,
        improved_sections={},
    )
