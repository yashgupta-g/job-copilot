"""Jobicy public Jobs API: https://jobicy.com/api/jobs (no key).

We ask only for jobs open to India (`geo=india`). Jobicy returns those with regions
like "APAC", so the location says "(open to India)" to keep the India tag right.
Terms: credit Jobicy with a link and send Apply to the original job URL. Limit is
30 requests/s; a few passes a day are enough.
"""

from __future__ import annotations

import httpx

from app.sources._board import salary, text, with_header
from app.sources.base import FetchedJob, get_json, html_to_text, parse_iso, slim_raw

SOURCE = "jobicy"
URL = "https://jobicy.com/api/jobs"
MAX_PAGES = 5


def _location(geo: str | None) -> str:
    geo = text(geo).replace(" ,", ",")
    if not geo:
        return "Remote - India"
    return f"Remote - {geo}" if "india" in geo.lower() else f"Remote - {geo} (open to India)"


def parse(payload: dict) -> list[FetchedJob]:
    jobs = []
    for j in payload.get("jobs") or []:
        if not j.get("id") or not j.get("jobTitle"):
            continue
        jobs.append(
            FetchedJob(
                source=SOURCE,
                external_id=str(j["id"]),
                url=j.get("url"),
                title=text(j["jobTitle"]),
                company_name=text(j.get("companyName")) or "Unknown",
                location=_location(j.get("jobGeo")),
                description=with_header(
                    [("Level", j.get("jobLevel")),
                     ("Type", ", ".join(j.get("jobType") or [])),
                     ("Salary", salary(j.get("salaryMin"), j.get("salaryMax"),
                                       j.get("salaryCurrency"), j.get("salaryPeriod")))],
                    html_to_text(j.get("jobDescription")),
                ),
                posted_at=parse_iso(j.get("pubDate")),
                raw=slim_raw(j, ("jobDescription", "jobExcerpt", "companyLogo")),
            )
        )
    return jobs


async def fetch(client: httpx.AsyncClient) -> list[FetchedJob]:
    out: list[FetchedJob] = []
    cursor = None
    for _ in range(MAX_PAGES):
        params = "count=100&geo=india" + (f"&cursor={cursor}" if cursor else "")
        payload = await get_json(client, f"{URL}?{params}", ats=SOURCE, slug="geo=india")
        if not isinstance(payload, dict):
            break
        out.extend(parse(payload))
        cursor = payload.get("nextCursor")
        if not payload.get("hasMore") or not cursor:
            break
    return out
