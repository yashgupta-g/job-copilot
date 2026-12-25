from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from html.parser import HTMLParser

import httpx

USER_AGENT = "job-copilot/0.1 (personal job search tool)"
TIMEOUT = httpx.Timeout(20.0, connect=10.0)


class SourceError(Exception):
    """A fetch failed in a way the user can fix or should know about (bad slug, site down)."""


class RateLimited(SourceError):
    """The site answered 429. Polite runs stop here and retry next time."""


@dataclass
class FetchedJob:
    source: str
    external_id: str
    url: str | None
    title: str
    company_name: str
    location: str | None
    description: str | None  # plain text
    posted_at: datetime | None
    raw: dict = field(default_factory=dict)


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=TIMEOUT,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        transport=httpx.AsyncHTTPTransport(retries=2),
        follow_redirects=True,
    )


async def _get(
    client: httpx.AsyncClient, url: str, *, ats: str, slug: str, headers: dict | None = None,
    method: str = "GET", json_body: object = None,
) -> httpx.Response:
    try:
        r = await client.request(method, url, headers=headers, json=json_body)
    except httpx.HTTPError as e:
        raise SourceError(f"{ats}: network error for '{slug}': {type(e).__name__}") from e
    if r.status_code == 404:
        raise SourceError(
            f"{ats}: no job board found for slug '{slug}'. Check the slug in companies.yaml."
        )
    if r.status_code == 429:
        raise RateLimited(f"{ats}: rate limited (429) for '{slug}', will retry next run")
    if r.status_code >= 400:
        raise SourceError(f"{ats}: HTTP {r.status_code} for '{slug}'")
    return r


async def get_json(
    client: httpx.AsyncClient, url: str, *, ats: str, slug: str,
    method: str = "GET", json_body: object = None, headers: dict | None = None,
) -> object:
    r = await _get(client, url, ats=ats, slug=slug, method=method, json_body=json_body,
                   headers=headers)
    try:
        return r.json()
    except ValueError as e:
        raise SourceError(f"{ats}: response for '{slug}' was not JSON") from e


async def get_body(
    client: httpx.AsyncClient, url: str, *, ats: str, slug: str, accept: str = "*/*"
) -> bytes:
    """Raw bytes (RSS / HTML). The XML parser reads the encoding from the document."""
    r = await _get(client, url, ats=ats, slug=slug, headers={"Accept": accept})
    return r.content


# ------------------------------------------------------------ helpers ----

_BLOCK_TAGS = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section"}


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "li":
            self.parts.append("\n• ")
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(value: str | None, *, double_escaped: bool = False) -> str | None:
    """HTML -> readable plain text. Greenhouse escapes its HTML once more, so unescape first."""
    if not value:
        return None
    if double_escaped:
        value = html.unescape(value)
    p = _TextExtractor()
    p.feed(value)
    p.close()
    text = "".join(p.parts).replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() or None


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def parse_epoch_ms(value: float | None) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None


def clean_title(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def slim_raw(item: dict, drop: tuple[str, ...]) -> dict:
    """Keep raw payload for debugging, minus the big HTML/text fields we already parsed."""
    return {k: v for k, v in item.items() if k not in drop}
