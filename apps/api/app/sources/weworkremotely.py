"""We Work Remotely public RSS feeds (no key): weworkremotely.com/categories/{cat}.rss

We read the 3 programming categories that fit the target roles (full-stack, back-end,
front-end), 2 s apart. Each item has the title as "Company: Role", a region
("Anywhere in the World", "USA Only", "Asia Only", ...) and sometimes an exact
country list (with flag emojis), which decides if India is allowed.
Terms (WWR RSS page): anyone may use the public feeds if links go back to WWR; each
job links to its WWR page. (The WWR API has stricter terms; we do not use it.)
XML is parsed with the standard library (expat 2.4+ blocks entity-expansion attacks;
external entities are never loaded).
"""

from __future__ import annotations

import asyncio
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

from app.sources._board import remote_location, text, with_header
from app.sources.base import FetchedJob, SourceError, get_body, html_to_text

SOURCE = "weworkremotely"
FEED_URL = "https://weworkremotely.com/categories/{}.rss"
CATEGORIES = (
    "remote-full-stack-programming-jobs",
    "remote-back-end-programming-jobs",
    "remote-front-end-programming-jobs",
)
DELAY = 2.0
_FLAG = re.compile("[\U0001F1E6-\U0001F1FF]")


def _date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def countries(value: str | None) -> list[str]:
    """'🇺🇸 United States of America and 🇨🇦 Canada' -> ['United States of America', 'Canada']."""
    s = _FLAG.sub("", value or "")
    return [p.strip() for p in re.split(r",\s*|\s+and\s+", s) if p.strip()]


def location(region: str | None, country: str | None) -> str:
    region = text(region)
    allowed = countries(country)
    if allowed:
        if any(c.lower() == "india" for c in allowed):
            if len(allowed) == 1:
                return "Remote - India"
            return f"Remote - {region or 'listed countries'} (open to India)"
        shown = ", ".join(allowed[:3]) + (f" and {len(allowed) - 3} more" if len(allowed) > 3 else "")
        return remote_location(shown)
    if region.lower().startswith("asia"):
        return remote_location(f"{region} (open to India)")
    return remote_location(region)


def parse(xml_bytes: bytes, now: datetime | None = None) -> list[FetchedJob]:
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as e:
        raise SourceError(f"{SOURCE}: feed was not valid XML") from e
    now = now or datetime.now(UTC)
    jobs = []
    for it in root.iterfind("./channel/item"):
        guid = (it.findtext("guid") or it.findtext("link") or "").strip()
        full_title = text(it.findtext("title"))
        if not guid or not full_title:
            continue
        expires = _date(it.findtext("expires_at"))
        if expires and expires < now:
            continue
        company, sep, role = full_title.partition(": ")
        if not sep:
            company, role = "Unknown", full_title
        jobs.append(
            FetchedJob(
                source=SOURCE,
                external_id=guid,
                url=guid,  # the WWR job page (credit + apply link live there)
                title=role,
                company_name=company,
                location=location(it.findtext("region"), it.findtext("country")),
                description=with_header(
                    [("Type", text(it.findtext("type")) or None),
                     ("Skills", text(it.findtext("skills")) or None),
                     ("Category", text(it.findtext("category")) or None)],
                    html_to_text(it.findtext("description")),
                ),
                posted_at=_date(it.findtext("pubDate")),
                raw={k: text(it.findtext(k)) for k in ("region", "country", "state", "type", "category")},
            )
        )
    return jobs


async def fetch(client: httpx.AsyncClient) -> list[FetchedJob]:
    seen: dict[str, FetchedJob] = {}
    for i, cat in enumerate(CATEGORIES):
        if i:
            await asyncio.sleep(DELAY)
        body = await get_body(client, FEED_URL.format(cat), ats=SOURCE, slug=cat,
                              accept="application/rss+xml, application/xml;q=0.9, */*;q=0.8")
        for job in parse(body):
            seen.setdefault(job.external_id, job)
    return list(seen.values())
