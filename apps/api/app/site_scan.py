"""Read a company's own website for HR emails (careers@, hr@, jobs@ ...).

Runs only when you click Scan, on one company. At most 3 pages (the URL you give,
/careers, /contact), 1 second apart, and only pages robots.txt allows.
"""

from __future__ import annotations

import asyncio
import urllib.robotparser
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import httpx

from app.contacts import FREE_MAIL, domain_of, extract_emails, is_blocked_local
from app.sources.base import USER_AGENT

MAX_BYTES = 2_000_000
DELAY = 1.0


@dataclass
class ScanResult:
    domain: str | None
    pages: list[str] = field(default_factory=list)
    emails: list[str] = field(default_factory=list)
    note: str | None = None


async def _robots(client: httpx.AsyncClient, base: str) -> urllib.robotparser.RobotFileParser | None:
    rp = urllib.robotparser.RobotFileParser()
    try:
        r = await client.get(urljoin(base, "/robots.txt"))
    except httpx.HTTPError:
        return None  # no robots.txt reachable: allowed
    if r.status_code in (401, 403):
        rp.disallow_all = True
        return rp
    if r.status_code >= 400:
        return None
    rp.parse(r.text.splitlines())
    return rp


async def scan_site(client: httpx.AsyncClient, url: str) -> ScanResult:
    domain = domain_of(url)
    if not domain:
        return ScanResult(None, note="That is not a company website (job board or social site).")
    p = urlsplit(url if "://" in url else "https://" + url)
    base = f"{p.scheme}://{p.netloc}"
    rp = await _robots(client, base)
    pages = list(dict.fromkeys([p.geturl(), urljoin(base, "/careers"), urljoin(base, "/contact")]))[:3]

    result = ScanResult(domain)
    blocked = 0
    for i, page in enumerate(pages):
        if rp and not rp.can_fetch(USER_AGENT, page):
            blocked += 1
            continue
        if i:
            await asyncio.sleep(DELAY)
        try:
            r = await client.get(page, headers={"Accept": "text/html"})
        except httpx.HTTPError:
            continue
        if r.status_code >= 400 or "html" not in r.headers.get("content-type", ""):
            continue
        result.pages.append(str(r.url))
        for e in extract_emails(r.text[:MAX_BYTES]):
            local, d = e.rsplit("@", 1)
            same = d == domain or d.endswith("." + domain) or domain.endswith("." + d)
            if same and d not in FREE_MAIL and not is_blocked_local(local) and e not in result.emails:
                result.emails.append(e)
    if blocked == len(pages):
        result.note = "robots.txt does not allow reading these pages."
    elif not result.pages:
        result.note = "Could not read the website (no HTML pages answered)."
    elif not result.emails:
        result.note = "No emails at this domain on these pages."
    return result
