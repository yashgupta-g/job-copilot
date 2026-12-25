"""Greenhouse public Job Board API: boards-api.greenhouse.io/v1/boards/{slug}/jobs"""

from __future__ import annotations

import re

import httpx

from app.sources.base import FetchedJob, clean_title, get_json, html_to_text, parse_iso, slim_raw

SOURCE = "greenhouse"


_NO_PLACE = re.compile(r"^(hybrid|remote|on[- ]?site|in[- ]?office|office|flexible)?$")


def _location(j: dict) -> str | None:
    """location.name, plus office names when the name has no place (e.g. just "Hybrid")."""
    name = ((j.get("location") or {}).get("name") or "").strip()
    offices = [o["name"].strip() for o in j.get("offices") or [] if (o.get("name") or "").strip()]
    if offices and _NO_PLACE.match(name.lower()):
        return ", ".join(dict.fromkeys([*([name] if name else []), *offices]))
    return name or None


def parse(payload: object, company_name: str) -> list[FetchedJob]:
    jobs = payload.get("jobs", []) if isinstance(payload, dict) else []
    out: list[FetchedJob] = []
    for j in jobs:
        if not j.get("id") or not j.get("title"):
            continue
        out.append(
            FetchedJob(
                source=SOURCE,
                external_id=str(j["id"]),
                url=j.get("absolute_url"),
                title=clean_title(j["title"]),
                company_name=company_name,  # our name from companies.yaml, like lever / ashby
                location=_location(j),
                description=html_to_text(j.get("content"), double_escaped=True),
                posted_at=parse_iso(j.get("first_published") or j.get("updated_at")),
                raw=slim_raw(j, ("content",)),
            )
        )
    return out


async def fetch(client: httpx.AsyncClient, slug: str, company_name: str) -> list[FetchedJob]:
    url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
    return parse(await get_json(client, url, ats=SOURCE, slug=slug), company_name)
