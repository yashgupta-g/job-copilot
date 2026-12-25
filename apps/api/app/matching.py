"""Step D: score open jobs that pass the free preference filter, with Claude.

One call per job (app/llm.py):
- system (cached, same bytes for every job): rubric + your preferences + every active
  resume fact with its key. Changes only when resume.yaml / preferences.yaml change.
- user: the job (title, company, place, description).
- answer (structured): the job's facts (skills, years, work mode, pay, limits), points per
  rubric part, reasons that cite fact keys, missing skills, red flags.

The score is the sum of the rubric parts, computed here, so every number can be traced.
Reasons may cite only real fact keys; unknown keys are dropped and counted (no made-up
experience). Each run stores a `matches` row (model, prompt version, tokens, cost) and
copies the score onto `jobs.score` for sorting. Your labels (`job_labels`) are compared with
the score bands to check agreement before any alerts are built (Phase 3).
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

import structlog
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app import llm
from app import models as m
from app.classify import LOCATION_LABELS
from app.config import get_settings
from app.db import get_session_factory

log = structlog.get_logger()
PROMPT_VERSION = "score-v1"
MAX_DESCRIPTION = 20_000  # characters; longer descriptions are cut and the prompt says so
PARTS = {"skills": 40, "level": 25, "role": 15, "place": 10, "terms": 10}
KIND_ORDER = ("summary", "experience", "project", "skill", "achievement", "education", "certification")


# ------------------------------------------------------------- answer ----


class JobFacts(BaseModel):
    role_summary: str = Field(description="One short line: what this job is.")
    must_have_skills: list[str] = Field(description="Skills the job requires.")
    nice_to_have_skills: list[str]
    min_years: int | None = Field(description="Minimum years of experience asked. null if not stated.")
    work_mode: Literal["remote", "hybrid", "onsite", "unclear"]
    locations: list[str]
    remote_scope: str | None = Field(description="Who can work remotely, e.g. 'India', 'US only'. null if not remote.")
    salary: str | None = Field(description="Pay as written in the job. null if not stated.")
    limits: list[str] = Field(description="Visa, citizenship, clearance, shift or travel limits.")


class Reason(BaseModel):
    text: str
    fact_keys: list[str] = Field(description="Keys of the candidate facts this point relies on.")


class ScoreAnswer(BaseModel):
    job: JobFacts
    skills_points: int = Field(description="0-40")
    level_points: int = Field(description="0-25")
    role_points: int = Field(description="0-15")
    place_points: int = Field(description="0-10")
    terms_points: int = Field(description="0-10")
    reasons: list[Reason] = Field(description="2-5 short points for and against.")
    missing_skills: list[str]
    red_flags: list[str]


def total(a: ScoreAnswer) -> tuple[int, dict[str, int]]:
    parts = {
        "skills": a.skills_points, "level": a.level_points, "role": a.role_points,
        "place": a.place_points, "terms": a.terms_points,
    }
    parts = {k: max(0, min(PARTS[k], int(v))) for k, v in parts.items()}
    return sum(parts.values()), parts


def verdict(score: float) -> str:
    return "strong" if score >= 75 else "good" if score >= 60 else "stretch" if score >= 40 else "weak"


# Your label vs Claude's band. "good" = strong or good, "maybe" = stretch, "bad" = weak.
LABEL_OF_VERDICT = {"strong": "good", "good": "good", "stretch": "maybe", "weak": "bad"}
AGREEMENT_TARGET = 0.8
MIN_LABELS = 20


# ------------------------------------------------------------- prompt ----

RUBRIC = """\
You judge how well one job fits one candidate, so the candidate spends time only on jobs
worth applying to. Use only the candidate facts below. Never assume a skill, tool, domain
or amount of experience that the facts do not show. If the job text is unclear, say so in
a reason instead of guessing.

Give points for each part (whole numbers):
- skills_points (0-40): how many of the job's must-have skills the facts show, with
  extra credit for real use in experience or projects over a skills-list mention.
- level_points (0-25): the job's level against the candidate's years.
  Asks at most the candidate's years + 1, or entry / junior / SDE 1 / SDE 2: 20-25.
  Asks 2 years more: 10-15. Asks 3+ years more, or senior / staff / lead / principal /
  manager titles: 0-5. Not stated: judge from the title and duties.
- role_points (0-15): how close the job is to the target roles.
- place_points (0-10), work mode in this order of preference: {modes}.
  Remote open to India: 10. Remote worldwide: 9. Hybrid in a preferred city: 7.
  Onsite in a preferred city: 5. Hybrid or onsite elsewhere in India: 3.
  Remote limited to other countries: {abroad_remote}. Onsite or hybrid abroad: 0.
