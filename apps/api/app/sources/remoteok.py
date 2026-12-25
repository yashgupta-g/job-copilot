"""Remote OK public feed: https://remoteok.com/api (no key, ~100 newest remote jobs).

Terms (first item of the feed): link back to the Remote OK job URL and name Remote OK
as the source. The dashboard shows the source badge and links to that URL.
"""

from __future__ import annotations

import httpx

from app.sources._board import fix_mojibake, remote_location, salary, text, with_header
from app.sources.base import FetchedJob, get_json, html_to_text, parse_iso, slim_raw

SOURCE = "remoteok"
URL = "https://remoteok.com/api"


def parse(payload: list) -> list[FetchedJob]:
    jobs = []
    for j in payload:
        if not isinstance(j, dict) or not j.get("id") or not j.get("position"):
            continue  # first item is the legal notice
        tags = ", ".join(t for t in j.get("tags") or [] if isinstance(t, str))
        jobs.append(
            FetchedJob(
                source=SOURCE,
                external_id=str(j["id"]),
                url=j.get("url") or j.get("apply_url"),
                title=text(j["position"]),
                company_name=text(j.get("company")) or "Unknown",
                location=remote_location(j.get("location")),
                description=with_header(
                    [("Salary", salary(j.get("salary_min"), j.get("salary_max"), "USD", "yearly")),
                     ("Tags", tags)],
                    html_to_text(fix_mojibake(j.get("description"))),
                ),
                posted_at=parse_iso(j.get("date")),
                raw=slim_raw(j, ("description", "company_logo", "logo")),
            )
        )
    return jobs


async def fetch(client: httpx.AsyncClient) -> list[FetchedJob]:
    payload = await get_json(client, URL, ats=SOURCE, slug="feed")
    return parse(payload if isinstance(payload, list) else [])
