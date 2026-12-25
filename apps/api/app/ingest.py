"""Turn fetched jobs into Job + JobSource rows.

Rules:
- Same (source, external_id) seen again -> update that job, bump last_seen_at.
- New posting whose dedupe_hash matches an existing job -> attach as another source
  of that job (same job seen on two sites collapses into one row).
- Else, same company + same title on a DIFFERENT source, and the places overlap
  ("London / New York / Remote (US)" on YC vs "New York" on Ashby) -> also merged.
  Two postings from one source are never merged this way (one board listing a role in
  two cities means two openings).
- Company boards (Greenhouse, ...): a job whose postings vanished from the board ->
  is_open=False, unless another source saw it in the last 3 days.
- Job boards (RemoteOK, Himalayas, ...) return a window, not a full list, so a job
  closes only after this board has not seen it for 3 days (same other-source rule).
- Captures (browser extension) never close a job by themselves.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app import models as m
from app.sources.base import FetchedJob
from app.textnorm import CITY_ALIASES, norm, norm_company

OTHER_SOURCE_GRACE = timedelta(days=3)
BOARD_STALE = timedelta(days=3)


def _norm_city(location: str | None) -> str:
    """First place in the location string, aliased. 'Bangalore, India' -> 'bengaluru'."""
    first = re.split(r"[,/|;(]| - ", location or "", maxsplit=1)[0]
    city = norm(first)
    city = re.sub(r"\b(hq|office|remote)\b", "", city).strip() or norm(first)
    for alias, canonical in CITY_ALIASES.items():
        city = re.sub(rf"\b{alias}\b", canonical, city)
    return city


# Country / region words: two places overlap on these only if neither side names a city.
_BROAD_PLACES = {
    "india", "us", "usa", "united states", "uk", "united kingdom", "eu", "europe", "emea",
    "apac", "latam", "americas", "north america", "canada", "worldwide", "global", "anywhere",
}
_PLACE_ALIASES = {
    "usa": "us", "united states": "us", "united states of america": "us", "u s": "us",
    "united kingdom": "uk", "anywhere in the world": "worldwide", "global": "worldwide",
}
_NOT_PLACE = re.compile(r"\b(remote|hybrid|onsite|on site|in office|office|hq|only|based|first)\b")


def place_set(location: str | None) -> set[str]:
    """'Bangalore, India / Remote' -> {'bengaluru', 'india'}."""
    out = set()
    for part in re.split(r"[,/|;()&+]| - | or | and ", (location or "").lower()):
        p = re.sub(r"\s+", " ", _NOT_PLACE.sub(" ", norm(part))).strip()
        for alias, canonical in CITY_ALIASES.items():
            p = re.sub(rf"\b{alias}\b", canonical, p)
        p = _PLACE_ALIASES.get(p, p)
        if p:
            out.add(p)
    return out


def places_overlap(a: str | None, b: str | None) -> bool:
    pa, pb = place_set(a), place_set(b)
    if not pa or not pb:
        return True  # one side has no place: company + title decide
    ca, cb = pa - _BROAD_PLACES, pb - _BROAD_PLACES
    if ca and cb:
        return bool(ca & cb)
    return bool(pa & pb)


def _cross_source_match(candidates: list[m.Job], source: str, location: str | None) -> m.Job | None:
    for job in candidates:
        if any(s.source == source for s in job.sources):
            continue
        if places_overlap(job.location, location):
            return job
    return None


def dedupe_hash(company: str, title: str, location: str | None) -> str:
    key = "|".join((norm_company(company), norm(title), _norm_city(location)))
    return hashlib.sha256(key.encode()).hexdigest()


@dataclass
class IngestReport:
    fetched: int = 0
    new: int = 0
    updated: int = 0
    merged: int = 0  # new posting attached to an existing job (cross-source or duplicate post)
    closed: int = 0
    job_ids: list[uuid.UUID] = field(default_factory=list)


async def ingest_company(
    session: AsyncSession, company: m.Company, fetched: list[FetchedJob]
) -> IngestReport:
    """One company's ATS board: the full list of its open jobs."""
    return await ingest_postings(
        session, company.ats, fetched, company_id=company.id, close="missing_from_company"
    )


