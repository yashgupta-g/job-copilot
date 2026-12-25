"""Ashby public Job Posting API: api.ashbyhq.com/posting-api/job-board/{slug}"""

from __future__ import annotations

import httpx

from app.sources.base import FetchedJob, clean_title, get_json, html_to_text, parse_iso, slim_raw

SOURCE = "ashby"


def _location(j: dict) -> str | None:
    locs = [j.get("location")] + [s.get("location") for s in j.get("secondaryLocations") or []]
    locs = [loc for loc in locs if loc]
    return ", ".join(dict.fromkeys(locs)) or None


def parse(payload: object, company_name: str) -> list[FetchedJob]:
    jobs = payload.get("jobs", []) if isinstance(payload, dict) else []
    out: list[FetchedJob] = []
    for j in jobs:
        if not j.get("id") or not j.get("title") or j.get("isListed") is False:
            continue
        out.append(
            FetchedJob(
                source=SOURCE,
                external_id=str(j["id"]),
                url=j.get("jobUrl"),
                title=clean_title(j["title"]),
                company_name=company_name,
                location=_location(j),
                description=(j.get("descriptionPlain") or "").strip()
                or html_to_text(j.get("descriptionHtml")),
                posted_at=parse_iso(j.get("publishedAt")),
                raw=slim_raw(j, ("descriptionHtml", "descriptionPlain")),
            )
        )
    return out


async def fetch(client: httpx.AsyncClient, slug: str, company_name: str) -> list[FetchedJob]:
    url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true"
    return parse(await get_json(client, url, ats=SOURCE, slug=slug), company_name)
