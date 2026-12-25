"""Job sources.

Company boards (one company each): a pure `parse(payload, company_name)` plus an async
`fetch(client, slug, company_name)`. Remote job boards (many companies in one feed):
`parse(payload)` plus `fetch(client)`; they are listed in BOARDS.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx

from app.sources import (
    ashby,
    freshteam,
    greenhouse,
    himalayas,
    hn,
    jobicy,
    keka,
    lever,
    remoteok,
    remotive,
    weworkremotely,
    workday,
    workingnomads,
    yc,
    zoho_recruit,
)
from app.sources.base import FetchedJob, SourceError

FETCHERS = {
    "greenhouse": greenhouse.fetch,
    "lever": lever.fetch,
    "ashby": ashby.fetch,
    "yc": yc.fetch,
    "keka": keka.fetch,
    "workday": workday.fetch,
    "zoho_recruit": zoho_recruit.fetch,
    "freshteam": freshteam.fetch,
}
# Fetchers that take `known`: external ids we already have a description for (skip detail calls).
WANTS_KNOWN = {"workday", "zoho_recruit", "freshteam"}


@dataclass(frozen=True)
class Board:
    key: str
    name: str
    site: str
    fetch: Callable[[httpx.AsyncClient], Awaitable[list[FetchedJob]]]


BOARDS = {
    b.key: b
    for b in (
        Board("himalayas", "Himalayas", "https://himalayas.app", himalayas.fetch),
        Board("jobicy", "Jobicy", "https://jobicy.com", jobicy.fetch),
        Board("remoteok", "Remote OK", "https://remoteok.com", remoteok.fetch),
        Board("remotive", "Remotive", "https://remotive.com", remotive.fetch),
        Board("weworkremotely", "We Work Remotely", "https://weworkremotely.com",
              weworkremotely.fetch),
        Board("workingnomads", "Working Nomads", "https://www.workingnomads.com",
              workingnomads.fetch),
        Board("hn", "HN Who is hiring", "https://news.ycombinator.com", hn.fetch),
    )
}

__all__ = ["BOARDS", "FETCHERS", "WANTS_KNOWN", "Board", "FetchedJob", "SourceError"]
