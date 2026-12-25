"""YC company jobs page: www.ycombinator.com/companies/{slug}/jobs

The page is public (allowed by YC robots.txt) and embeds its data as JSON in a
`data-page` attribute. `props.jobPostings` has title, location, role, salary,
minimum experience and visa rules. The full job description is only on each job's
own page, so we build a short description from these fields (one request per company).
"""

from __future__ import annotations

import html
import json
import re

import httpx

from app.classify import location_kind
from app.sources.base import FetchedJob, RateLimited, SourceError, clean_title

SOURCE = "yc"
BASE = "https://www.ycombinator.com"
_DATA_PAGE = re.compile(r'data-page="([^"]*)"')


def _description(j: dict) -> str | None:
    # YC shows "US citizen/visa only" even on India-based jobs (seen on real pages), so the
    # visa line is kept only for jobs outside India, where it is a real blocker.
    in_india = location_kind(j.get("location")) in ("india", "remote_india")
    role = " ".join(x for x in (j.get("prettyRole"), f"({j['type']})" if j.get("type") else None) if x)
    lines = [
        ("Role", role),
        ("Experience", j.get("minExperience")),
        ("Salary", j.get("salaryRange")),
        ("Equity", j.get("equityRange")),
        ("Visa", None if in_india else j.get("visa")),
        ("Skills", ", ".join(s for s in j.get("skills") or [] if isinstance(s, str))),
        ("Company", j.get("companyOneLiner")),
    ]
    text = "\n".join(f"{k}: {v}" for k, v in lines if v)
    return text + "\nFull description on the YC job page." if text else None


class YcJobs(list):
    """The jobs, plus `company` from the same page: website and founders (public on YC).
    app/fetching.py saves founders as contacts, so they cost no extra request."""

    company: dict

    def __init__(self, items=(), company: dict | None = None):
        super().__init__(items)
        self.company = company or {}


def _company_info(props: dict) -> dict:
    c = props.get("company") or {}
    if not isinstance(c, dict):
        return {}
    founders = [
        {k: f.get(k) for k in ("full_name", "title", "linkedin_url", "is_active")}
        for f in c.get("founders") or []
        if isinstance(f, dict)
    ]
    return {"website": c.get("website") or None, "founders": founders}


def parse(page_html: str, company_name: str) -> YcJobs:
    m = _DATA_PAGE.search(page_html)
    if not m:
        return YcJobs()
    try:
        data = json.loads(html.unescape(m.group(1)))
    except ValueError:
        return YcJobs()
    props = data.get("props") or {}
    postings = props.get("jobPostings") or []
    out = YcJobs(company=_company_info(props))
    for j in postings:
        if not j.get("id") or not j.get("title"):
            continue
        url = j.get("url")
        out.append(
            FetchedJob(
                source=SOURCE,
                external_id=str(j["id"]),
                url=f"{BASE}{url}" if url and url.startswith("/") else url,
                title=clean_title(j["title"]),
                company_name=company_name,
                location=(j.get("location") or "").strip() or None,
                description=_description(j),
                posted_at=None,  # YC only gives "about 20 hours" ago
                raw={k: j.get(k) for k in (
                    "role", "type", "salaryRange", "minExperience", "visa", "createdAt", "companyBatchName"
                )},
            )
        )
    return out


async def fetch(client: httpx.AsyncClient, slug: str, company_name: str) -> YcJobs:
    url = f"{BASE}/companies/{slug}/jobs"
    try:
        r = await client.get(url, headers={"Accept": "text/html"})
    except httpx.HTTPError as e:
        raise SourceError(f"yc: network error for '{slug}': {type(e).__name__}") from e
    if r.status_code == 404:
        raise SourceError(f"yc: no company page for slug '{slug}'")
    if r.status_code == 429:
        raise RateLimited(f"yc: rate limited (429) for '{slug}', will retry next run")
    if r.status_code >= 400:
        raise SourceError(f"yc: HTTP {r.status_code} for '{slug}'")
    return parse(r.text, company_name)
