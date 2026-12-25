"""Workday career sites (public, no login): https://{tenant}.wd{N}.myworkdayjobs.com/{site}

companies.yaml slug = "<host>/<site>", e.g. "nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite".
The career page itself calls a JSON API, which we call the same way:
- list:   POST https://{host}/wday/cxs/{tenant}/{site}/jobs
          {"appliedFacets": {...}, "limit": 20, "offset": N, "searchText": ""}
- detail: GET  https://{host}/wday/cxs/{tenant}/{site}{externalPath}  (full description, date)
Only jobs in India: the first list call returns the filters ("facets"); we pick the
country filter value named "India" and page through those jobs only.

Big companies list hundreds of India jobs and each description is one more request, so
a run reads the whole list (to know what closed) but fetches descriptions only for jobs
we do not have yet (`known`), at most DETAILS_PER_RUN; the rest come next run.
Cloudflare in front of Workday answers 429 to bursts (seen 2026-12-19), so requests go
DELAY apart and fetching.py runs Workday companies one at a time, stopping at a 429.
"""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime, timedelta

import httpx

from app.sources.base import (
    FetchedJob,
    RateLimited,
    SourceError,
    clean_title,
    get_json,
    html_to_text,
)

SOURCE = "workday"
PAGE = 20  # Workday answers 400 to bigger pages
MAX_JOBS = 400
DETAILS_PER_RUN = 25
DELAY = 2.0  # Workday sits behind Cloudflare, which answers 429 to quick bursts
# Workday's id for India, the same on Adobe, Target, Red Hat and Salesforce (checked
# 2026-12-19). Some sites give the filter a meaningless name (Red Hat: "a").
INDIA_ID = "c4f78be1a8f14da0ab49ce1162348a5e"
_N_LOCATIONS = re.compile(r"^\d+ locations?$", re.IGNORECASE)
_POSTED = re.compile(r"posted (today|yesterday|(\d+) days? ago)", re.IGNORECASE)


def split_slug(slug: str) -> tuple[str, str, str]:
    """'nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite' -> (host, tenant, site)."""
    host, _, site = slug.strip().strip("/").partition("/")
    site = site.strip("/").removeprefix("en-US/")
    if not host.endswith(".myworkdayjobs.com") or not site:
        raise SourceError(f"workday: slug '{slug}' must look like '<tenant>.wd5.myworkdayjobs.com/<site>'")
    return host, host.split(".")[0], site


def _walk(facets) -> list[dict]:
    """Facets can nest (locationMainGroup -> locationCountry); flatten them."""
    out = []
    for f in facets or []:
        if not isinstance(f, dict):
            continue
        out.append(f)
        out.extend(_walk([v for v in f.get("values") or [] if isinstance(v, dict) and v.get("values")]))
    return out


_INDIA_SITE = re.compile(r"(^india\b|\bindia$)", re.IGNORECASE)  # "India, Pune" / "Pune, India"


def india_filter(facets) -> dict[str, list[str]] | None:
    """The filter for jobs in India, read from the list response. Names differ per site:
    a country filter ("locationCountry") or a location level ("locationHierarchy1") with a
    value "India"; else the sites named "India, <city>". Returns {} when the site has
    location filters but none in India (no India jobs), None when it has no location filter."""
    flat = [f for f in _walk(facets) if f.get("facetParameter")]
    for f in flat:
        if any(isinstance(v, dict) and v.get("id") == INDIA_ID for v in f.get("values") or []):
            return {f["facetParameter"]: [INDIA_ID]}
    loc_facets = [f for f in flat if re.search("country|location", f["facetParameter"], re.IGNORECASE)]

    def values(f: dict) -> list[dict]:
        return [v for v in f.get("values") or [] if isinstance(v, dict) and v.get("id")]

    exact = [(f["facetParameter"], v["id"]) for f in loc_facets for v in values(f)
             if (v.get("descriptor") or "").strip().lower() == "india"]
    if exact:  # prefer a real country filter when there are several
        exact.sort(key=lambda x: "country" not in x[0].lower())
        return {exact[0][0]: [exact[0][1]]}
    for f in loc_facets:
        ids = [v["id"] for v in values(f) if _INDIA_SITE.search((v.get("descriptor") or "").strip())]
        if ids:
            return {f["facetParameter"]: ids}
    return {} if loc_facets else None


