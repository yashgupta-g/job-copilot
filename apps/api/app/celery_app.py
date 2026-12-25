"""Celery worker + beat. Beat runs fetch_jobs every FETCH_INTERVAL_MINUTES."""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta

from celery import Celery
from celery.schedules import crontab

from app.config import get_settings

settings = get_settings()
YC_ATS_BATCH = 150  # YC companies checked per daily run (up to 9 small API calls each)

celery_app = Celery("jobcopilot", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    timezone="Asia/Kolkata",
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    result_expires=3600,
    beat_schedule={
        # Company job boards (Greenhouse / Lever / Ashby): every 2 hours.
        "fetch-jobs": {
            "task": "fetch_jobs",
            "schedule": timedelta(minutes=settings.FETCH_INTERVAL_MINUTES),
        },
        # YC company list: once a day (IST).
        "yc-sync": {
            "task": "yc_sync",
            "schedule": crontab(hour=settings.YC_SYNC_HOUR, minute=30),
        },
        # YC companies' own Ashby / Greenhouse / Lever boards: daily batch (IST), after yc_sync.
        "yc-ats": {
            "task": "yc_ats",
            "schedule": crontab(hour=settings.YC_SYNC_HOUR, minute=50),
        },
        # Claude scoring of new fitting jobs. Does nothing unless SCORE_AUTO=true in .env.
        "score-jobs": {
            "task": "score_jobs",
            "schedule": crontab(minute=55, hour="*/2"),
        },
        # Workday / Zoho Recruit / Freshteam: slow polite runs (Cloudflare 429s, big pages).
        "fetch-slow-ats": {
            "task": "fetch_slow_ats",
            "schedule": crontab(minute=30, hour="1,7,13,19"),
        },
        # Remote job boards (Himalayas, Jobicy, Remote OK, Remotive, We Work Remotely,
        # Working Nomads, HN Who is hiring): every 6 hours at :15.
        # Remotive asks for at most 4 calls a day.
        "fetch-boards": {
            "task": "fetch_boards",
            "schedule": crontab(minute=15, hour="*/6"),
        },
        # YC jobs pages: a polite batch (oldest first) every 2 hours, at :45.
        "fetch-yc": {
            "task": "fetch_yc",
            "schedule": crontab(minute=45, hour="*/2"),
        },
    },
)


@celery_app.task(name="ping")
def ping() -> str:
    return "pong"


@celery_app.task(name="fetch_jobs", time_limit=15 * 60)
def fetch_jobs(company_id: str | None = None) -> list[dict]:
    from app.db import dispose_engine
    from app.fetching import SLOW_ATS, run_fetch

    async def _run() -> list[dict]:
        try:
            if company_id:
                results = await run_fetch(uuid.UUID(company_id))
            else:
                # YC and the slow ATS have their own polite tasks
                results = await run_fetch(skip_ats=("yc", *SLOW_ATS))
            return [r.as_dict() for r in results]
        finally:
            # Each task gets its own event loop; drop pooled connections bound to this one.
            await dispose_engine()

    return asyncio.run(_run())


@celery_app.task(name="yc_sync", time_limit=10 * 60)
def yc_sync() -> dict:
    """Refresh the list of YC companies to watch (jobs come from fetch_yc batches)."""
    from dataclasses import asdict

    from app.db import dispose_engine, get_session_factory
    from app.sources.base import make_client
    from app.yc_sync import sync_yc_companies

    async def _run() -> dict:
        try:
            async with make_client() as client, get_session_factory()() as s:
                report = await sync_yc_companies(s, client)
                await s.commit()
            return asdict(report)
        finally:
            await dispose_engine()

    return asyncio.run(_run())


@celery_app.task(name="fetch_yc", time_limit=20 * 60)
def fetch_yc() -> dict:
    """One polite batch of YC jobs pages, oldest-fetched companies first."""
    from app.db import dispose_engine
    from app.fetching import run_fetch

    async def _run() -> dict:
        try:
            results = await run_fetch(only_ats="yc", limit=settings.YC_BATCH)
            return {"ok": sum(r.ok for r in results), "failed": sum(not r.ok for r in results),
                    "rate_limited": any(r.rate_limited for r in results)}
        finally:
            await dispose_engine()

    return asyncio.run(_run())


@celery_app.task(name="fetch_boards", time_limit=15 * 60)
def fetch_boards() -> list[dict]:
    """All remote job boards, one after another."""
    from app.db import dispose_engine
    from app.fetching import run_boards

    async def _run() -> list[dict]:
        try:
            return [r.as_dict() for r in await run_boards()]
        finally:
            await dispose_engine()

    return asyncio.run(_run())


@celery_app.task(name="yc_ats", time_limit=20 * 60)
def yc_ats() -> dict:
    """Look for YC companies' own ATS boards (a batch; each company again after 30 days).
    New boards are fetched by the next fetch_jobs run."""
    from app.db import dispose_engine
    from app.yc_ats import link_yc_companies

    async def _run() -> dict:
        try:
            r = await link_yc_companies(limit=YC_ATS_BATCH)
            return {k: v for k, v in r.__dict__.items() if k != "added"}
        finally:
            await dispose_engine()

    return asyncio.run(_run())


@celery_app.task(name="fetch_slow_ats", time_limit=45 * 60)
def fetch_slow_ats() -> dict:
    """Workday, Zoho Recruit and Freshteam companies: one at a time, oldest first,
    each ATS stops at its first 429 (the rest go first next run)."""
    from app.db import dispose_engine
    from app.fetching import SLOW_ATS, run_fetch

    async def _run() -> dict:
        out = {}
        try:
            for ats in SLOW_ATS:
                results = await run_fetch(only_ats=ats)
                out[ats] = {"ok": sum(r.ok for r in results), "failed": sum(not r.ok for r in results),
                            "rate_limited": any(r.rate_limited for r in results)}
            return out
        finally:
            await dispose_engine()

    return asyncio.run(_run())


@celery_app.task(name="score_jobs", time_limit=30 * 60)
def score_jobs(limit: int | None = None, manual: bool = False) -> dict:
    """Claude scores for open fitting jobs without a current score (SCORE_DAILY_LIMIT caps it).
    The 2-hourly beat run only works when SCORE_AUTO is on; the dashboard button sets manual."""
    from dataclasses import asdict

    from app import llm
    from app.db import dispose_engine
    from app.matching import score_jobs as run

    if not manual and not settings.SCORE_AUTO:
        return {"skipped": "SCORE_AUTO is off"}

    async def _run() -> dict:
        try:
            return asdict(await run(limit=limit))
        except llm.LlmError as e:
            return {"error": str(e)}
        finally:
            llm.reset_client()  # the async client is bound to this task's event loop
            await dispose_engine()

    return asyncio.run(_run())