async def ingest_postings(
    session: AsyncSession,
    source: str,
    fetched: list[FetchedJob],
    *,
    company_id: uuid.UUID | None = None,
    close: Literal["missing_from_company", "stale", "never"] = "never",
) -> IngestReport:
    """Upsert postings from one source. Returns counts; jobs touched are in report.job_ids."""
    now = datetime.now(UTC)
    report = IngestReport(fetched=len(fetched))
    ats = source

    ext_ids = [f.external_id for f in fetched]
    existing_sources: dict[str, m.JobSource] = {}
    if ext_ids:
        rows = await session.execute(
            select(m.JobSource)
            .options(selectinload(m.JobSource.job))
            .where(m.JobSource.source == ats, m.JobSource.external_id.in_(ext_ids))
        )
        existing_sources = {s.external_id: s for s in rows.scalars()}

    hashes = {f.external_id: dedupe_hash(f.company_name, f.title, f.location) for f in fetched}
    jobs_by_hash: dict[str, m.Job] = {}
    if hashes:
        rows = await session.execute(
            select(m.Job).where(m.Job.dedupe_hash.in_(set(hashes.values())))
        )
        jobs_by_hash = {j.dedupe_hash: j for j in rows.scalars()}

    # Open jobs of the same companies, for the cross-source match (only postings we can't place yet).
    unplaced = {
        f.company_name.lower() for f in fetched
        if f.external_id not in existing_sources and hashes[f.external_id] not in jobs_by_hash
    }
    same_name: dict[tuple[str, str], list[m.Job]] = {}
    if unplaced:
        rows = await session.execute(
            select(m.Job).options(selectinload(m.Job.sources))
            .where(func.lower(m.Job.company_name).in_(unplaced), m.Job.is_open.is_(True))
        )
        for j in rows.scalars():
            same_name.setdefault((norm_company(j.company_name), norm(j.title)), []).append(j)

    for f in fetched:
        src = existing_sources.get(f.external_id)
        if src is not None:
            job = src.job
            report.updated += 1
        else:
            h = hashes[f.external_id]
            job = jobs_by_hash.get(h) or _cross_source_match(
                same_name.get((norm_company(f.company_name), norm(f.title)), []), ats, f.location
            )
            if job is None:
                job = m.Job(
                    id=uuid.uuid4(),
                    dedupe_hash=h,
                    title=f.title[:300],
                    company_name=f.company_name[:200],
                    first_seen_at=now,
                )
                session.add(job)
                jobs_by_hash[h] = job
                report.new += 1
            else:
                report.merged += 1
            src = m.JobSource(job=job, source=ats, external_id=f.external_id)
            session.add(src)
            existing_sources[f.external_id] = src

        if company_id is not None:
            job.company_id = company_id
        job.location = (f.location or job.location or "")[:300] or None
        if f.description:
            job.description = f.description
        if f.posted_at and (job.posted_at is None or f.posted_at < job.posted_at):
            job.posted_at = f.posted_at
        job.last_seen_at = now
        job.is_open = True
        src.url = f.url
        src.raw = f.raw
        src.seen_at = now
        report.job_ids.append(job.id)

    await session.flush()
    if close == "missing_from_company" and company_id is not None:
        report.closed = await _close(
            session, ats, now, select(m.Job).where(m.Job.company_id == company_id), seen_before=now
        )
    elif close == "stale" and fetched:
        on_board = select(m.JobSource.job_id).where(m.JobSource.source == ats)
        report.closed = await _close(
            session, ats, now, select(m.Job).where(m.Job.id.in_(on_board)),
            seen_before=now - BOARD_STALE,
        )
    return report


async def _close(session: AsyncSession, ats: str, now: datetime, jobs_q, seen_before: datetime) -> int:
    """Close open jobs whose postings on `ats` were all last seen before `seen_before`,
    unless another source saw them recently."""
    closed = 0

    rows = await session.execute(
        jobs_q.options(selectinload(m.Job.sources)).where(m.Job.is_open.is_(True))
    )
    for job in rows.scalars():
        this_ats = [s for s in job.sources if s.source == ats]
        if not this_ats or any(s.seen_at >= seen_before for s in this_ats):
            continue
        others_recent = any(
            s.source != ats and s.seen_at >= now - OTHER_SOURCE_GRACE for s in job.sources
        )
        if not others_recent:
            job.is_open = False
            closed += 1
    await session.flush()
    return closed
