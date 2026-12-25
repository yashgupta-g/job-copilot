"""Load validated YAML data into Postgres. Safe to run again and again (idempotent)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app import models as m
from app.data_files import DataBundle, content_hash, resume_to_facts
from app.prefilter import refilter


@dataclass
class LoadReport:
    resume_version_new: bool
    resume_facts: int
    answers: int
    companies: int
    jobs_checked: int = 0
    jobs_pref_pass: int = 0


async def load_into_db(session: AsyncSession, bundle: DataBundle) -> LoadReport:
    # Profile + preferences: single row each, replace contents.
    basics = bundle.resume.basics
    profile = (await session.execute(select(m.Profile))).scalar_one_or_none()
    if profile is None:
        profile = m.Profile(name=basics.name)
        session.add(profile)
    profile.name = basics.name
    profile.email = basics.email
    profile.phone = basics.phone
    profile.location = basics.location
    profile.links = dict(basics.links)

    prefs = (await session.execute(select(m.Preferences))).scalar_one_or_none()
    if prefs is None:
        session.add(m.Preferences(data=bundle.preferences.model_dump()))
    else:
        prefs.data = bundle.preferences.model_dump()

    # Answers: upsert by key, drop keys you removed from the file.
    keys = [a.key for a in bundle.answers]
    for a in bundle.answers:
        await session.execute(
            insert(m.Answer)
            .values(key=a.key, question=a.question, answer=a.answer)
            .on_conflict_do_update(
                index_elements=[m.Answer.key], set_={"question": a.question, "answer": a.answer}
            )
        )
    await session.execute(delete(m.Answer).where(m.Answer.key.not_in(keys)))

    # Companies: upsert by (ats, slug). Removed ones are un-watched, not deleted (keep history).
    for c in bundle.companies:
        slug = c.slug or c.name.lower()
        await session.execute(
            insert(m.Company)
            .values(
                name=c.name, ats=c.ats, ats_slug=slug, careers_url=c.careers_url, watch=c.watch,
                origin="yaml",
            )
            .on_conflict_do_update(
                constraint="uq_companies_ats_slug",
                set_={"name": c.name, "careers_url": c.careers_url, "watch": c.watch, "origin": "yaml"},
            )
        )
    listed = {(c.ats, c.slug or c.name.lower()) for c in bundle.companies if c.watch}
    unwatched_ids = []
    yaml_companies = select(m.Company).where(m.Company.origin == "yaml")  # leave discovered ones alone
    for company in (await session.execute(yaml_companies)).scalars():
        if (company.ats, company.ats_slug) not in listed:
            company.watch = False
            unwatched_ids.append(company.id)
    # Jobs of companies we no longer watch are never refreshed, so "open" would go stale.
    if unwatched_ids:
        await session.execute(
            update(m.Job)
            .where(m.Job.company_id.in_(unwatched_ids), m.Job.is_open.is_(True))
            .values(is_open=False)
            .execution_options(synchronize_session=False)
        )

    # Resume: new version only when content changed.
    h = content_hash(bundle.resume_raw)
    existing = (
        await session.execute(select(m.ResumeVersion).where(m.ResumeVersion.content_hash == h))
    ).scalar_one_or_none()
    facts = resume_to_facts(bundle.resume)
    is_new = existing is None
    if is_new:
        version_id = uuid.uuid4()
        version = m.ResumeVersion(id=version_id, content_hash=h, raw=bundle.resume_raw)
        version.facts = [
            m.ResumeFact(
                fact_key=f.fact_key, kind=f.kind, section=f.section, text=f.text, tags=list(f.tags)
            )
            for f in facts
        ]
        session.add(version)
        await session.flush()
    else:
        version_id = existing.id
    # Exactly one active version: the one matching the current file.
    await session.execute(
        update(m.ResumeVersion)
        .values(is_active=(m.ResumeVersion.id == version_id))
        .execution_options(synchronize_session=False)
    )
    await session.flush()

    # Preferences may have changed: re-check every job.
    pref = await refilter(session)
    return LoadReport(
        resume_version_new=is_new,
        resume_facts=len(facts),
        answers=len(bundle.answers),
        companies=len(bundle.companies),
        jobs_checked=pref.checked,
        jobs_pref_pass=pref.passed,
    )
