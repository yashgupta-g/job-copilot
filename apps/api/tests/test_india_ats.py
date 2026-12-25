"""Indian ATS career sites (Phase 7). Parsers on trimmed real responses (2026-12-19)."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from app.classify import location_kind
from app.sources.base import SourceError

FIX = Path(__file__).parent / "fixtures"


def _load(name: str):
    return json.loads((FIX / name).read_text())


# --------------------------------------------------------------- keka ----


def test_keka_org_id_from_careers_page():
    from app.sources import keka

    assert keka.org_id((FIX / "keka_careers.html").read_bytes()) == "af810cce-fe19-4143-b40d-66b9a4d81469"
    assert keka.org_id(b"<html>nothing here</html>") is None


def test_keka_parse():
    from app.sources import keka

    jobs = keka.parse(_load("keka_jobs.json"), "Prismforce", "prismforce")
    assert [j.external_id for j in jobs] == ["172462", "17437", "158793"]
    sde = jobs[0]
    assert (sde.title, sde.company_name) == ("SDE- Frontend", "Prismforce")
    assert sde.location == "Bengaluru, Mumbai, Pune, India"
    assert sde.url == "https://prismforce.keka.com/careers/jobdetails/172462"
    assert sde.posted_at == datetime(2026, 12, 2, 7, 22, 20, 310000, tzinfo=UTC)
    assert sde.description.startswith("Experience: 3-5years\nType: Full time\nTeam: Frontend")
    assert "description" not in sde.raw
    assert jobs[1].location == "Kolkata, Mumbai, Pune"  # no country fields on these locations
    assert location_kind(jobs[1].location) == "india"
    assert jobs[2].location == "Remote, India"  # Keka marks remote only by a location named "Remote"
    assert location_kind(jobs[2].location) == "remote_india"


async def test_keka_fetch_reads_org_id_then_jobs():
    from app.sources import keka

    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        if req.url.path == "/careers":
            return httpx.Response(200, content=(FIX / "keka_careers.html").read_bytes())
        if req.url.path.startswith("/careers/api/embedjobs/default/active/"):
            return httpx.Response(200, json=_load("keka_jobs.json"))
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        jobs = await keka.fetch(client, "prismforce", "Prismforce")
    assert len(jobs) == 3
    assert calls == [
        "https://prismforce.keka.com/careers",
        "https://prismforce.keka.com/careers/api/embedjobs/default/active/af810cce-fe19-4143-b40d-66b9a4d81469",
    ]

    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="<html/>"))) as client:
        with pytest.raises(SourceError, match="no careers portal"):
            await keka.fetch(client, "nobody", "Nobody")


# ------------------------------------------------------------ workday ----

WD_SLUG = "nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite"


def test_workday_slug():
    from app.sources import workday

    assert workday.split_slug(WD_SLUG) == ("nvidia.wd5.myworkdayjobs.com", "nvidia", "NVIDIAExternalCareerSite")
    assert workday.split_slug("x.wd3.myworkdayjobs.com/en-US/Careers/")[2] == "Careers"
    with pytest.raises(SourceError):
        workday.split_slug("nvidia")


def test_workday_india_filter_names_differ():
    from app.sources import workday

    # NVIDIA: India is a value of "locationHierarchy1" (nested under locationMainGroup)
    assert workday.india_filter(_load("workday_list_all.json")["facets"]) == {
        "locationHierarchy1": ["2fcb99c455831013ea52b82135ba3266"]}
    both = [{"facetParameter": "locationHierarchy1", "values": [{"descriptor": "India", "id": "h"}]},
            {"facetParameter": "locationCountry", "values": [{"descriptor": "India", "id": "c"}]}]
    assert workday.india_filter(both) == {"locationCountry": ["c"]}  # a country filter wins
    sites = [{"facetParameter": "locations", "values": [
        {"descriptor": "India, Pune", "id": "p"}, {"descriptor": "Indiana, US", "id": "x"}]}]
    assert workday.india_filter(sites) == {"locations": ["p"]}
    assert workday.india_filter([{"facetParameter": "locationCountry", "values": [{"descriptor": "Spain", "id": "s"}]}]) == {}
    assert workday.india_filter([{"facetParameter": "timeType", "values": []}]) is None


async def test_workday_fetch_details_only_for_new_jobs(monkeypatch):
    from app.sources import workday

    monkeypatch.setattr(workday, "DELAY", 0)
    calls: list[tuple[str, str, dict | None]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content) if req.content else None
        calls.append((req.method, req.url.path, body))
        if req.method == "POST":
            return httpx.Response(200, json=_load("workday_list_india.json" if body["appliedFacets"] else "workday_list_all.json"))
        return httpx.Response(200, json=_load("workday_detail.json"))

    known = {"/job/India-Bengaluru/Partner-Business-Executive--Global-System-Integrators_JR2031532"}
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        jobs = await workday.fetch(client, WD_SLUG, "NVIDIA", known=known)

    posts = [c for c in calls if c[0] == "POST"]
    assert posts[0][1] == "/wday/cxs/nvidia/NVIDIAExternalCareerSite/jobs" and posts[0][2]["appliedFacets"] == {}
    assert posts[1][2]["appliedFacets"] == {"locationHierarchy1": ["2fcb99c455831013ea52b82135ba3266"]}
    assert len([c for c in calls if c[0] == "GET"]) == 2  # 3 jobs, 1 already known
    by_title = {j.title: j for j in jobs}
    soc = by_title["Senior SoC Architect, CPU subsystem"]
    assert soc.location == "Bengaluru, India"
    assert soc.posted_at == datetime(2026, 12, 18, tzinfo=UTC)
    assert soc.description.startswith("Type: Full time\nReq: JR2032111")
    assert soc.url == ("https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite/job/India-Bengaluru/"
                       "Senior-SoC-Architect--CPU-subsystem_JR2032111")
    old = by_title["Partner Business Executive, Global System Integrators"]
    assert old.description is None  # known: ingest keeps the description we have


def test_workday_list_only_fields():
    from app.sources import workday

    now = datetime(2026, 12, 19, 10, tzinfo=UTC)
    p = {"title": "SDE", "externalPath": "/job/x_1", "locationsText": "5 Locations", "postedOn": "Posted 3 Days Ago"}
    j = workday.from_list(p, "h.wd1.myworkdayjobs.com", "S", "Acme", now)
    assert j.location is None and j.posted_at == datetime(2026, 12, 16, tzinfo=UTC)
    assert workday.from_list({**p, "postedOn": "Posted 30+ Days Ago"}, "h", "S", "Acme", now).posted_at is None


async def test_fetching_passes_known_ids_with_description(session, monkeypatch):
    """fetching.py gives the Workday fetcher the postings that already have a description."""
    import uuid

    from app import fetching
    from app import models as m
    from app.sources.base import FetchedJob

    c = m.Company(id=uuid.uuid4(), name="NVIDIA", ats="workday", ats_slug=WD_SLUG, watch=True)
    session.add(c)
    for ext, desc in (("/job/a", "full text"), ("/job/b", None)):
        j = m.Job(id=uuid.uuid4(), dedupe_hash=ext, title=ext, company_name="NVIDIA", company_id=c.id,
                  description=desc, first_seen_at=datetime.now(UTC))
        session.add_all([j, m.JobSource(job=j, source="workday", external_id=ext, seen_at=datetime.now(UTC))])
    cid = c.id
    await session.commit()

    seen = {}

    async def fake(client, slug, name, known=None):
        seen["known"] = known
        return [FetchedJob("workday", "/job/a", None, "/job/a", "NVIDIA", "Pune, India", None, None)]

    monkeypatch.setitem(fetching.FETCHERS, "workday", fake)
    res = await fetching._fetch_one(None, asyncio.Semaphore(1), cid)
    assert res.ok, res.error
    assert seen["known"] == {"/job/a"}


# -------------------------------------------------------- zoho recruit ----


def test_zoho_list_and_detail():
    from app.sources import zoho_recruit as z

    items = z.list_jobs((FIX / "zoho_careers.html").read_bytes())
    assert [j["Posting_Title"] for j in items] == [
        "ML Engineer", "Business Development Executive | Karnataka", "Lead Software Engineer"]
    assert z.list_jobs(b"<title>Page does not exist</title>") is None

    ml = z.to_job(items[0], "keyvalue.zohorecruit.in", "KeyValue")
    assert (ml.location, ml.description) == ("Kochi, India", None)  # list text is cut: no description
    assert ml.url == "https://keyvalue.zohorecruit.in/jobs/Careers/144720000005540169/ML-Engineer?source=CareerSite"
    assert ml.posted_at == datetime(2026, 12, 1, tzinfo=UTC)
    assert z.to_job(items[1], "k", "K").location == "Remote"

    d = z.detail_job((FIX / "zoho_detail.html").read_bytes())
    full = z.to_job({"id": d["id"], "Posting_Title": d["Posting_Title"]}, "keyvalue.zohorecruit.in", "KeyValue", d)
    assert full.location == "Kochi, Kerala, India"
    assert full.description.startswith("Type: Full time\nIndustry: Engineering\n\nWe are looking for Backend Engineers")
    assert "<" not in full.description and "\\x22" not in full.description


def test_zoho_host():
    from app.sources import zoho_recruit as z

    assert z.host("keyvalue") == "keyvalue.zohorecruit.in"
    assert z.host("ncircletech.zohorecruit.com") == "ncircletech.zohorecruit.com"


async def test_zoho_fetch_skips_known_details(monkeypatch):
    from app.sources import zoho_recruit as z

    monkeypatch.setattr(z, "DELAY", 0)
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.path)
        if req.url.path == "/jobs/Careers":
            return httpx.Response(200, content=(FIX / "zoho_careers.html").read_bytes())
        return httpx.Response(200, content=(FIX / "zoho_detail.html").read_bytes())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        jobs = await z.fetch(client, "keyvalue", "KeyValue", known={"144720000005540169", "144720000004915294"})
    assert len(jobs) == 3 and len(calls) == 2  # list + 1 detail (2 jobs known)
    assert [j.description is not None for j in jobs] == [False, False, True]


# ----------------------------------------------------------- freshteam ----


def test_freshteam_list_and_detail():
    from app.sources import freshteam as f

    links = f.list_links((FIX / "freshteam_jobs.html").read_text())
    assert [x["uid"] for x in links] == ["bb71O_VqO_6G", "7_pFH0qaUiOm", "xIZVJ6sXD7N_"]
    assert links[0]["remote"] is True and links[1]["job_type"] == "Internship"

    ld = f.json_ld((FIX / "freshteam_detail.html").read_text())
    job = f.to_job(links[1], "nxtwave", "NxtWave", ld)
    assert job.location == "Hyderabad, India"
    assert location_kind(f.to_job(links[0], "nxtwave", "NxtWave", None).location) == "remote_india"
    assert job.url == "https://nxtwave.freshteam.com/jobs/7_pFH0qaUiOm/associate-technical-content-developer"
    assert job.posted_at == datetime(2026, 1, 27, 12, 47, 36, tzinfo=UTC)
    assert job.description.startswith("Type: Internship\n\nAs a Associate Instructor")
    assert "&lt;" not in job.description


async def test_freshteam_gone_site():
    from app.sources import freshteam as f

    page = b"<html><h1>We couldn't find what you were looking for</h1></html>"
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=page))) as client:
        with pytest.raises(SourceError, match="shutting down"):
            await f.fetch(client, "tazapay", "Tazapay")


def test_workday_known_india_id_wins_over_odd_names():
    from app.sources import workday

    redhat = [{"facetParameter": "a", "values": [{"descriptor": "India", "id": workday.INDIA_ID}]}]
    assert workday.india_filter(redhat) == {"a": [workday.INDIA_ID]}
