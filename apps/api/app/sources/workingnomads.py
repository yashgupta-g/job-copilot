"""Working Nomads public feed (no key): www.workingnomads.com/api/exposed_jobs/

Their site footer links this URL as "API"; robots.txt allows everything. One request
returns the newest remote jobs (about 40, all categories). Each job links to its
Working Nomads page, which credits them and forwards to the employer.
"""

from __future__ import annotations

import re

import httpx

from app.sources._board import remote_location, text, with_header
from app.sources.base import FetchedJob, get_json, html_to_text, parse_iso

SOURCE = "workingnomads"
URL = "https://www.workingnomads.com/api/exposed_jobs/"
_ID = re.compile(r"/job/go/(\d+)")


def parse(payload: object) -> list[FetchedJob]:
    jobs = []
    for j in payload if isinstance(payload, list) else []:
        if not isinstance(j, dict) or not j.get("url") or not j.get("title"):
            continue
        m = _ID.search(j["url"])
        jobs.append(
            FetchedJob(
                source=SOURCE,
                external_id=m.group(1) if m else j["url"],
                url=j["url"],
                title=text(j["title"]),
                company_name=text(j.get("company_name")) or "Unknown",
                location=remote_location(j.get("location")),
                description=with_header(
                    [("Category", j.get("category_name")), ("Tags", j.get("tags"))],
                    html_to_text(j.get("description")),
                ),
                posted_at=parse_iso(j.get("pub_date")),
                raw={k: j.get(k) for k in ("url", "category_name", "tags", "location", "pub_date")},
            )
        )
    return jobs


async def fetch(client: httpx.AsyncClient) -> list[FetchedJob]:
    return parse(await get_json(client, URL, ats=SOURCE, slug="feed"))
