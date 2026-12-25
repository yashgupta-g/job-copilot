"""Daily YC sync: keep the watchlist in step with YC companies that are hiring.

Company list: the open yc-oss dataset (github.com/yc-oss/api), rebuilt daily from YC's
public directory. We keep companies that are hiring and list India or Remote in their
regions, add them as ats="yc" (origin="yc"), and un-watch YC companies that stopped.
Their jobs are then read from each company's public YC jobs page (app/sources/yc.py).
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx
from sqlalchemy import select, true, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app import models as m
from app.sources.base import SourceError, get_json
from app.textnorm import norm_company

HIRING_URL = "https://yc-oss.github.io/api/companies/hiring.json"
WANTED_REGIONS = {"India", "Remote"}
MIN_EXPECTED = 50  # fewer than this = broken download; then change nothing


@dataclass
class YcSyncReport:
    listed: int = 0  # hiring YC companies in the dataset
    kept: int = 0  # India / Remote ones
    skipped_known: int = 0  # already watched via companies.yaml (same name)
    added: int = 0
    unwatched: int = 0


def _name_key(name: str) -> str:
    """'Bolna AI' and 'Bolna' are the same company for this check."""
    key = norm_company(name)
    return key.removesuffix(" ai").removesuffix(" inc").strip()


def pick_companies(items: list[dict]) -> list[dict]:
    out = []
    for c in items:
        if not c.get("isHiring") or not c.get("slug") or not c.get("name"):
            continue
        regions = set(c.get("regions") or [])
        if regions & WANTED_REGIONS or "India" in (c.get("all_locations") or ""):
            out.append(c)
    return out


async def sync_yc_companies(session: AsyncSession, client: httpx.AsyncClient) -> YcSyncReport:
    payload = await get_json(client, HIRING_URL, ats="yc-oss", slug="hiring")
    if not isinstance(payload, list):
        raise SourceError("yc-oss: hiring.json was not a list")
    report = YcSyncReport(listed=len(payload))
    picked = pick_companies(payload)
    report.kept = len(picked)
    if report.kept < MIN_EXPECTED:
        raise SourceError(f"yc-oss: only {report.kept} hiring India/Remote companies, looks broken")

    yaml_names = {
        _name_key(n)
        for n in (
            await session.execute(select(m.Company.name).where(m.Company.origin == "yaml"))
        ).scalars()
    }
    existing = set(
        (await session.execute(select(m.Company.ats_slug).where(m.Company.ats == "yc"))).scalars()
    )

    keep_slugs: set[str] = set()
    for c in picked:
        if _name_key(c["name"]) in yaml_names:
            report.skipped_known += 1
            continue
        slug = c["slug"]
        keep_slugs.add(slug)
        if slug not in existing:
            report.added += 1
        await session.execute(
            insert(m.Company)
            .values(
                name=c["name"][:200], ats="yc", ats_slug=slug, careers_url=c.get("url"),
                watch=True, origin="yc",
            )
            .on_conflict_do_update(
                constraint="uq_companies_ats_slug",
                set_={"name": c["name"][:200], "careers_url": c.get("url"), "watch": True},
                where=m.Company.origin == "yc",  # never touch a row you put in companies.yaml
            )
        )

    # YC companies that stopped hiring (or left India / Remote): stop watching, close their jobs.
    stale = (
        await session.execute(
            select(m.Company.id).where(
                m.Company.origin == "yc",
                m.Company.watch.is_(True),
                m.Company.ats_slug.not_in(keep_slugs) if keep_slugs else true(),
            )
        )
    ).scalars().all()
    if stale:
        await session.execute(
            update(m.Company).where(m.Company.id.in_(stale)).values(watch=False)
            .execution_options(synchronize_session=False)
        )
        await session.execute(
            update(m.Job).where(m.Job.company_id.in_(stale), m.Job.is_open.is_(True))
            .values(is_open=False).execution_options(synchronize_session=False)
        )
    report.unwatched = len(stale)
    await session.flush()
    return report
