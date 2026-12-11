"""Render a stored career plan as a PDF (PyMuPDF Story: HTML in, paginated PDF out)."""

from __future__ import annotations

import html
import io
from datetime import datetime, timezone
from typing import Any

import pymupdf

_CSS = """
body { font-family: sans-serif; font-size: 10pt; color: #1f2933; }
h1 { font-size: 20pt; color: #0b6b4f; margin-bottom: 2pt; }
h2 { font-size: 14pt; color: #0b6b4f; margin-top: 14pt; margin-bottom: 4pt; }
h3 { font-size: 11pt; margin-top: 8pt; margin-bottom: 2pt; }
p { margin-top: 2pt; margin-bottom: 4pt; }
li { margin-bottom: 2pt; }
.meta { color: #6b7280; font-size: 9pt; }
.label { font-weight: bold; }
"""

_STRATEGY_TITLES = {
    "resume_tips": "Resume Tips",
    "portfolio_tips": "Portfolio Tips",
    "networking": "Networking",
    "job_search": "Job Search",
}


def _text(value: Any) -> str:
    """Flatten any plan value (str, number, dict, list, None) into display text."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        return "; ".join(f"{k}: {_text(v)}" for k, v in value.items() if _text(v))
    if isinstance(value, (list, tuple)):
        return ", ".join(t for t in (_text(v) for v in value) if t)
    return str(value)


def _e(value: Any) -> str:
    return html.escape(_text(value), quote=False).replace("\n", "<br/>")


def _items(value: Any) -> list[Any]:
    if value is None or value == "":
        return []
    return list(value) if isinstance(value, (list, tuple)) else [value]


def _ul(values: Any) -> str:
    rows = [_e(v) for v in _items(values) if _text(v)]
    return "<ul>" + "".join(f"<li>{r}</li>" for r in rows) + "</ul>" if rows else ""


def _section(title: str, body: str) -> str:
    return f"<h2>{html.escape(title)}</h2>{body}" if body else ""


def _skill_gap_line(gap: Any) -> str:
    if isinstance(gap, dict):
        name = _text(gap.get("skill") or gap.get("name")) or "Skill"
        extra = [f"priority {_text(gap['priority'])}" if gap.get("priority") not in (None, "") else "",
                 _text(gap.get("category"))]
        extra = [x for x in extra if x]
        return name + (f" ({', '.join(extra)})" if extra else "")
    return _text(gap)


def _roadmap_html(steps: Any) -> str:
    out = []
    for i, st in enumerate(_items(steps), 1):
        if not isinstance(st, dict):
            if _text(st):
                out.append(f"<p>{i}. {_e(st)}</p>")
            continue
        title = _text(st.get("title")) or "Step"
        dur = _text(st.get("duration"))
        head = f"{_e(st.get('step') or i)}. {_e(title)}" + (f" ({_e(dur)})" if dur else "")
        block = f"<h3>{head}</h3>"
        if _items(st.get("topics")):
            block += f"<p class='label'>Topics</p>{_ul(st.get('topics'))}"
        if _items(st.get("resources")):
            block += f"<p class='label'>Resources</p>{_ul(st.get('resources'))}"
        if _text(st.get("practice")):
            block += f"<p><span class='label'>Practice:</span> {_e(st.get('practice'))}</p>"
        out.append(block)
    return "".join(out)


def _projects_html(projects: Any) -> str:
    out = []
    for p in _items(projects):
        if not isinstance(p, dict):
            if _text(p):
                out.append(f"<p>{_e(p)}</p>")
            continue
        diff = _text(p.get("difficulty"))
        block = f"<h3>{_e(p.get('name') or 'Project')}" + (f" ({_e(diff)})" if diff else "") + "</h3>"
        if _text(p.get("description")):
            block += f"<p>{_e(p.get('description'))}</p>"
        if _text(p.get("technologies")):
            block += f"<p><span class='label'>Technologies:</span> {_e(p.get('technologies'))}</p>"
        if _text(p.get("estimated_time")):
            block += f"<p><span class='label'>Estimated time:</span> {_e(p.get('estimated_time'))}</p>"
        out.append(block)
    return "".join(out)


def build_plan_html(target_role: str, plan: dict | str | None) -> str:
    """Build the HTML body for the plan. Tolerates missing/empty sections and odd types."""
    if isinstance(plan, str):
        plan = {"summary": plan}
    plan = plan if isinstance(plan, dict) else {}
    role = _text(target_role)

    parts = [
        "<h1>Career Plan</h1>",
        f"<p><span class='label'>Target role:</span> {_e(role) or 'Not specified'}</p>",
        f"<p class='meta'>Exported {datetime.now(timezone.utc).strftime('%Y-%m-%d')} · CareerCopilot AI</p>",
    ]
    if plan.get("llm_used") is False:
        parts.append("<p class='meta'>Note: built from the offline fallback roadmap because the AI model was unavailable.</p>")

    body = ""
    body += _section("Summary", f"<p>{_e(plan.get('summary'))}</p>" if _text(plan.get("summary")) else "")
    body += _section("Current State", f"<p>{_e(plan.get('current_state'))}</p>" if _text(plan.get("current_state")) else "")
    body += _section("Target State", f"<p>{_e(plan.get('target_state'))}</p>" if _text(plan.get("target_state")) else "")
    gaps = [g for g in (_skill_gap_line(g) for g in _items(plan.get("skill_gaps"))) if g]
    body += _section("Skill Gaps", _ul(gaps))
    if not gaps and _text(plan.get("skill_gap_note")):
        body += _section("Skill Gaps", f"<p>{_e(plan.get('skill_gap_note'))}</p>")
    body += _section("Learning Priorities", _ul(plan.get("learning_priorities")))
    body += _section("Roadmap", _roadmap_html(plan.get("roadmap_steps")))
    body += _section("Portfolio Projects", _projects_html(plan.get("portfolio_projects")))
    strategy = plan.get("application_strategy")
    if isinstance(strategy, dict):
        for key, title in _STRATEGY_TITLES.items():
            body += _section(title, _ul(strategy.get(key)))

    parts.append(body or "<p>This plan has no detailed sections yet. Generate it again to fill them in.</p>")
    return "<body>" + "".join(parts) + "</body>"


def build_plan_pdf(target_role: str, plan: dict | str | None) -> bytes:
    """Return the plan as PDF bytes (A4, 50pt margins, automatic page breaks)."""
    story = pymupdf.Story(html=build_plan_html(target_role, plan), user_css=_CSS)
    buf = io.BytesIO()
    writer = pymupdf.DocumentWriter(buf)
    mediabox = pymupdf.paper_rect("a4")
    where = mediabox + (50, 50, -50, -50)
    more = True
    pages = 0
    while more and pages < 60:  # hard cap so a pathological plan can't loop forever
        device = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(device)
        writer.end_page()
        pages += 1
    writer.close()
    return buf.getvalue()