- terms_points (0-10): pay at or above the minimum, or not stated: 7-10; pay below
  the minimum: 0-2; notice period, shifts, contract-only or unpaid terms lower it.

reasons: 2-5 short points, best first, with both strengths and gaps. Each cites the
fact_keys it relies on; use an empty list only for a point about the job alone.
missing_skills: must-have skills the facts do not show.
red_flags: anything that makes applying a poor use of time: far too senior, a location
or visa limit the candidate cannot meet, pay below the minimum, commission-only, unpaid,
scam signs. Empty if none.
Write short, plain English. No em dashes."""


def _prefs_block(p: dict) -> str:
    lines = [
        f"Target roles: {', '.join(p.get('target_titles') or [])}",
        f"Years of experience: {p.get('years_experience')}",
        f"Preferred cities: {', '.join(p.get('locations') or []) or 'any'}",
        f"Work mode, most wanted first: {', '.join(p.get('work_mode') or ['remote', 'hybrid', 'onsite'])}",
        f"Remote jobs based in other countries are fine: {'yes' if p.get('remote_abroad') else 'no'}",
    ]
    if p.get("min_ctc_lpa") is not None:
        lines.append(f"Minimum pay: {p['min_ctc_lpa']} LPA (lakh INR per year)")
    if p.get("notice_period_days") is not None:
        lines.append(f"Notice period: {p['notice_period_days']} days")
    if p.get("avoid_keywords"):
        lines.append(f"Avoid jobs about: {', '.join(p['avoid_keywords'])}")
    return "\n".join(lines)


def build_system(prefs: dict, facts: list[m.ResumeFact]) -> str:
    """Same input -> same bytes, so the prompt cache hits for every job in a run."""
    order = {k: i for i, k in enumerate(KIND_ORDER)}
    rows = sorted(facts, key=lambda f: (order.get(f.kind, 99), f.fact_key))
    fact_lines = "\n".join(
        f"{f.fact_key} [{f.kind}{' | ' + f.section if f.section else ''}]: {f.text}" for f in rows
    )
    modes = " > ".join(prefs.get("work_mode") or ["remote", "hybrid", "onsite"])
    rubric = RUBRIC.format(modes=modes, abroad_remote="6" if prefs.get("remote_abroad") else "2")
    return (
        f"{rubric}\n\n<preferences>\n{_prefs_block(prefs)}\n</preferences>\n\n"
        f"<candidate_facts>\n{fact_lines}\n</candidate_facts>"
    )


def build_user(job: m.Job) -> str:
    desc = (job.description or "").strip()
    cut = ""
    if len(desc) > MAX_DESCRIPTION:
        desc, cut = desc[:MAX_DESCRIPTION], f"\n[description cut at {MAX_DESCRIPTION:,} characters]"
    srcs = ", ".join(sorted({s.source for s in job.sources})) if job.sources else ""
    lines = [
        f"Title: {job.title}",
        f"Company: {job.company_name}",
        f"Location: {job.location or 'not stated'}"
        + (f" ({LOCATION_LABELS.get(job.location_kind, '')})" if job.location_kind else ""),
        f"Posted: {job.posted_at.date().isoformat() if job.posted_at else 'unknown'}",
        f"Seen on: {srcs}" if srcs else None,
    ]
    head = "\n".join(x for x in lines if x)
    body = desc or "(no description was published; judge from the title and company only)"
    return f"<job>\n{head}\n\nDescription:\n{body}{cut}\n</job>\n\nScore this job for the candidate."


# ---------------------------------------------------------------- run ----


@dataclass
class Context:
    version_id: uuid.UUID
    system: str
    fact_keys: set[str]


async def load_context(s: AsyncSession) -> Context:
    version = (
        await s.execute(
            select(m.ResumeVersion).options(selectinload(m.ResumeVersion.facts))
            .where(m.ResumeVersion.is_active.is_(True))
        )
    ).scalar_one_or_none()
    if version is None or not version.facts:
        raise llm.LlmError("No active resume. Run load-data first.")
    prefs = (await s.execute(select(m.Preferences.data))).scalars().first() or {}
    return Context(version.id, build_system(prefs, version.facts), {f.fact_key for f in version.facts})


async def score_one(s: AsyncSession, job: m.Job, ctx: Context) -> m.Match:
    res = await llm.structured(system=ctx.system, user=build_user(job), schema=ScoreAnswer)
    a = res.data
    score, parts = total(a)
    reasons, unknown = [], []
    for r in a.reasons:
        keys = [k for k in r.fact_keys if k in ctx.fact_keys]
        unknown += [k for k in r.fact_keys if k not in ctx.fact_keys]
        reasons.append({"text": r.text.strip(), "fact_keys": keys})
    match = m.Match(
        id=uuid.uuid4(), job_id=job.id, resume_version_id=ctx.version_id, score=float(score),
        reasons=reasons, missing_skills=a.missing_skills, red_flags=a.red_flags,
        model=res.model, prompt_version=PROMPT_VERSION,
        input_tokens=res.input_tokens, output_tokens=res.output_tokens,
        details={
            "verdict": verdict(score), "parts": parts, "unknown_fact_keys": unknown,
            "cache_read_tokens": res.cache_read_tokens, "cache_write_tokens": res.cache_write_tokens,
            "cost_usd": res.cost_usd, "request_id": res.request_id, "fallback": res.extra.get("fallback"),
        },
    )
    s.add(match)
    job.normalized = a.job.model_dump()
    job.score = float(score)
    job.scored_at = datetime.now(UTC)
    await s.flush()
    return match


@dataclass
class ScoreReport:
    candidates: int = 0
    scored: int = 0
    failed: int = 0
    left_for_later: int = 0  # over today's limit
    cost_usd: float = 0.0
    stopped: str | None = None  # why the run stopped early
    errors: list[str] = field(default_factory=list)


async def scored_today(s: AsyncSession) -> int:
    since = datetime.now(UTC) - timedelta(hours=24)
    return (await s.execute(select(func.count(m.Match.id)).where(m.Match.created_at >= since))).scalar_one()


async def score_jobs(limit: int | None = None, job_ids: list[uuid.UUID] | None = None) -> ScoreReport:
    """Score open, preference-passing jobs that have no score for the active resume and the
    current prompt (or exactly `job_ids`). Batch runs respect SCORE_DAILY_LIMIT."""
    st = get_settings()
    factory = get_session_factory()
    report = ScoreReport()
    async with factory() as s:
        ctx = await load_context(s)
        if job_ids:
            ids = list(job_ids)
        else:
            done = select(m.Match.job_id).where(
                m.Match.resume_version_id == ctx.version_id, m.Match.prompt_version == PROMPT_VERSION
            )
            q = (
                select(m.Job.id)
                .where(m.Job.is_open.is_(True), m.Job.pref_pass.is_(True), m.Job.id.not_in(done))
                .order_by(m.Job.first_seen_at.desc())
            )
            ids = list((await s.execute(q)).scalars())
            report.candidates = len(ids)
            room = max(0, st.SCORE_DAILY_LIMIT - await scored_today(s))
            cap = min(room, limit) if limit else room
            report.left_for_later = max(0, len(ids) - cap)
            ids = ids[:cap]
        report.candidates = report.candidates or len(ids)

    sem = asyncio.Semaphore(st.SCORE_CONCURRENCY)
    stop = asyncio.Event()

    async def one(job_id: uuid.UUID) -> None:
        if stop.is_set():
            return
        async with sem, factory() as s:
            if stop.is_set():
                return
            job = (
                await s.execute(select(m.Job).options(selectinload(m.Job.sources)).where(m.Job.id == job_id))
            ).scalar_one_or_none()
            if job is None:
                return
            try:
                match = await score_one(s, job, ctx)
                await s.commit()
                report.scored += 1
                report.cost_usd += match.details.get("cost_usd") or 0
                log.info("score.job", job=job.title, company=job.company_name, score=match.score,
                         cost=match.details.get("cost_usd"))
            except (llm.LlmNotConfigured, llm.LlmRateLimited) as e:
                stop.set()
                report.stopped = str(e)
            except llm.LlmError as e:
                await s.rollback()
                report.failed += 1
                report.errors.append(f"{job.title} @ {job.company_name}: {e}"[:300])

    await asyncio.gather(*(one(i) for i in ids))
    report.cost_usd = round(report.cost_usd, 4)
    return report


# --------------------------------------------------------- agreement ----


@dataclass
class EvalRow:
    job_id: uuid.UUID
    title: str
    company_name: str
    label: str
    score: float | None
    verdict: str | None
    agree: bool | None


async def agreement(s: AsyncSession) -> tuple[list[EvalRow], int, int]:
    """Your labels vs the latest score of each labelled job. Returns rows, scored, agreed."""
    rows = (
        await s.execute(
            select(m.JobLabel.job_id, m.JobLabel.label, m.Job.title, m.Job.company_name, m.Job.score)
            .join(m.Job, m.Job.id == m.JobLabel.job_id)
            .order_by(m.JobLabel.updated_at.desc())
        )
    ).all()
    out, scored, agreed = [], 0, 0
    for job_id, label, title, company, score in rows:
        v = verdict(score) if score is not None else None
        ok = (LABEL_OF_VERDICT[v] == label) if v else None
        scored += v is not None
        agreed += bool(ok)
        out.append(EvalRow(job_id, title, company, label, score, v, ok))
    return out, scored, agreed
