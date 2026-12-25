"""Himalayas public Remote Jobs API: https://himalayas.app/jobs/api/search (no key).

We search jobs open to India (`country=IN`, which also includes worldwide roles),
newest first, for a few broad keywords, and skip AI-training gig work.
Terms (himalayas.app/api): Apply must use `applicationLink` unchanged, show
Himalayas as the source, don't pass jobs on to other boards, drop expired jobs.
Without a key the rate limit is lower (not published), so requests go 2 s apart
and a 429 ends the run with what we have.
"""

from __future__ import annotations

import asyncio
from urllib.parse import urlencode

import httpx

from app.sources._board import epoch, remote_location, salary, text, with_header
from app.sources.base import FetchedJob, RateLimited, get_json, html_to_text, slim_raw

SOURCE = "himalayas"
URL = "https://himalayas.app/jobs/api/search"
QUERIES = ("engineer", "developer")
MAX_PAGES = 10  # per query, 20 jobs a page
DELAY = 2.0


def _location(restrictions) -> str:
    places = [text(p) for p in restrictions or [] if isinstance(p, str)]
    return remote_location(", ".join(places) if places else "Worldwide")


def parse(payload: dict) -> list[FetchedJob]:
    jobs = []
    for j in payload.get("jobs") or []:
        guid = j.get("guid") or j.get("applicationLink")
        if not guid or not j.get("title"):
            continue
        jobs.append(
            FetchedJob(
                source=SOURCE,
                external_id=guid,
                url=j.get("applicationLink") or guid,
                title=text(j["title"]),
                company_name=text(j.get("companyName")) or "Unknown",
                location=_location(j.get("locationRestrictions")),
                description=with_header(
                    [("Level", ", ".join(j.get("seniority") or [])),
                     ("Type", j.get("employmentType")),
                     ("Salary", salary(j.get("minSalary"), j.get("maxSalary"),
                                       j.get("currency"), j.get("salaryPeriod")))],
                    html_to_text(j.get("description")),
                ),
                posted_at=epoch(j.get("pubDate")),
                raw=slim_raw(j, ("description", "excerpt", "companyLogo")),
            )
        )
    return jobs


async def fetch(client: httpx.AsyncClient) -> list[FetchedJob]:
    seen: dict[str, FetchedJob] = {}
    first = True
    for q in QUERIES:
        for page in range(1, MAX_PAGES + 1):
            if not first:
                await asyncio.sleep(DELAY)
            first = False
            params = urlencode(
                {"q": q, "country": "IN", "ai_training": "hide", "sort": "recent", "page": page}
            )
            try:
                payload = await get_json(client, f"{URL}?{params}", ats=SOURCE, slug=f"q={q}")
            except RateLimited:
                if seen:
                    return list(seen.values())  # keep what we got; next run continues
                raise
            batch = parse(payload) if isinstance(payload, dict) else []
            if not batch:
                break
            for job in batch:
                seen.setdefault(job.external_id, job)
    return list(seen.values())
