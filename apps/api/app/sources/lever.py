"""Lever public Postings API: api.lever.co/v0/postings/{slug}?mode=json"""

from __future__ import annotations

import httpx

from app.sources.base import (
    FetchedJob,
    SourceError,
    clean_title,
    get_json,
    html_to_text,
    parse_epoch_ms,
    slim_raw,
)

SOURCE = "lever"
_BIG = ("description", "descriptionPlain", "descriptionBody", "descriptionBodyPlain", "lists",
        "additional", "additionalPlain", "opening", "openingPlain")


def _description(j: dict) -> str | None:
    parts: list[str] = []
    if j.get("descriptionPlain"):
        parts.append(j["descriptionPlain"].strip())
    for lst in j.get("lists") or []:
        heading = (lst.get("text") or "").strip()
        body = html_to_text(lst.get("content"))
        if heading or body:
            parts.append("\n".join(p for p in (heading, body) if p))
    if j.get("additionalPlain"):
        parts.append(j["additionalPlain"].strip())
    return "\n\n".join(parts) or None


def _location(j: dict) -> str | None:
    cats = j.get("categories") or {}
    locs = cats.get("allLocations") or ([cats["location"]] if cats.get("location") else [])
    return ", ".join(locs) or None


def parse(payload: object, company_name: str) -> list[FetchedJob]:
    items = payload if isinstance(payload, list) else []
    out: list[FetchedJob] = []
    for j in items:
        if not j.get("id") or not j.get("text"):
            continue
        out.append(
            FetchedJob(
                source=SOURCE,
                external_id=str(j["id"]),
                url=j.get("hostedUrl"),
                title=clean_title(j["text"]),
                company_name=company_name,
                location=_location(j),
                description=_description(j),
                posted_at=parse_epoch_ms(j.get("createdAt")),
                raw=slim_raw(j, _BIG),
            )
        )
    return out


async def fetch(client: httpx.AsyncClient, slug: str, company_name: str) -> list[FetchedJob]:
    url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
    payload = await get_json(client, url, ats=SOURCE, slug=slug)
    if isinstance(payload, dict) and payload.get("ok") is False:
        raise SourceError(f"lever: {payload.get('error', 'error')} for slug '{slug}'")
    return parse(payload, company_name)
