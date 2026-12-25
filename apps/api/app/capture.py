"""Jobs saved from the browser extension (LinkedIn / Naukri / any job page the user opens).

The user clicks Save on a page they are viewing; nothing here logs in or crawls.
Captured jobs go through the same ingest as fetched ones, so a LinkedIn copy of a
Greenhouse job merges into the same row. Captures never close a job.
"""

from __future__ import annotations

import hashlib
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app import models as m
from app.contacts import guess_relation, link_contact_job, scan_job_emails, upsert_contact
from app.ingest import ingest_postings
from app.prefilter import refilter
from app.schemas import CaptureIn
from app.sources.base import FetchedJob
from app.textnorm import norm_company


def _external_id(data: CaptureIn) -> str:
    if data.external_id:
        return data.external_id
    # No id from the page: the URL without query / fragment identifies the posting.
    p = urlsplit(data.url)
    bare = urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), "", ""))
    return "url:" + hashlib.sha1(bare.encode()).hexdigest()[:20]


async def _company_id(session: AsyncSession, name: str):
    key = norm_company(name)
    rows = await session.execute(select(m.Company.id, m.Company.name))
    for cid, cname in rows.all():
        if norm_company(cname) == key:
            return cid
    return None


def _team_relation(title: str | None) -> str:
    """Hiring team on a job page: a recruiter, or an engineer / manager who will hire.
    No title usually means the LinkedIn "job poster", most often a recruiter (Assumption)."""
    if not title:
        return "recruiter"
    rel = guess_relation(title)
    return "hiring_manager" if rel == "employee" else rel


async def capture(session: AsyncSession, data: CaptureIn) -> tuple[str, m.Job, int]:
    """Save one captured job and the people shown with it (hiring team).
    Returns ("new" | "merged" | "updated", job, people saved). Caller commits."""
    fetched = FetchedJob(
        source=data.source,
        external_id=_external_id(data),
        url=data.url,
        title=data.title,
        company_name=data.company,
        location=data.location,
        description=data.description,
        posted_at=data.posted_at,
        raw={"captured": True, "page_url": data.url},
    )
    company_id = await _company_id(session, data.company)
    report = await ingest_postings(session, data.source, [fetched], company_id=company_id)
    await refilter(session, job_ids=report.job_ids)
    await scan_job_emails(session, report.job_ids)
    job_id = report.job_ids[0]
    for p in data.people:
        contact, _ = await upsert_contact(
            session,
            name=p.name,
            source="extension",
            title=p.title,
            company=data.company,
            company_id=company_id,
            profile_url=p.profile_url,
            relation=_team_relation(p.title),
        )
        await link_contact_job(session, contact.id, job_id)
    job = (
        await session.execute(
            select(m.Job).options(selectinload(m.Job.sources)).where(m.Job.id == job_id)
        )
    ).scalar_one()
    await session.refresh(job, attribute_names=["sources"])
    result = "new" if report.new else "merged" if report.merged else "updated"
    return result, job, len(data.people)
