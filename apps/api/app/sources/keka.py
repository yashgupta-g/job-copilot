"""Keka careers pages (public, no login): https://{slug}.keka.com/careers

Two requests per company (checked live 2026-12-19):
1. GET /careers -> small HTML that loads `/ats/documents/{org id}/careerportal/...`;
   we read the org id from it (we do not fetch that file: robots.txt disallows /ats/).
2. GET /careers/api/embedjobs/default/active/{org id} -> JSON list of every open job
   with the full HTML description (no paging, no token).
robots.txt: "Disallow: /" with "Allow: /careers/", so both calls are allowed.
Job pages (the apply link): /careers/jobdetails/{id}.
"""

from __future__ import annotations

import re

import httpx

from app.sources._board import salary, with_header
from app.sources.base import (
    FetchedJob,
    SourceError,
    clean_title,
    get_body,
    get_json,
    html_to_text,
    parse_iso,
    slim_raw,
)

SOURCE = "keka"
_ORG_ID = re.compile(rb"/ats/documents/([0-9a-fA-F-]{36})/careerportal")
JOB_TYPE = {1: "Part time", 2: "Full time"}  # from Keka's own careers script


def base_url(slug: str) -> str:
    return f"https://{slug}.keka.com/careers"


def org_id(careers_html: bytes) -> str | None:
    m = _ORG_ID.search(careers_html)
    return m.group(1).decode() if m else None


def _location(locs: list[dict]) -> str | None:
    """[{name: Bangalore, city: Bengaluru, countryName: India}, {name: Remote, ...}]
    -> 'Remote, Bengaluru, Mumbai, India'. A location named "Remote" is Keka's only remote flag."""
    places, countries = [], []
    for loc in locs or []:
        name = (loc.get("name") or "").strip()
        city = (loc.get("city") or "").strip()
        if name.lower() == "remote":
            places.insert(0, "Remote")
        elif city and city != "-":
            places.append(city)
        elif name:
            places.append(name)
        if (country := (loc.get("countryName") or "").strip()):
            countries.append(country)
    parts = list(dict.fromkeys(places + countries))
    return ", ".join(parts) or None


def parse(payload: object, company_name: str, slug: str) -> list[FetchedJob]:
    out = []
    for j in payload if isinstance(payload, list) else []:
        if not isinstance(j, dict) or not j.get("id") or not j.get("title"):
            continue
        sal = j.get("salaryRange") or {}
        out.append(
            FetchedJob(
                source=SOURCE,
                external_id=str(j["id"]),
                url=f"{base_url(slug)}/jobdetails/{j['id']}",
                title=clean_title(j["title"]),
                company_name=company_name,
                location=_location(j.get("jobLocations") or []),
                description=with_header(
                    [("Experience", (j.get("experience") or "").strip() or None),
                     ("Type", JOB_TYPE.get(j.get("jobType"))),
                     ("Team", j.get("departmentName")),
                     ("Salary", salary(sal.get("minimum"), sal.get("maximum"), sal.get("currency"))),
                     ("Skills", ", ".join(s for s in j.get("skillNames") or [] if isinstance(s, str)))],
                    html_to_text(j.get("description")),
                ),
                posted_at=parse_iso(j.get("publishedOn")),
                raw=slim_raw(j, ("description", "excerpt")),
            )
        )
    return out


async def fetch(client: httpx.AsyncClient, slug: str, company_name: str) -> list[FetchedJob]:
    html = await get_body(client, base_url(slug), ats=SOURCE, slug=slug, accept="text/html")
    oid = org_id(html)
    if not oid:
        raise SourceError(f"keka: no careers portal found for '{slug}'. Check the slug in companies.yaml.")
    url = f"{base_url(slug)}/api/embedjobs/default/active/{oid}"
    return parse(await get_json(client, url, ats=SOURCE, slug=slug), company_name, slug)
