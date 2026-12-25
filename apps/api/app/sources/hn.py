"""Hacker News "Ask HN: Who is hiring?" (monthly thread), via the free HN Algolia API.

Two requests a run: find the newest thread posted by the `whoishiring` account, then
read the whole thread (`/api/v1/items/{id}`, all comments in one JSON). Each top-level
comment is one post. HN asks posters to start with a header line like
"Company | Role | Location | REMOTE | Salary", so we read company / title / location
from it and keep the full post as the description (it often has an email to apply).

We keep only posts that are remote or mention India; onsite-only posts abroad are of
no use here. Posts without a "|" header (not following the format) are skipped.
Last month's posts drop out when the new thread starts and close after 3 days.
Credit: each job links to the HN comment.
"""

from __future__ import annotations

import asyncio
import re

import httpx

from app.classify import INDIA_WORDS, location_kind
from app.sources.base import FetchedJob, SourceError, get_json, html_to_text, parse_iso

SOURCE = "hn"
SEARCH_URL = (
    "https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring&hitsPerPage=10"
)
ITEM_URL = "https://hn.algolia.com/api/v1/items/{id}"
POST_URL = "https://news.ycombinator.com/item?id={id}"

_ROLE = re.compile(
    r"\b(engineers?|engineering|developers?|programmers?|scientists?|designers?|architects?|"
    r"sre|devops|swe|sde|founding|co-?founders?|cto|head of|lead|leads|managers?|analysts?|researchers?|"
    r"interns?|roles?|positions?|openings?|specialists?|consultants?|recruiters?|staff|"
    r"full[- ]?stack|front[- ]?end|back[- ]?end|ml|ai)\b",
    re.IGNORECASE,
)
_TYPE = re.compile(
    r"\b(full[- ]?time|part[- ]?time|contract\w*|freelance|permanent|internship|ft|pt|"
    r"\d+\s*-?\s*\d*\s*h(ours|rs)?\s*/\s*w(ee)?k)\b", re.IGNORECASE,
)
_MONEY = re.compile(r"[$€£₹]|\b\d{2,3}\s?k\b|\blpa\b|\bequity\b|\bsalary\b|/\s?h(ou)?r\b", re.IGNORECASE)
_URL = re.compile(r"https?://|www\.|\.(com|io|ai|co|dev|org|net|app|so|sh)\b", re.IGNORECASE)
_WORK_MODE = re.compile(r"\b(remote|on-?site|hybrid|in[- ]office|relocat\w*|wfh|anywhere)\b", re.IGNORECASE)
_PLACES = re.compile(
    r"\b(us|usa|u\.s\.|united states|uk|eu|europe|emea|apac|latam|americas|canada|"
    r"worldwide|global|nyc|new york|sf|san francisco|bay area|seattle|boston|austin|"
    r"london|berlin|paris|amsterdam|toronto|singapore|sydney|australia|germany)\b",
    re.IGNORECASE,
)
_CITY_STATE = re.compile(r"\b[A-Z][a-zA-Z .]+,\s*[A-Z]{2}\b")  # "Austin, TX" (case matters)
_JOB_NOUN = re.compile(
    r"\b(engineers?|developers?|programmers?|scientists?|designers?|architects?|sre|devops|"
    r"swe|sde|cto|managers?|analysts?|researchers?|interns?|lead)\b", re.IGNORECASE,
)
_INTRO = re.compile(r"\b(hiring|roles|openings|positions|questions|apply|looking for|we are|we're)\b", re.IGNORECASE)
_NOT_REMOTE = re.compile(r"\b(not|no|non)[- ]remote\b", re.IGNORECASE)
_PAREN = re.compile(r"\s*[(\[][^)\]]*[)\]]\s*")


def _header(text_html: str) -> str:
    first = re.split(r"<p>", text_html, maxsplit=1, flags=re.IGNORECASE)[0]
    lines = (html_to_text(first) or "").splitlines()
    return lines[0].strip(" *") if lines else ""


def _is_place(seg: str) -> bool:
    return bool(
        _WORK_MODE.search(seg) or _PLACES.search(seg) or _CITY_STATE.search(seg)
        or location_kind(seg) in ("india", "remote_india")
    )


