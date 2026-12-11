"""History endpoint — combined recent activity for the signed-in user."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from backend.core.schemas import UserProfile
from backend.core.store import (
    _career_plans,
    _cover_letters,
    _interviews,
    _job_matches,
    _optimized_resumes,
)
from backend.security.auth import get_current_user

router = APIRouter(prefix="/history")

# Entries stored without a created_at get the time they were first seen here.
_first_seen: dict[tuple[str, str], str] = {}


def _join(*parts) -> str:
    return " — ".join(str(p) for p in parts if p)


def _summary_interview(d: dict) -> str:
    scores = [s for s in d.get("scores", []) if s is not None]
    return f"{len(scores)}/{d.get('total_questions', 0)} questions answered"


def _summary_plan(d: dict) -> str:
    return f"Career plan for {d.get('target_role') or 'target role'}"


def _summary_jobs(d: dict) -> str:
    n = len(d.get("jobs") or [])
    return f"{n} job match{'' if n == 1 else 'es'}"


# type -> (store, title fn, summary fn)
_SOURCES = (
    ("interview", _interviews,
     lambda d: d.get("job_role") or "Interview session", _summary_interview),
    ("cover_letter", _cover_letters,
     lambda d: _join(d.get("company_name"), d.get("job_title")) or "Cover letter",
     lambda d: (d.get("content") or "")[:140]),
    ("career_plan", _career_plans,
     lambda d: d.get("target_role") or "Career plan", _summary_plan),
    ("optimized_resume", _optimized_resumes,
     lambda d: _join(d.get("company_name"), d.get("job_title")) or "Tailored resume",
     lambda d: "Tailored resume ready to download"),
    ("job_search", _job_matches,
     lambda d: d.get("target_role") or "Job search", _summary_jobs),
)


@router.get("")
async def get_history(user: UserProfile = Depends(get_current_user)):
    items = []
    for kind, store, title_fn, summary_fn in _SOURCES:
        for key, data in list(store.items()):
            if str(data.get("user_id")) != str(user.id):
                continue
            created = data.get("created_at") or _first_seen.setdefault(
                (kind, str(key)), datetime.now(timezone.utc).isoformat()
            )
            items.append(
                {
                    "id": str(key),
                    "type": kind,
                    "title": str(title_fn(data)),
                    "summary": str(summary_fn(data)),
                    "created_at": str(created),
                }
            )
    items = list(reversed(items))  # later inserts first, so ties stay newest-first
    items.sort(key=lambda item: item["created_at"], reverse=True)
    return {"items": items[:100]}
