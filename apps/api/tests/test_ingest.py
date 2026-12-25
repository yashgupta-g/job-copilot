"""Integration tests for ingest rules against a real Postgres (separate *_test database).

Needs the docker postgres running (port 5433). Skipped automatically if it is not reachable.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import selectinload


def _job(ext: str, title: str, city: str = "Bengaluru", source: str = "greenhouse"):
    from app.sources.base import FetchedJob

    return FetchedJob(
        source=source, external_id=ext, url=f"https://x/{ext}", title=title, company_name="Groww",
        location=city, description=f"desc {title}", posted_at=datetime(2026, 12, 1, tzinfo=UTC),
    )


async def _company(s, ats: str = "greenhouse"):
    from app import models as m

    c = m.Company(name="Groww", ats=ats, ats_slug=f"groww-{ats}")
    s.add(c)
    await s.flush()
    return c


async def test_new_then_update_then_close(session):
    from app import models as m
    from app.ingest import ingest_company

    c = await _company(session)
    r1 = await ingest_company(session, c, [_job("1", "Backend Engineer"), _job("2", "SRE")])
    assert (r1.new, r1.updated, r1.closed) == (2, 0, 0)

    r2 = await ingest_company(session, c, [_job("1", "Backend Engineer"), _job("2", "SRE")])
    assert (r2.new, r2.updated, r2.closed) == (0, 2, 0)

    r3 = await ingest_company(session, c, [_job("1", "Backend Engineer")])  # job 2 removed
    assert r3.closed == 1
    open_titles = (
        await session.execute(select(m.Job.title).where(m.Job.is_open.is_(True)))
    ).scalars().all()
    assert open_titles == ["Backend Engineer"]

    r4 = await ingest_company(session, c, [_job("1", "Backend Engineer"), _job("2", "SRE")])
    assert r4.updated == 2  # reopened, not duplicated
    assert (await session.execute(select(m.Job).where(m.Job.is_open.is_(True)))).scalars().all()


async def test_same_job_two_sources_merges_and_stays_open(session):
    from app import models as m
    from app.ingest import ingest_company

    gh = await _company(session, "greenhouse")
    lv = await _company(session, "lever")
    await ingest_company(session, gh, [_job("10", "Backend Engineer", "Bengaluru, India")])
    r = await ingest_company(session, lv, [_job("abc", "Backend Engineer", "Bangalore", "lever")])
    assert (r.new, r.merged) == (0, 1)

    job = (
        await session.execute(select(m.Job).options(selectinload(m.Job.sources)))
    ).scalar_one()
    assert sorted(s.source for s in job.sources) == ["greenhouse", "lever"]

    # Gone from greenhouse, but lever saw it just now -> stays open.
    r2 = await ingest_company(session, gh, [])
    assert r2.closed == 0
    await session.refresh(job)
    assert job.is_open is True


async def test_empty_board_closes_everything(session):
    from app.ingest import ingest_company

    c = await _company(session)
    await ingest_company(session, c, [_job("1", "A"), _job("2", "B")])
    r = await ingest_company(session, c, [])
    assert r.closed == 2


async def test_refilter_marks_jobs(session):
    from app import models as m
    from app.ingest import ingest_company
    from app.prefilter import refilter

    session.add(m.Preferences(data={
        "target_titles": ["Backend Engineer"], "locations": ["Bengaluru"], "years_experience": 2,
    }))
    c = await _company(session)
    await ingest_company(
        session, c, [_job("1", "Backend Developer"), _job("2", "Sales Manager"), _job("3", "Backend Engineer", "sf")]
    )
    report = await refilter(session, company_id=c.id)
    assert (report.checked, report.passed) == (3, 1)

    jobs = {j.title + j.location: j for j in (await session.execute(select(m.Job))).scalars()}
    ok = jobs["Backend DeveloperBengaluru"]
    assert ok.pref_pass is True and ok.pref_result["matched_title"] == "Backend Engineer"
    assert jobs["Sales ManagerBengaluru"].pref_pass is False
    assert jobs["Backend Engineersf"].pref_result["reasons"] == ["Location not in your cities (sf)"]


def test_places_overlap():
    from app.ingest import places_overlap

    assert places_overlap("London / New York / Remote (US)", "New York")
    assert places_overlap("Remote (US)", "Remote - USA Only")
    assert places_overlap("India", "Bengaluru, Karnataka, India")  # country only on one side
    assert places_overlap(None, "Pune")
    assert not places_overlap("London / Remote (US)", "Buenos Aires")
    assert not places_overlap("Pune, India", "Bangalore, India")  # both name a city: cities decide


async def test_cross_source_merge_when_places_overlap(session):
    from app.ingest import ingest_company

    yc = await _company(session, "yc")
    ab = await _company(session, "ashby")
    await ingest_company(session, yc, [
        _job("y1", "Product Designer", "London / New York / Remote (US)", "yc"),
        _job("y2", "IT Administrator", "London / Remote (US)", "yc"),
    ])
    r = await ingest_company(session, ab, [
        _job("a1", "Product Designer", "New York", "ashby"),  # same job, other location text
        _job("a2", "IT Administrator", "Buenos Aires", "ashby"),  # other city: a different opening
        _job("a3", "Product Designer", "Remote (US)", "ashby"),  # overlaps, but 2nd ashby posting
    ])
    assert (r.new, r.merged) == (2, 1)
