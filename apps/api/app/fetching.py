"""Fetch watched companies (or one) and remote job boards, ingest, record each result."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

import structlog
from sqlalchemy import select

from app import models as m
from app.contacts import save_yc_founders, scan_job_emails
from app.db import get_session_factory
from app.ingest import IngestReport, ingest_company, ingest_postings
from app.prefilter import refilter
from app.sources import BOARDS, FETCHERS, WANTS_KNOWN, SourceError
from app.sources.base import RateLimited, make_client

log = structlog.get_logger()
CONCURRENCY = 4  # be polite to the job boards
# Sites that rate-limit hard or serve big pages: one company at a time, this many seconds
# apart, stop at the first 429. They are not in the 2-hourly fetch_jobs run.
POLITE_DELAY = {"yc": 3.0, "workday": 10.0, "zoho_recruit": 3.0, "freshteam": 3.0}
SLOW_ATS = ("workday", "zoho_recruit", "freshteam")  # celery fetch_slow_ats, every 6 h


@dataclass
class CompanyResult:
    company: str
    ats: str
    slug: str | None
    ok: bool
    error: str | None = None
    report: IngestReport | None = None
    rate_limited: bool = False

    def as_dict(self) -> dict:
        return asdict(self)


async def _fetch_one(client, sem: asyncio.Semaphore, company_id: uuid.UUID) -> CompanyResult:
    factory = get_session_factory()
    async with factory() as s:
        c = await s.get(m.Company, company_id)
        name, ats, slug = c.name, c.ats, c.ats_slug
        kwargs = {}
        if ats in WANTS_KNOWN:
            kwargs["known"] = set(
                (await s.execute(
                    select(m.JobSource.external_id).join(m.Job, m.Job.id == m.JobSource.job_id)
                    .where(m.JobSource.source == ats, m.Job.company_id == company_id,
                           m.Job.description.is_not(None))
                )).scalars()
            )

    jobs, error, limited = None, None, False
    fetcher = FETCHERS.get(ats)
    if fetcher is None:
        error = f"ATS '{ats}' is not supported yet (planned in a later phase)"
    elif not slug:
        error = "missing slug in companies.yaml"
    else:
        async with sem:
            try:
                jobs = await fetcher(client, slug, name, **kwargs)
            except RateLimited as e:
                error, limited = str(e), True
            except SourceError as e:
                error = str(e)

    if limited:
        # Not fetched: keep last_fetched_at, so this company goes first next run.
        async with factory() as s:
            c = await s.get(m.Company, company_id)
            c.last_error = error
            await s.commit()
        return CompanyResult(name, ats, slug, ok=False, error=error, rate_limited=True)

    async with factory() as s:
        c = await s.get(m.Company, company_id)
        report = None
        try:
            if jobs is not None:
                report = await ingest_company(s, c, jobs)
                await refilter(s, company_id=c.id)
                await scan_job_emails(s, report.job_ids)
                if getattr(jobs, "company", None):
                    await save_yc_founders(s, c, jobs.company)
            c.last_error = error
            c.last_fetched_at = datetime.now(UTC)
            await s.commit()
        except Exception as e:  # noqa: BLE001 - one company failing must not stop the rest
            await s.rollback()
            error = f"ingest failed: {type(e).__name__}: {e}"[:500]
            c = await s.get(m.Company, company_id)
            c.last_error = error
            c.last_fetched_at = datetime.now(UTC)
            await s.commit()
            report = None

    result = CompanyResult(name, ats, slug, ok=error is None, error=error, report=report)
    log.info("fetch.company", **{k: v for k, v in result.as_dict().items() if k != "report"},
             **({k: v for k, v in asdict(report).items() if k != "job_ids"} if report else {}))
    return result


async def run_fetch(
    company_id: uuid.UUID | None = None,
    *,
    only_ats: str | None = None,
    skip_ats: tuple[str, ...] = (),
    limit: int | None = None,
) -> list[CompanyResult]:
    """Fetch one company, or watched ones (optionally only / except some ATS).

    With only_ats set to a POLITE_DELAY site: oldest-fetched first, at most `limit`
    companies, one at a time, and the run stops at the first 429.
    """
    polite = POLITE_DELAY.get(only_ats or "")
    async with get_session_factory()() as s:
        q = select(m.Company.id)
        q = q.where(m.Company.id == company_id) if company_id else q.where(m.Company.watch.is_(True))
        if only_ats:
            q = q.where(m.Company.ats == only_ats)
        if skip_ats:
            q = q.where(m.Company.ats.not_in(skip_ats))
        if polite:
            q = q.order_by(m.Company.last_fetched_at.asc().nulls_first(), m.Company.name)
        else:
            q = q.order_by(m.Company.name)
        if limit:
            q = q.limit(limit)
        ids = list((await s.execute(q)).scalars())

    sem = asyncio.Semaphore(CONCURRENCY)
    async with make_client() as client:
        if not polite:
            return list(await asyncio.gather(*(_fetch_one(client, sem, cid) for cid in ids)))
        results: list[CompanyResult] = []
        for i, cid in enumerate(ids):
            if i:
                await asyncio.sleep(polite)
            r = await _fetch_one(client, sem, cid)
            results.append(r)
            if r.rate_limited:
                log.warning("fetch.rate_limited", ats=only_ats, done=i, stopped_before=len(ids) - i - 1)
                break
        return results


# ------------------------------------------------------------- boards ----


@dataclass
class BoardResult:
    board: str
    ok: bool
    error: str | None = None
    report: IngestReport | None = None

    def as_dict(self) -> dict:
        d = asdict(self)
        if d["report"]:
            d["report"].pop("job_ids", None)
        return d


async def run_boards(only: list[str] | None = None) -> list[BoardResult]:
    """Fetch remote job boards one after another. Boards turned off in the `boards`
    table (enabled = false) are skipped unless named in `only`."""
    from sqlalchemy.dialects.postgresql import insert

    factory = get_session_factory()
    keys = [k for k in BOARDS if not only or k in only]
    async with factory() as s:
        for k in keys:
            await s.execute(
                insert(m.Board).values(id=uuid.uuid4(), key=k, name=BOARDS[k].name)
                .on_conflict_do_update(index_elements=[m.Board.key], set_={"name": BOARDS[k].name})
            )
        await s.commit()
        off = set((await s.execute(select(m.Board.key).where(m.Board.enabled.is_(False)))).scalars())
    keys = [k for k in keys if k not in off or (only and k in only)]

    results: list[BoardResult] = []
    async with make_client() as client:
        for k in keys:
            jobs, error = None, None
            try:
                jobs = await BOARDS[k].fetch(client)
            except SourceError as e:
                error = str(e)
            async with factory() as s:
                board = (await s.execute(select(m.Board).where(m.Board.key == k))).scalar_one()
                report = None
                try:
                    if jobs:
                        report = await ingest_postings(s, k, jobs, close="stale")
                        await refilter(s, job_ids=report.job_ids)
                        await scan_job_emails(s, report.job_ids)
                    elif jobs is not None:
                        error = "board returned 0 jobs (kept existing jobs open)"
                except Exception as e:  # noqa: BLE001 - one board failing must not stop the rest
                    await s.rollback()
                    board = (await s.execute(select(m.Board).where(m.Board.key == k))).scalar_one()
                    error, report = f"ingest failed: {type(e).__name__}: {e}"[:500], None
                board.last_error = error
                board.last_count = len(jobs) if jobs is not None else None
                board.last_fetched_at = datetime.now(UTC)
                await s.commit()
            r = BoardResult(k, ok=error is None, error=error, report=report)
            log.info("fetch.board", board=k, ok=r.ok, error=error,
                     **({x: y for x, y in asdict(report).items() if x != "job_ids"} if report else {}))
            results.append(r)
    return results
