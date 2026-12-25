"""Remotive public API: https://remotive.com/api/remote-jobs (no key).

Terms (legal notice in the response): link back to the Remotive job URL and name
Remotive as the source; jobs are delayed 24 h; call at most 4 times a day.
"""

from __future__ import annotations

import httpx

from app.sources._board import remote_location, text, with_header
from app.sources.base import FetchedJob, get_json, html_to_text, parse_iso, slim_raw

SOURCE = "remotive"
URL = "https://remotive.com/api/remote-jobs"


def parse(payload: dict) -> list[FetchedJob]:
    jobs = []
    for j in payload.get("jobs") or []:
        if not j.get("id") or not j.get("title"):
            continue
        jobs.append(
            FetchedJob(
                source=SOURCE,
                external_id=str(j["id"]),
                url=j.get("url"),
                title=text(j["title"]),
                company_name=text(j.get("company_name")) or "Unknown",
                location=remote_location(j.get("candidate_required_location")),
                description=with_header(
                    [("Salary", j.get("salary") or None), ("Category", j.get("category"))],
                    html_to_text(j.get("description")),
                ),
                posted_at=parse_iso(j.get("publication_date")),
                raw=slim_raw(j, ("description", "company_logo", "company_logo_url")),
            )
        )
    return jobs


async def fetch(client: httpx.AsyncClient) -> list[FetchedJob]:
    payload = await get_json(client, URL, ats=SOURCE, slug="feed")
    return parse(payload if isinstance(payload, dict) else {})
