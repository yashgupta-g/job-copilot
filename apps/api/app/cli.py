"""Command line helpers.

    python -m app.cli check-data [--examples]   validate YAML files only (no DB)
    python -m app.cli load-data  [--examples]   validate + load into Postgres
    python -m app.cli fetch [--slug S] [--ats A] fetch jobs now (fast ATS, one company, or one ATS politely)
    python -m app.cli refilter                  re-tag + re-check all jobs against preferences (free)
    python -m app.cli yc-sync [--batch N]       refresh YC hiring companies, then fetch one polite batch
    python -m app.cli boards [--only a,b]       fetch remote job boards now
    python -m app.cli yc-ats [--limit N]        find YC companies' own ATS boards
    python -m app.cli score [--limit N] [--job ID] [--dry-run]  Claude fit scores (costs money)
    python -m app.cli import-contacts FILE      import LinkedIn Connections.csv (your own data export)
    python -m app.cli scan-emails               save HR emails written in open job descriptions
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from pydantic import ValidationError

from app.config import get_settings
from app.data_files import load_bundle, resume_to_facts


def _bundle(examples: bool):
    data_dir = get_settings().DATA_DIR
    try:
        return load_bundle(data_dir, examples=examples)
    except (FileNotFoundError, ValidationError, ValueError, TypeError) as e:
        print(f"Data error:\n{e}", file=sys.stderr)
        sys.exit(1)


def check_data(examples: bool) -> None:
    b = _bundle(examples)
    facts = resume_to_facts(b.resume)
    kinds: dict[str, int] = {}
    for f in facts:
        kinds[f.kind] = kinds.get(f.kind, 0) + 1
    print(f"OK  resume: {b.resume.basics.name}, {len(facts)} facts {kinds}")
    print(f"OK  preferences: titles={b.preferences.target_titles}")
    print(f"OK  answers: {len(b.answers)}")
    print(f"OK  companies: {len(b.companies)}")


async def _load(examples: bool) -> None:
    from app.db import get_engine, get_session_factory
    from app.loader import load_into_db

    b = _bundle(examples)
    async with get_session_factory()() as session:
        report = await load_into_db(session, b)
        await session.commit()
    await get_engine().dispose()
    state = "new version" if report.resume_version_new else "unchanged"
    print(
        f"Loaded: resume {state} ({report.resume_facts} facts), "
        f"{report.answers} answers, {report.companies} companies"
    )
    print(f"Preference filter: {report.jobs_pref_pass} of {report.jobs_checked} jobs match")


async def _refilter() -> None:
    from app.db import dispose_engine, get_session_factory
    from app.prefilter import refilter

    async with get_session_factory()() as session:
        report = await refilter(session)
        await session.commit()
    await dispose_engine()
    if report.checked == 0:
        print("No preferences or no jobs in the DB. Run load-data first.")
    else:
        print(f"Preference filter: {report.passed} of {report.checked} jobs match")


async def _fetch(slug: str | None, ats: str | None) -> None:
    from sqlalchemy import select

    from app import models as m
    from app.db import dispose_engine, get_session_factory
    from app.fetching import POLITE_DELAY, SLOW_ATS, run_fetch

    if slug:
        async with get_session_factory()() as s:
            q = select(m.Company.id).where(m.Company.ats_slug == slug)
            if ats:
                q = q.where(m.Company.ats == ats)
            ids = (await s.execute(q.order_by(m.Company.ats))).scalars().all()
        if not ids:
            print(f"No company with slug '{slug}'. Run load-data first?", file=sys.stderr)
            sys.exit(1)
        results = [r for cid in ids for r in await run_fetch(cid)]  # a YC row + its own board can share a slug
    elif ats:
        results = await run_fetch(only_ats=ats)  # polite (one at a time) for slow sites
    else:
        results = await run_fetch(skip_ats=tuple(POLITE_DELAY))
        print(f"(skipped {', '.join(['yc', *SLOW_ATS])}: use --ats NAME for their polite runs)")
    await dispose_engine()
    if not results:
        print("No watched companies. Add some to data/companies.yaml and run load-data.")
    for r in results:
        if r.ok and r.report:
            rep = r.report
            print(
                f"OK    {r.company:<24} {r.ats:<10} fetched={rep.fetched:<4} new={rep.new:<4} "
                f"updated={rep.updated:<4} merged={rep.merged:<3} closed={rep.closed}"
            )
        else:
            print(f"FAIL  {r.company:<24} {r.ats:<10} {r.error}")


async def _yc_sync(batch: int) -> None:
    from app.db import dispose_engine, get_session_factory
    from app.fetching import run_fetch
    from app.sources.base import SourceError, make_client
    from app.yc_sync import sync_yc_companies

    try:
        async with make_client() as client, get_session_factory()() as s:
            r = await sync_yc_companies(s, client)
            await s.commit()
    except SourceError as e:
        print(f"YC sync failed, nothing changed: {e}", file=sys.stderr)
        sys.exit(1)
    print(
        f"YC companies: {r.listed} hiring, {r.kept} India/Remote, {r.skipped_known} already in "
        f"companies.yaml, {r.added} new, {r.unwatched} un-watched"
    )
    results = await run_fetch(only_ats="yc", limit=batch)
    await dispose_engine()
    ok = [x for x in results if x.ok and x.report]
    print(
        f"YC jobs: {len(ok)} companies OK, {len(results) - len(ok)} failed, "
        f"{sum(x.report.fetched for x in ok)} postings, {sum(x.report.new for x in ok)} new"
    )
    for x in results:
        if not x.ok:
            print(f"FAIL  {x.company:<28} {x.error}")
    if any(x.rate_limited for x in results):
        print("Stopped at YC rate limit. The rest is fetched by the 2-hourly batches.")


async def _yc_ats(limit: int | None) -> None:
    from app.db import dispose_engine
    from app.fetching import run_fetch
    from app.yc_ats import link_yc_companies

    r = await link_yc_companies(limit)
    print(
        f"YC -> ATS: checked {r.checked}, new boards {r.found}, already watched {r.already}, "
        f"no board {r.no_board}, no YC jobs to compare {r.no_yc_jobs}, errors {r.errors}"
    )
    for cid, label in r.added:
        res = (await run_fetch(cid))[0]
        rep = res.report
        print(f"  + {label:<44} " + (f"jobs {rep.fetched}, new {rep.new}, merged {rep.merged}"
                                     if rep else f"fetch failed: {res.error}"))
    await dispose_engine()


async def _score(limit: int | None, job: str | None, dry_run: bool) -> None:
    import uuid as _uuid

    from sqlalchemy import select

    from app import llm
    from app import models as m
    from app.db import dispose_engine, get_session_factory
    from app.matching import build_user, load_context, score_jobs

    if dry_run:  # no API call: show what one request looks like
        async with get_session_factory()() as s:
            ctx = await load_context(s)
            q = select(m.Job).where(m.Job.is_open.is_(True), m.Job.pref_pass.is_(True))
            if job:
                q = select(m.Job).where(m.Job.id == _uuid.UUID(job))
            from sqlalchemy.orm import selectinload
            j = (await s.execute(q.options(selectinload(m.Job.sources)).limit(1))).scalar_one_or_none()
            user = build_user(j) if j else "(no job)"
        await dispose_engine()
        print(f"System prompt (cached): {len(ctx.system):,} chars, {len(ctx.fact_keys)} facts")
        print(f"Job prompt example: {len(user):,} chars\n")
        print(ctx.system[:1500] + "\n...\n")
        print(user[:1200])
        return
    try:
        r = await score_jobs(limit=limit, job_ids=[_uuid.UUID(job)] if job else None)
    except llm.LlmError as e:
        print(f"Scoring not started: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        await dispose_engine()
    print(f"Scored {r.scored}, failed {r.failed}, waiting for a later day {r.left_for_later}, "
          f"cost about ${r.cost_usd:.4f}")
    if r.stopped:
        print(f"Stopped early: {r.stopped}")
    for e in r.errors:
        print(f"FAIL  {e}")


async def _boards(only: str | None) -> None:
    from app.db import dispose_engine
    from app.fetching import run_boards
    from app.sources import BOARDS

    keys = [k.strip() for k in (only or "").split(",") if k.strip()]
    bad = [k for k in keys if k not in BOARDS]
    if bad:
        print(f"Unknown board(s): {', '.join(bad)}. Known: {', '.join(BOARDS)}", file=sys.stderr)
        sys.exit(2)
    results = await run_boards(keys or None)
    await dispose_engine()
    for r in results:
        if r.report:
            x = r.report
            print(f"OK    {r.board:<10} fetched {x.fetched:>4}  new {x.new:>4}  updated {x.updated:>4}  "
                  f"merged {x.merged:>3}  closed {x.closed:>3}")
        else:
            print(f"FAIL  {r.board:<10} {r.error}")


async def _import_contacts(file: str) -> None:
    from pathlib import Path

    from app.contacts import import_linkedin_csv
    from app.db import dispose_engine, get_session_factory

    text = Path(file).read_text(encoding="utf-8-sig", errors="replace")
    async with get_session_factory()() as s:
        try:
            r = await import_linkedin_csv(s, text)
        except ValueError as e:
            print(e, file=sys.stderr)
            sys.exit(1)
        await s.commit()
    await dispose_engine()
    print(f"Connections: {r.rows} rows, {r.new} new, {r.updated} updated, {r.skipped} skipped (no details)")


async def _scan_emails() -> None:
    from app.contacts import scan_job_emails
    from app.db import dispose_engine, get_session_factory

    async with get_session_factory()() as s:
        new = await scan_job_emails(s)
        await s.commit()
    await dispose_engine()
    print(f"HR emails from job posts: {new} new contacts")


def main() -> None:
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("check-data", "load-data"):
        s = sub.add_parser(name)
        s.add_argument("--examples", action="store_true", help="use data/*.example.yaml")
    f = sub.add_parser("fetch")
    f.add_argument("--slug", help="fetch only the company with this ATS slug")
    f.add_argument("--ats", help="only this ATS, e.g. workday (one company at a time if it is a slow site)")
    sub.add_parser("refilter")
    y = sub.add_parser("yc-sync")
    y.add_argument("--batch", type=int, default=get_settings().YC_BATCH, help="YC companies to fetch now")
    sc = sub.add_parser("score", help="Claude fit scores for open fitting jobs (spends API credit)")
    sc.add_argument("--limit", type=int, help="most jobs to score now (daily limit still applies)")
    sc.add_argument("--job", help="score this one job id")
    sc.add_argument("--dry-run", action="store_true", help="print the prompts, call nothing")
    ya = sub.add_parser("yc-ats", help="find YC companies' own Ashby / Greenhouse / Lever boards")
    ya.add_argument("--limit", type=int, help="YC companies to check now (default: all due)")
    b = sub.add_parser("boards", help="fetch remote job boards now")
    b.add_argument("--only", help="comma list, e.g. himalayas,remoteok")
    ic = sub.add_parser("import-contacts", help="import LinkedIn Connections.csv")
    ic.add_argument("file")
    sub.add_parser("scan-emails", help="save HR emails found in open job descriptions")
    args = p.parse_args()

    if args.cmd == "check-data":
        check_data(args.examples)
    elif args.cmd == "load-data":
        asyncio.run(_load(args.examples))
    elif args.cmd == "refilter":
        asyncio.run(_refilter())
    elif args.cmd == "boards":
        asyncio.run(_boards(args.only))
    elif args.cmd == "import-contacts":
        asyncio.run(_import_contacts(args.file))
    elif args.cmd == "scan-emails":
        asyncio.run(_scan_emails())
    elif args.cmd == "score":
        asyncio.run(_score(args.limit, args.job, args.dry_run))
    elif args.cmd == "yc-ats":
        asyncio.run(_yc_ats(args.limit))
    elif args.cmd == "yc-sync":
        asyncio.run(_yc_sync(args.batch))
    else:
        asyncio.run(_fetch(args.slug, args.ats))


if __name__ == "__main__":
    main()
