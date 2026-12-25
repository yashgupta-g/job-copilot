"""Zoho Recruit career sites (public, no login): https://{sub}.zohorecruit.{in|com}/jobs/Careers

companies.yaml slug = the host, e.g. "keyvalue.zohorecruit.in" (a bare "keyvalue" means .in).
Checked live 2026-12-19:
- List: the Careers page (1-2 MB of HTML) holds every open job as entity-escaped JSON in
  <input type="hidden" id="jobs" value="[...]">. The description there is cut to 150 chars.
- Detail: /jobs/Careers/{id}/{title-slug}?source=CareerSite holds the full job in
  `var jobs = JSON.parse('[...]')` (JS-escaped). It is also the apply page.
- robots.txt allows /jobs and /careers only; that is all we call.
- An unknown sub-domain still answers 200 ("Page does not exist"): no jobs input = error.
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

SOURCE = "zoho_recruit"
DETAILS_PER_RUN = 30
DELAY = 1.5
_LIST = re.compile(rb'value="(\[[^"]*\])"\s+id="jobs"|id="jobs"[^>]*?value="(\[[^"]*\])"')
_DETAIL = re.compile(rb"var jobs = JSON\.parse\('(.*?)'\);", re.DOTALL)
_JS_ESC = re.compile(r"\\(x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|.)", re.DOTALL)
_JS_CHARS = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f"}


def host(slug: str) -> str:
    slug = slug.strip().strip("/").removeprefix("https://")
    return slug if "." in slug else f"{slug}.zohorecruit.in"


def _js_unescape(s: str) -> str:
    def rep(m: re.Match) -> str:
        e = m.group(1)
        if e[0] in "xu" and len(e) > 1:
            return chr(int(e[1:], 16))
        return _JS_CHARS.get(e, e)
    return _JS_ESC.sub(rep, s)


def list_jobs(page: bytes) -> list[dict] | None:
    """Jobs from the Careers page, or None if the page has no jobs list (wrong sub-domain)."""
    m = _LIST.search(page)
    if not m:
        return None
    raw = (m.group(1) or m.group(2)).decode("utf-8", "replace")
    try:
        data = json.loads(html.unescape(raw))
    except ValueError:
        return None
    return [j for j in data if isinstance(j, dict)] if isinstance(data, list) else None


def detail_job(page: bytes) -> dict | None:
    m = _DETAIL.search(page)
    if not m:
        return None
    try:
        data = json.loads(_js_unescape(m.group(1).decode("utf-8", "replace")), strict=False)
    except ValueError:
        return None
    return data[0] if isinstance(data, list) and data and isinstance(data[0], dict) else None


def _location(j: dict) -> str | None:
    parts = [str(j.get(k)).strip() for k in ("City", "State", "Country") if j.get(k)]
    if j.get("Remote_Job") is True:
        parts.insert(0, "Remote")
    return ", ".join(dict.fromkeys(parts)) or None


def _date(value) -> datetime | None:
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def job_url(h: str, j: dict) -> str:
    title = j.get("Posting_Title") or j.get("Job_Opening_Name") or "job"
    path = re.sub(r"[^A-Za-z0-9]+", "-", str(title)).strip("-") or "job"
    return f"https://{h}/jobs/Careers/{j['id']}/{path}?source=CareerSite"


def to_job(j: dict, h: str, company: str, detail: dict | None = None) -> FetchedJob:
    d = {**j, **(detail or {})}
    desc = None
    if detail:  # list descriptions are cut short; only the detail has the full text
        desc = with_header(
            [("Experience", d.get("Work_Experience")), ("Type", d.get("Job_Type")),
             ("Industry", d.get("Industry"))],
            html_to_text(d.get("Job_Description")),
        )
    return FetchedJob(
        source=SOURCE, external_id=str(j["id"]), url=job_url(h, d),
        title=clean_title(str(d.get("Posting_Title") or d.get("Job_Opening_Name"))),
        company_name=company, location=_location(d), description=desc,
        posted_at=_date(d.get("Date_Opened")),
        raw={k: v for k, v in j.items() if k != "Job_Description"},
    )


async def fetch(
    client: httpx.AsyncClient, slug: str, company_name: str, known: set[str] | None = None
) -> list[FetchedJob]:
    h = host(slug)
    page = await get_body(client, f"https://{h}/jobs/Careers", ats=SOURCE, slug=slug, accept="text/html")
    items = list_jobs(page)
    if items is None:
        raise SourceError(f"zoho_recruit: no careers page at '{h}'. Check the slug in companies.yaml.")
    items = [j for j in items if j.get("id") and (j.get("Posting_Title") or j.get("Job_Opening_Name"))
             and j.get("Publish", True) is not False]

    jobs, fetched = [], 0
    for j in items:
        detail = None
        if str(j["id"]) not in (known or set()) and fetched < DETAILS_PER_RUN:
            fetched += 1
            await asyncio.sleep(DELAY)
            try:
                detail = detail_job(await get_body(client, job_url(h, j), ats=SOURCE, slug=slug,
                                                   accept="text/html"))
            except RateLimited:
                fetched = DETAILS_PER_RUN  # stop details; the list is still complete
            except SourceError:
                pass
        jobs.append(to_job(j, h, company_name, detail))
    return jobs
