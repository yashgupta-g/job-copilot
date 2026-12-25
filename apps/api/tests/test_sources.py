import json
from pathlib import Path

from app.ingest import dedupe_hash
from app.sources import ashby, greenhouse, lever
from app.sources.base import html_to_text

FIX = Path(__file__).parent / "fixtures"


def _load(name: str):
    return json.loads((FIX / name).read_text())


def test_greenhouse_parse_real_shape():
    jobs = greenhouse.parse(_load("greenhouse.json"), "Groww")
    assert len(jobs) == 2
    j = jobs[0]
    assert j.source == "greenhouse"
    assert j.external_id.isdigit()
    assert j.url.startswith("https://")
    assert j.location and "India" in j.location
    assert j.posted_at is not None and j.posted_at.tzinfo is not None
    # double-escaped HTML must come out as clean text
    assert "<" not in j.description and "&lt;" not in j.description
    assert "About Groww" in j.description
    assert "content" not in j.raw


def test_lever_parse_real_shape():
    jobs = lever.parse(_load("lever.json"), "CRED")
    assert len(jobs) == 2
    j = jobs[0]
    assert j.source == "lever"
    assert j.company_name == "CRED"
    assert j.url.startswith("https://jobs.lever.co/cred/")
    assert j.location == "tamil nadu"
    assert j.posted_at is not None and j.posted_at.year >= 2024
    assert "what will you do:" in j.description  # list headings are kept
    assert "<li>" not in j.description


def test_ashby_parse_skips_unlisted():
    jobs = ashby.parse(_load("ashby.json"), "Ramp")
    ids = [j.external_id for j in jobs]
    assert "hidden-1" not in ids
    assert len(jobs) == 2
    assert jobs[0].title == "Software Engineer, Security, Cloud"  # whitespace trimmed
    assert "New York" in jobs[0].location and "Remote (US)" in jobs[0].location


def test_parsers_tolerate_garbage():
    assert greenhouse.parse({"oops": 1}, "X") == []
    assert lever.parse({"ok": False}, "X") == []
    assert ashby.parse([], "X") == []


def test_html_to_text_lists_and_entities():
    out = html_to_text("<p>Hi&nbsp;there</p><ul><li>One</li><li>Two</li></ul><script>x()</script>")
    assert out == "Hi there\n\n• One\n\n• Two"


def test_dedupe_same_job_across_spellings():
    a = dedupe_hash("Groww", "Backend Engineer", "Bangalore, India")
    b = dedupe_hash("Groww Pvt Ltd", "backend  engineer", "Bengaluru")
    assert a == b


def test_dedupe_differs_on_title_or_city():
    base = dedupe_hash("Groww", "Backend Engineer", "Bengaluru")
    assert base != dedupe_hash("Groww", "Frontend Engineer", "Bengaluru")
    assert base != dedupe_hash("Groww", "Backend Engineer", "Pune")


def test_greenhouse_uses_offices_when_location_has_no_place():
    from app.sources.greenhouse import _location

    assert _location({"location": {"name": "Hybrid"}, "offices": [{"name": "Amsterdam"}]}) == "Hybrid, Amsterdam"
    assert _location({"location": {"name": ""}, "offices": [{"name": "Pune"}]}) == "Pune"
    assert _location({"location": {"name": "Bengaluru"}, "offices": [{"name": "Pune"}]}) == "Bengaluru"
    assert _location({"location": None}) is None
