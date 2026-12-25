"""Freshteam career sites (public, no login): https://{slug}.freshteam.com/jobs

Freshworks is shutting Freshteam down (renewals stopped June 2026; accounts close 90 days
after their subscription ends), so these boards will disappear during 2027 (Fact: Freshworks
FAQ). A gone site answers "We couldn't find" and is reported as an error.

robots.txt allows only /jobs (the JSON widget under /hire/ is disallowed, so not used):
- List: /jobs is server HTML; each job is a link /jobs/{uid}/{slug} with
  data-portal-location / data-portal-remote-location / data-portal-job-type attributes.
- Detail: /jobs/{uid}/{slug} has a JSON-LD JobPosting (full description, date posted).
Descriptions are fetched only for jobs we do not have yet, DETAILS_PER_RUN per run.
"""

from __future__ import annotations

import asyncio
import html
import json
import re
from datetime import UTC, datetime

import httpx

from app.sources._board import with_header
from app.sources.base import (
    FetchedJob,
    RateLimited,
    SourceError,
    clean_title,
    get_body,
    html_to_text,
)

SOURCE = "freshteam"
DETAILS_PER_RUN = 30
DELAY = 1.5
JOB_TYPE = {"2": "Full time", "3": "Internship"}  # 1 and 4 also appear; meaning unknown
_LINK = re.compile(r'<a\s+href="/jobs/([A-Za-z0-9_-]{8,20})/([^"]*)"([^>]*)>(.*?)</a>', re.DOTALL)
_ATTR = re.compile(r'data-portal-([a-z-]+)=("([^"]*)"|[^\s>]+)')
_TITLE = re.compile(r'class="job-title"[^>]*>(.*?)</div>', re.DOTALL)
_LD = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.DOTALL)


def base(slug: str) -> str:
    return f"https://{slug.strip().strip('/')}.freshteam.com"


def list_links(page: str) -> list[dict]:
    out: dict[str, dict] = {}
    for uid, path, attrs, inner in _LINK.findall(page):
        a = {k: (q or v).strip('"') for k, v, q in _ATTR.findall(attrs)}
        t = _TITLE.search(inner)
        title = clean_title(html.unescape(re.sub(r"<[^>]+>", " ", t.group(1)))) if t else None
        out.setdefault(uid, {"uid": uid, "path": path, "title": title,
                             "location": html.unescape(a.get("location") or "") or None,
                             "remote": a.get("remote-location") == "true",
                             "job_type": JOB_TYPE.get(a.get("job-type") or "")})
    return list(out.values())


def json_ld(page: str) -> dict | None:
    for block in _LD.findall(page):
        try:
            data = json.loads(block, strict=False)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("@type") == "JobPosting":
            return data
    return None


def _posted(value) -> datetime | None:
    m = re.match(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})", str(value or ""))
    return datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}").replace(tzinfo=UTC) if m else None


def _ld_location(ld: dict) -> str | None:
    locs = ld.get("jobLocation")
    locs = locs if isinstance(locs, list) else [locs] if locs else []
    places = []
    for loc in locs:
        addr = (loc or {}).get("address") or {}
        # Freshteam puts the city in addressRegion and the state in addressLocality
        parts = [addr.get("addressRegion"), addr.get("addressCountry")]
        places.append(", ".join(str(p).strip() for p in parts if p))
    return "; ".join(p for p in places if p) or None


def to_job(link: dict, slug: str, company: str, ld: dict | None) -> FetchedJob | None:
    ld = ld or {}
    title = link["title"] or (html.unescape(ld["title"]) if ld.get("title") else None)
    if not title:
        return None  # custom template and no detail yet: try again next run
    location = link["location"] or _ld_location(ld)
    if link["remote"] or str(ld.get("remote")).lower() == "true" or str(
            ld.get("jobLocationType", "")).upper() == "TELECOMMUTE":
        location = f"Remote, {location}" if location else "Remote"
    desc = None
    if ld.get("description"):
        desc = with_header([("Type", link["job_type"] or ld.get("employmentType"))],
                           html_to_text(ld["description"], double_escaped=True))
    return FetchedJob(
        source=SOURCE, external_id=link["uid"], url=f"{base(slug)}/jobs/{link['uid']}/{link['path']}",
        title=clean_title(title), company_name=company, location=location, description=desc,
        posted_at=_posted(ld.get("datePosted")),
        raw={k: link[k] for k in ("uid", "location", "remote", "job_type")},
    )


async def fetch(
    client: httpx.AsyncClient, slug: str, company_name: str, known: set[str] | None = None
) -> list[FetchedJob]:
    page = (await get_body(client, f"{base(slug)}/jobs", ats=SOURCE, slug=slug, accept="text/html")
            ).decode("utf-8", "replace")
    if "couldn't find" in page.lower() or "couldn&#39;t find" in page.lower():
        raise SourceError(f"freshteam: '{slug}' careers site is gone (Freshteam is shutting down)")
    jobs, fetched = [], 0
    for link in list_links(page):
        ld = None
        if link["uid"] not in (known or set()) and fetched < DETAILS_PER_RUN:
            fetched += 1
            await asyncio.sleep(DELAY)
            try:
                url = f"{base(slug)}/jobs/{link['uid']}/{link['path']}"
                ld = json_ld((await get_body(client, url, ats=SOURCE, slug=slug, accept="text/html")
                              ).decode("utf-8", "replace"))
            except RateLimited:
                fetched = DETAILS_PER_RUN
            except SourceError:
                pass
        if job := to_job(link, slug, company_name, ld):
            jobs.append(job)
    return jobs
