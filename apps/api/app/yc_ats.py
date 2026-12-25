"""YC company -> its own Ashby / Greenhouse / Lever board.

YC jobs pages give a short description and no real posted date. Many YC startups post
the same jobs on a public Ashby / Greenhouse / Lever board, with the full description
and real dates. For each watched YC company we try its YC slug and its name as a board
slug on those 3 public APIs (the same ones we already fetch every 2 hours).

A board counts only if at least one of its job titles equals a title the company has
open on YC. So a different company with the same name is never added.
A match becomes a new watched company (origin "yc_ats", same name as on YC); fetch_jobs
keeps it fresh and its jobs merge with the YC copies (same company + title + city).
Each YC company is checked again after RECHECK_DAYS (boards change rarely).
"""

from __future__ import annotations

import asyncio
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import httpx
import structlog
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert

from app import models as m
from app.db import get_session_factory
from app.sources import FETCHERS
from app.sources.base import FetchedJob, RateLimited, SourceError, make_client
from app.textnorm import norm

log = structlog.get_logger()
PROBE_ORDER = ("ashby", "greenhouse", "lever")  # Ashby is the most common at YC startups
BOARD_URL = {
    "ashby": "https://jobs.ashbyhq.com/{}",
    "greenhouse": "https://job-boards.greenhouse.io/{}",
    "lever": "https://jobs.lever.co/{}",
}
RECHECK_DAYS = 30
CONCURRENCY = 4  # companies at a time; probes for one company run one after another


@dataclass
class YcAtsReport:
    checked: int = 0
    found: int = 0  # new board added and watched
    already: int = 0  # board was already watched (e.g. in companies.yaml)
    no_board: int = 0
    no_yc_jobs: int = 0  # nothing open on YC to compare titles with
    errors: int = 0  # rate limited or network trouble; tried again next run
    added: list[tuple[uuid.UUID, str]] = field(default_factory=list)  # (company id, "Name: ats/slug")


def candidate_slugs(yc_slug: str | None, name: str) -> list[str]:
    """YC slug, then the name squashed ('Bolna AI' -> 'bolnaai') and hyphenated."""
    low = name.lower()
    compact = re.sub(r"[^a-z0-9]", "", low)
    hyphen = re.sub(r"[^a-z0-9]+", "-", low).strip("-")
    return list(dict.fromkeys(s for s in (yc_slug, compact, hyphen) if s))


def same_jobs(yc_titles: set[str], board_jobs: list[FetchedJob]) -> bool:
    return any(norm(j.title) in yc_titles for j in board_jobs)


async def find_board(
    client: httpx.AsyncClient, yc_slug: str | None, name: str, yc_titles: set[str]
) -> tuple[str, str] | None:
    """(ats, slug) of the first board whose jobs match the YC titles, else None.
    Raises RateLimited so the company is tried again next run."""
    for ats in PROBE_ORDER:
        for slug in candidate_slugs(yc_slug, name):
            try:
                jobs = await FETCHERS[ats](client, slug, name)
            except RateLimited:
                raise
            except SourceError:
                continue  # 404 = no board with this slug
            if jobs and same_jobs(yc_titles, jobs):
                return ats, slug
    return None


async def link_yc_companies(limit: int | None = None) -> YcAtsReport:
    factory = get_session_factory()
    now = datetime.now(UTC)
    report = YcAtsReport()
    async with factory() as s:
        q = (
            select(m.Company.id, m.Company.name, m.Company.ats_slug, m.Company.website)
            .where(
                m.Company.ats == "yc", m.Company.watch.is_(True),
                m.Company.last_fetched_at.is_not(None),  # need its YC jobs to compare
                or_(m.Company.ats_checked_at.is_(None),
                    m.Company.ats_checked_at < now - timedelta(days=RECHECK_DAYS)),
            )
            .order_by(m.Company.ats_checked_at.asc().nulls_first(), m.Company.name)
        )
        if limit:
            q = q.limit(limit)
        companies = (await s.execute(q)).all()
        ids = [c.id for c in companies]
        titles: dict[uuid.UUID, set[str]] = {}
        if ids:
            rows = await s.execute(
                select(m.Job.company_id, m.Job.title)
                .where(m.Job.company_id.in_(ids), m.Job.is_open.is_(True))
            )
            for cid, title in rows.all():
                titles.setdefault(cid, set()).add(norm(title))

    sem = asyncio.Semaphore(CONCURRENCY)

    async def one(client: httpx.AsyncClient, c) -> None:
        yc_titles = titles.get(c.id, set())
        hit, error = None, False
        if yc_titles:
            async with sem:
                try:
                    hit = await find_board(client, c.ats_slug, c.name, yc_titles)
                except RateLimited as e:
                    error = True
                    log.warning("yc_ats.rate_limited", company=c.name, error=str(e))
        async with factory() as s:
            if hit:
                ats, slug = hit
                new_id = (
                    await s.execute(
                        insert(m.Company)
                        .values(id=uuid.uuid4(), name=c.name, ats=ats, ats_slug=slug,
                                careers_url=BOARD_URL[ats].format(slug), website=c.website,
                                watch=True, origin="yc_ats")
                        .on_conflict_do_nothing(constraint="uq_companies_ats_slug")
                        .returning(m.Company.id)
                    )
                ).scalar_one_or_none()
                if new_id:
                    report.found += 1
                    report.added.append((new_id, f"{c.name}: {ats}/{slug}"))
                else:
                    report.already += 1
            elif error:
                report.errors += 1
            elif not yc_titles:
                report.no_yc_jobs += 1
            else:
                report.no_board += 1
            if not error:
                row = await s.get(m.Company, c.id)
                row.ats_checked_at = datetime.now(UTC)
            await s.commit()
        report.checked += 1

    async with make_client() as client:
        await asyncio.gather(*(one(client, c) for c in companies))
    log.info("yc_ats.done", **{k: v for k, v in report.__dict__.items() if k != "added"})
    return report
