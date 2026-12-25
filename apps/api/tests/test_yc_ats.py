"""YC company -> own ATS board (app/yc_ats.py). Boards are served by httpx.MockTransport."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select

from app import models as m
from app.textnorm import norm
from app.yc_ats import candidate_slugs, find_board

ASHBY_ACME = {"jobs": [{"id": "a1", "title": "Founding Engineer", "jobUrl": "https://jobs.ashbyhq.com/acme/a1",
                        "location": "Bengaluru", "descriptionHtml": "<p>Build</p>", "isListed": True,
                        "publishedAt": "2026-12-01T00:00:00Z"}]}


def _transport(calls: list[str]) -> httpx.MockTransport:
    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        if req.url.host == "api.ashbyhq.com" and req.url.path.endswith("/acme"):
            return httpx.Response(200, json=ASHBY_ACME)
        return httpx.Response(404)
    return httpx.MockTransport(handler)


def test_candidate_slugs():
    assert candidate_slugs("bolna", "Bolna AI") == ["bolna", "bolnaai", "bolna-ai"]
    assert candidate_slugs("acme", "Acme") == ["acme"]
    assert candidate_slugs(None, "Foo.dev") == ["foodev", "foo-dev"]


async def test_find_board_needs_a_matching_title():
    calls: list[str] = []
    async with httpx.AsyncClient(transport=_transport(calls)) as client:
        assert await find_board(client, "acme", "Acme", {norm("Founding Engineer")}) == ("ashby", "acme")
        assert len(calls) == 1  # Ashby first, stops at the match
        calls.clear()
        # Same slug, but none of its jobs are this company's YC jobs: not linked
        assert await find_board(client, "acme", "Acme", {norm("Designer")}) is None
        assert len(calls) == 3  # ashby, greenhouse, lever with the one candidate slug


@pytest.mark.usefixtures("session")
async def test_link_adds_board_once(session, monkeypatch):
    from app import yc_ats

    yc = m.Company(id=uuid.uuid4(), name="Acme", ats="yc", ats_slug="acme", origin="yc", watch=True,
                   website="https://acme.dev", last_fetched_at=datetime.now(UTC))
    other = m.Company(id=uuid.uuid4(), name="Nojobs", ats="yc", ats_slug="nojobs", origin="yc",
                      watch=True, last_fetched_at=datetime.now(UTC))
    never = m.Company(id=uuid.uuid4(), name="Later", ats="yc", ats_slug="later", origin="yc", watch=True)
    yc_id = yc.id  # read before commit expires the objects
    session.add_all([yc, other, never])
    session.add(m.Job(id=uuid.uuid4(), dedupe_hash="h1", title="Founding Engineer", company_name="Acme",
                      company_id=yc.id, first_seen_at=datetime.now(UTC), is_open=True))
    await session.commit()

    calls: list[str] = []
    monkeypatch.setattr(yc_ats, "make_client", lambda: httpx.AsyncClient(transport=_transport(calls)))
    r = await yc_ats.link_yc_companies()
    assert (r.checked, r.found, r.no_yc_jobs, r.no_board) == (2, 1, 1, 0)  # "Later" not fetched yet

    session.expire_all()
    board = (await session.execute(select(m.Company).where(m.Company.ats == "ashby"))).scalar_one()
    assert (board.name, board.ats_slug, board.origin, board.watch) == ("Acme", "acme", "yc_ats", True)
    assert board.careers_url == "https://jobs.ashbyhq.com/acme" and board.website == "https://acme.dev"
    checked = await session.scalar(select(m.Company.ats_checked_at).where(m.Company.id == yc_id))
    assert checked is not None

    again = await yc_ats.link_yc_companies()
    assert again.checked == 0  # both checked within RECHECK_DAYS
