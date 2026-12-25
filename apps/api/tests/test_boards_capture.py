"""Remote job boards (parsers on trimmed real responses, 2026-12-16) and extension capture."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.classify import location_kind

FIX = Path(__file__).parent / "fixtures"


def _load(name: str):
    return json.loads((FIX / name).read_text())


# ------------------------------------------------------------ parsers ----


def test_remoteok_skips_legal_item_and_fixes_mojibake():
    from app.sources import remoteok

    jobs = remoteok.parse(_load("remoteok.json"))
    assert len(jobs) == 3  # first item is the legal notice
    first = jobs[0]
    assert first.source == "remoteok" and first.company_name == "Motorola Solutions"
    assert first.location == "Remote - US Only"
    assert location_kind(first.location) == "remote_abroad"
    assert "We’re" in first.description and "â" not in first.description
    assert first.url.startswith("https://remoteOK.com/remote-jobs/")
    assert first.posted_at == datetime(2026, 12, 15, 13, 0, 8, tzinfo=UTC)
    assert "description" not in first.raw


def test_remotive_locations():
    from app.sources import remotive

    jobs = remotive.parse(_load("remotive.json"))
    assert [j.external_id for j in jobs] == ["2069746", "1680495", "2091171"]
    assert jobs[1].location == "Remote - Worldwide"
    assert location_kind(jobs[1].location) == "remote_global"
    assert jobs[0].description.startswith("Salary: $170k - $200k")


def test_jobicy_marks_india_eligible():
    from app.sources import jobicy

    jobs = jobicy.parse(_load("jobicy.json"))
    assert jobs[0].location == "Remote - APAC (open to India)"
    assert jobs[1].location == "Remote - APAC, Europe (open to India)"
    assert all(location_kind(j.location) == "remote_india" for j in jobs)


def test_himalayas_restrictions_and_link():
    from app.sources import himalayas

    jobs = himalayas.parse(_load("himalayas.json"))
    assert jobs[0].location == "Remote - Worldwide"
    assert jobs[1].location == "Remote - India"
    assert location_kind(jobs[0].location) == "remote_global"
    assert location_kind(jobs[1].location) == "remote_india"
    # Terms: Apply must use applicationLink unchanged.
    raw = _load("himalayas.json")["jobs"][0]
    assert jobs[0].url == raw["applicationLink"]
    assert jobs[0].posted_at is not None and jobs[0].description.startswith("Level: ")


# ----------------------------------------------------------- db: boards ----


def _fj(ext: str, title: str, source: str = "remoteok", company: str = "Acme", loc: str = "Remote"):
    from app.sources.base import FetchedJob

    return FetchedJob(
        source=source, external_id=ext, url=f"https://board/{ext}", title=title,
        company_name=company, location=loc, description=None, posted_at=None,
    )


async def test_board_job_closes_only_after_3_days_unseen(session):
    from sqlalchemy import select, update

    from app import models as m
    from app.ingest import ingest_postings

    r1 = await ingest_postings(session, "remoteok", [_fj("1", "Backend Engineer"), _fj("2", "SRE")],
                               close="stale")
    assert (r1.new, r1.closed) == (2, 0)
    # Next run: job 2 is out of the feed window, but was seen just now -> stays open.
    r2 = await ingest_postings(session, "remoteok", [_fj("1", "Backend Engineer")], close="stale")
    assert r2.closed == 0
    # Pretend job 2 was last seen 4 days ago.
    await session.execute(
        update(m.JobSource).where(m.JobSource.external_id == "2")
        .values(seen_at=datetime.now(UTC) - timedelta(days=4))
    )
    r3 = await ingest_postings(session, "remoteok", [_fj("1", "Backend Engineer")], close="stale")
    assert r3.closed == 1
    jobs = {j.title: j.is_open for j in (await session.execute(select(m.Job))).scalars()}
    assert jobs == {"Backend Engineer": True, "SRE": False}


async def test_empty_board_run_closes_nothing(session):
    from app.ingest import ingest_postings

    await ingest_postings(session, "himalayas", [_fj("a", "Engineer", "himalayas")], close="stale")
    r = await ingest_postings(session, "himalayas", [], close="stale")
    assert r.closed == 0


# ---------------------------------------------------------- db: capture ----


def _cap(**kw):
    from app.schemas import CaptureIn

    base = {"source": "linkedin", "url": "https://www.linkedin.com/jobs/view/4012345678/?trk=x",
                "external_id": "4012345678", "title": "  Backend   Engineer ", "company": "Groww",
                "location": "Bengaluru, Karnataka, India", "description": "Build APIs in Python."}
    base.update(kw)
    return CaptureIn(**base)


async def test_capture_new_then_updated_and_merges_with_ats(session):
    from app import models as m
    from app.capture import capture
    from app.ingest import ingest_company

    c = m.Company(name="Groww", ats="greenhouse", ats_slug="groww")
    session.add(c)
    await session.flush()
    await ingest_company(session, c, [_fj("g1", "SRE", "greenhouse", "Groww", "Bengaluru")])

    result, job, _ = await capture(session, _cap())
    assert result == "new" and job.title == "Backend Engineer"
    assert job.company_id == c.id  # matched the watched company by name
    assert job.role_category == "backend" and job.location_kind == "india"

    again, job2, _ = await capture(session, _cap(description="changed"))
    assert again == "updated" and job2.id == job.id and job2.description == "changed"

    # Same job seen on LinkedIn and on the company's Greenhouse board -> one job, two sources.
    merged, job3, _ = await capture(session, _cap(external_id="999", title="SRE", location="Bangalore"))
    assert merged == "merged"
    assert {s.source for s in job3.sources} == {"greenhouse", "linkedin"}


async def test_capture_without_id_uses_url(session):
    from app.capture import capture

    r1, j1, _ = await capture(session, _cap(source="web", external_id=None,
                                         url="https://jobs.example.com/a/1?utm=x"))
    r2, j2, _ = await capture(session, _cap(source="web", external_id=None,
                                         url="https://jobs.example.com/a/1/#apply"))
    assert (r1, r2) == ("new", "updated") and j1.id == j2.id


def test_capture_rejects_non_http_url():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _cap(url="javascript:alert(1)")
    with pytest.raises(ValidationError):
        _cap(title="   ")


# ------------------------------------------------- phase 9 boards (2026-12-19) ----


def test_hn_picks_latest_hiring_thread():
    from app.sources import hn

    assert hn.latest_thread_id(_load("hn_search.json")) == "50716606"
    assert hn.latest_thread_id({"hits": [{"objectID": "1", "title": "Ask HN: Who wants to be hired?"}]}) is None


def test_hn_posts_keep_remote_or_india_only():
    from app.sources import hn

    jobs = {j.company_name: j for j in hn.parse(_load("hn_thread.json"))}
    # onsite London post ("not remote") and the plain question without a header are dropped
    assert set(jobs) == {"We The Flywheel", "PlantingSpace", "InterviewSparrow", "Scripbox", "Oscilar.com"}
    sparrow = jobs["InterviewSparrow"]
    assert sparrow.title == "Staff Software Engineer (MERN + LangChain)"
    assert location_kind(sparrow.location) == "remote_india"
    assert sparrow.url == "https://news.ycombinator.com/item?id=50719210"
    assert sparrow.posted_at == datetime(2026, 12, 1, 18, 47, 32, tzinfo=UTC)
    assert location_kind(jobs["Scripbox"].location) == "india"
    assert location_kind(jobs["We The Flywheel"].location) == "remote_global"
    # roles not in the header line are read from short title-like lines in the post
    assert jobs["PlantingSpace"].title.startswith("Technical Project Manager / Backend Software Engineer")
    # India only in the text: kept, and the location says so
    assert jobs["Oscilar.com"].location == "Post mentions India"
    assert location_kind(jobs["Oscilar.com"].location) == "india"


@pytest.mark.parametrize(
    ("header", "title", "location"),
    [
        ("Acme | Founding engineer, as an owner | REMOTE (US)", "Founding engineer, as an owner", "REMOTE (US)"),
        ("Acme (YC W24) | Backend Engineer (Remote) | Full-time | $120k", "Backend Engineer (Remote)", "Remote"),
        ("Acme | Austin, TX | ONSITE", None, None),  # onsite abroad: dropped
    ],
)
def test_hn_header_parsing(header, title, location):
    from app.sources import hn

    job = hn.parse_post({"id": 7, "text": header + "<p>We build things.", "created_at": "2026-12-01T16:00:00Z"})
    if title is None:
        assert job is None
        return
    assert job.company_name == "Acme" and job.title == title and job.location == location


WWR_NOW = datetime(2026, 12, 19, tzinfo=UTC)  # the day the fixture was saved; some items expire after


def test_weworkremotely_feed_locations():
    from app.sources import weworkremotely

    jobs = weworkremotely.parse((FIX / "weworkremotely.rss").read_bytes(), now=WWR_NOW)
    got = [(j.company_name, j.location, location_kind(j.location)) for j in jobs]
    assert got == [
        ("Sanctuary Computer", "Remote - Anywhere in the World", "remote_global"),
        ("Airbnb", "Remote - India", "remote_india"),
        ("Cockroach Labs", "Remote - United States of America, Canada", "remote_abroad"),
        ("Adobe", "Remote - Asia Only (open to India)", "remote_india"),
    ]
    first = jobs[0]
    assert first.title == "Head of Technology"
    assert first.url == first.external_id and first.url.startswith("https://weworkremotely.com/remote-jobs/")
    assert first.posted_at == datetime(2026, 11, 16, 15, 9, 29, tzinfo=UTC)
    assert "<" not in (first.description or "")


def test_weworkremotely_skips_expired_and_long_country_lists():
    from app.sources import weworkremotely

    assert weworkremotely.countries("🇺🇸 United States of America and 🇨🇦 Canada") == [
        "United States of America", "Canada"]
    many = ", ".join(f"🇦🇩 Country{i}" for i in range(6)) + " and 🇮🇳 India"
    assert weworkremotely.location("Anywhere in the World", many) == (
        "Remote - Anywhere in the World (open to India)")
    feed = (FIX / "weworkremotely.rss").read_bytes()
    old = re.sub(rb"<expires_at>[^<]*</expires_at>", b"<expires_at>Mon, 01 Jan 2024 00:00:00 +0000</expires_at>",
                 feed, count=1)
    assert len(weworkremotely.parse(old, now=WWR_NOW)) == 3


def test_workingnomads_feed():
    from app.sources import workingnomads

    jobs = workingnomads.parse(_load("workingnomads.json"))
    assert [j.external_id for j in jobs] == ["2054343", "2104337", "2101778"]
    assert location_kind(jobs[0].location) == "remote_india"
    assert location_kind(jobs[1].location) == "remote_abroad"
    assert jobs[0].description.startswith("Category: Development")