def _place(text: str | None) -> str | None:
    """'India, Bengaluru' -> 'Bengaluru, India' (city first, like other sources)."""
    text = (text or "").strip()
    if not text or _N_LOCATIONS.match(text):
        return None
    m = re.match(r"^india\s*[,-]\s*(.+)$", text, re.IGNORECASE)
    return f"{m.group(1).strip()}, India" if m else text


def _posted(value: str | None, now: datetime) -> datetime | None:
    """'Posted Today' / 'Posted 3 Days Ago'. '30+ Days Ago' is too vague: None."""
    m = _POSTED.search(value or "")
    if not m:
        return None
    word = m.group(1).lower()
    days = 0 if word == "today" else 1 if word == "yesterday" else int(m.group(2))
    return (now - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)


def from_list(p: dict, host: str, site: str, company: str, now: datetime) -> FetchedJob:
    """Location is None for "5 Locations" (ingest then keeps the full list from the detail)."""
    path = p["externalPath"]
    return FetchedJob(
        source=SOURCE, external_id=path, url=f"https://{host}/{site}{path}",
        title=clean_title(p["title"]), company_name=company, location=_place(p.get("locationsText")),
        description=None,  # filled from the detail call (ingest keeps an existing one)
        posted_at=_posted(p.get("postedOn"), now),
        raw={k: p.get(k) for k in ("externalPath", "locationsText", "postedOn", "bulletFields")},
    )


def with_detail(job: FetchedJob, detail: dict) -> FetchedJob:
    info = detail.get("jobPostingInfo") if isinstance(detail, dict) else None
    if not isinstance(info, dict):
        return job
    places = [_place(info.get("location"))] + [_place(x) for x in info.get("additionalLocations") or []]
    places = [p for p in dict.fromkeys(places) if p]
    head = "\n".join(f"{k}: {v}" for k, v in (("Type", info.get("timeType")), ("Req", info.get("jobReqId"))) if v)
    body = html_to_text(info.get("jobDescription"))
    start = info.get("startDate")
    try:
        posted = datetime.fromisoformat(start).replace(tzinfo=UTC) if start else None
    except ValueError:
        posted = None
    job.location = "; ".join(places) or job.location
    job.description = "\n\n".join(x for x in (head, body) if x) or None
    job.posted_at = posted or job.posted_at
    if info.get("externalUrl"):
        job.url = info["externalUrl"]
    return job


async def fetch(
    client: httpx.AsyncClient, slug: str, company_name: str, known: set[str] | None = None
) -> list[FetchedJob]:
    host, tenant, site = split_slug(slug)
    api = f"https://{host}/wday/cxs/{tenant}/{site}"
    headers = {"Accept": "application/json", "Content-Type": "application/json"}

    async def page(facets: dict, offset: int) -> dict:
        body = {"appliedFacets": facets, "limit": PAGE, "offset": offset, "searchText": ""}
        data = await get_json(client, f"{api}/jobs", ats=SOURCE, slug=slug, method="POST",
                              json_body=body, headers=headers)
        return data if isinstance(data, dict) else {}

    first = await page({}, 0)
    facets = india_filter(first.get("facets"))
    if facets == {}:
        return []  # this site has no jobs in India
    in_india = facets is not None
    data = await page(facets, 0) if in_india else first
    total = min(int(data.get("total") or 0), MAX_JOBS)
    postings = list(data.get("jobPostings") or [])
    offset = PAGE
    while offset < total:
        await asyncio.sleep(DELAY)
        batch = (await page(facets or {}, offset)).get("jobPostings") or []
        if not batch:
            break
        postings.extend(batch)
        offset += PAGE

    now = datetime.now(UTC)
    jobs: dict[str, FetchedJob] = {}
    for p in postings:
        if isinstance(p, dict) and p.get("externalPath") and p.get("title"):
            jobs.setdefault(p["externalPath"], from_list(p, host, site, company_name, now))

    new = [j for j in jobs.values() if j.external_id not in (known or set())]
    for job in new[:DETAILS_PER_RUN]:
        await asyncio.sleep(DELAY)
        try:
            detail = await get_json(client, f"{api}{job.external_id}", ats=SOURCE, slug=slug)
        except RateLimited:
            break  # the list is complete; descriptions come next run
        except SourceError:
            continue
        with_detail(job, detail)
    for job in new:
        if job.location is None and in_india:
            job.location = "India"  # "5 Locations" and no detail yet: at least one is in India
    return list(jobs.values())