def _kind(seg: str) -> str:
    """A role wins over a place: "Founding Engineer (Remote)" is a role; its work mode is
    used only when the header has no place of its own."""
    if _URL.search(seg):
        return "url"
    if _MONEY.search(seg):
        return "money"
    if _TYPE.search(seg) and not _ROLE.search(_TYPE.sub("", seg)):
        return "type"
    if _ROLE.search(seg):
        return "role"
    if _is_place(seg):
        return "location"
    return "other"


def _roles_in_body(description: str) -> list[str]:
    """Up to 3 short lines in the post that read like job titles ("- Senior Backend Engineer")."""
    found = []
    for raw in description.splitlines()[1:]:
        line = raw.strip(" •*-–#>")
        if (4 <= len(line) <= 70 and _JOB_NOUN.search(line) and not _INTRO.search(line)
                and not _URL.search(line) and not line.endswith((".", ":", "?"))):
            found.append(line)
        if len(found) == 3:
            break
    return found


def _mentions_india(text: str) -> bool:
    words = set(re.findall(r"[a-z]+", text.lower()))
    return bool(words & INDIA_WORDS)


def parse_post(item: dict) -> FetchedJob | None:
    """One top-level comment -> a job, or None if it is not a usable post."""
    body_html = item.get("text") or ""
    header = _header(body_html)
    if "|" not in header or not item.get("id"):
        return None
    segs = [s.strip(" -–") for s in header.split("|")]
    segs = [s for s in segs if s]
    if len(segs) < 2:
        return None
    company = _PAREN.sub(" ", segs[0]).strip() or segs[0]
    kinds = [(s, _kind(s)) for s in segs[1:]]
    roles = [s for s, k in kinds if k == "role"]
    places = [s for s, k in kinds if k == "location"]
    details = [s for s, k in kinds if k in ("type", "money", "other")]

    if not places:  # "Backend Engineer (Remote)": take the work mode from the role part
        places = sorted({m.group(0).title() for r in roles for m in _WORK_MODE.finditer(r)})
    description = html_to_text(body_html) or header
    roles = roles or _roles_in_body(description)
    title = " / ".join(roles) if roles else "Open roles (see post)"
    # "ONSITE (in person, not remote)" must not read as remote
    location = _NOT_REMOTE.sub("onsite only", ", ".join(places)) or None
    kind = location_kind(location)
    if kind not in ("india", "remote_india", "remote_global", "remote_abroad"):
        if not _mentions_india(description):
            return None  # onsite abroad (or no place) and no word about India
        location = f"{location} (post mentions India)" if location else "Post mentions India"

    head = f"Details: {' | '.join(details)}" if details else None
    return FetchedJob(
        source=SOURCE,
        external_id=str(item["id"]),
        url=POST_URL.format(id=item["id"]),
        title=title[:290],
        company_name=company[:190],
        location=location[:290] if location else None,
        description="\n\n".join(x for x in (head, description) if x),
        posted_at=parse_iso(item.get("created_at")),
        raw={"id": item["id"], "author": item.get("author"), "story_id": item.get("story_id"),
             "header": header[:500]},
    )


def parse(thread: dict) -> list[FetchedJob]:
    jobs = []
    for child in thread.get("children") or []:
        if isinstance(child, dict) and (job := parse_post(child)):
            jobs.append(job)
    return jobs


def latest_thread_id(search: dict) -> str | None:
    for hit in search.get("hits") or []:
        if (hit.get("title") or "").lower().startswith("ask hn: who is hiring"):
            return str(hit.get("objectID"))
    return None


async def fetch(client: httpx.AsyncClient) -> list[FetchedJob]:
    search = await get_json(client, SEARCH_URL, ats=SOURCE, slug="search")
    thread_id = latest_thread_id(search if isinstance(search, dict) else {})
    if not thread_id:
        raise SourceError("hn: no 'Who is hiring?' thread found")
    await asyncio.sleep(1.0)
    thread = await get_json(client, ITEM_URL.format(id=thread_id), ats=SOURCE, slug=thread_id)
    return parse(thread if isinstance(thread, dict) else {})
