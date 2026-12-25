"""Role / level / location tags, YC page parsing, YC company picking, remote abroad."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.classify import classify, location_kind, role_category, seniority
from app.data_files import Preferences
from app.prefilter import PrefChecker
from app.sources import yc
from app.yc_sync import _name_key, pick_companies

FIX = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    ("title", "role"),
    [
        ("Machine Learning Operations Engineer", "ai_ml"),  # "operations" must not make it non-eng
        ("Sales Engineer", "fde_solutions"),
        ("Account Executive, AI", "non_eng"),
        ("Senior Software Engineer - Backend", "backend"),
        ("Software Engineer, Full-Stack", "fullstack"),
        ("Product Manager - Platform Engineering", "non_eng"),
        ("Technical Support Engineer II", "fde_solutions"),
        ("Android Developer", "mobile"),
        ("Software Engineer in Test", "qa"),
        ("Software Engineer, New Grad", "software"),
        ("Audio Engineer", "software"),
        ("Senior Manager, Global Events", "non_eng"),  # no engineering word -> non_eng
        ("Renewals Specialist", "non_eng"),
        ("Senior Architect", "other"),
    ],
)
def test_role(title, role):
    assert role_category(title) == role


@pytest.mark.parametrize(
    ("title", "level"),
    [
        ("Software Engineer", "mid"),
        ("SDE 2", "mid"),
        ("QA Engineer- 1", "entry"),
        ("Software Engineer, New Grad", "entry"),
        ("Senior Backend Engineer", "senior"),
        ("Software Development Engineer III", "senior"),
        ("Staff Engineer I", "lead_staff"),
        ("Member Technical Staff - Applied AI Engineer", "mid"),  # MTS is not staff level
        ("Engineering Manager - Backend", "manager"),
        ("Associate Director, Engineering", "manager"),
        ("Fullstack Engineering Internship", "intern"),
    ],
)
def test_level(title, level):
    assert seniority(title) == level


@pytest.mark.parametrize(
    ("location", "kind"),
    [
        ("Bangalore - DD", "india"),
        ("Noida, Uttar Pradesh", "india"),
        ("Remote - India", "remote_india"),
        ("Remote", "remote_global"),
        ("Remote (US: PST or EST)", "remote_abroad"),
        ("United Kingdom (Remote)", "remote_abroad"),
        ("sf", "abroad"),
        ("Hybrid", "unknown"),
        (None, "unknown"),
    ],
)
def test_location_kind(location, kind):
    assert location_kind(location) == kind


def test_classify_bundle():
    t = classify("Senior AI Engineer", "Remote - India")
    assert (t.role_category, t.seniority, t.location_kind) == ("ai_ml", "senior", "remote_india")


def test_yc_parse_real_page():
    jobs = yc.parse((FIX / "yc_jobs.html").read_text(), "SigNoz")
    assert [j.external_id for j in jobs] == ["130870", "125754", "125751"]
    sdr, growth, backend = jobs
    assert sdr.url.startswith("https://www.ycombinator.com/companies/signoz/jobs/")
    assert growth.location == "India / Remote (US)"
    # visa line only for jobs outside India (YC marks India jobs "US citizen/visa only" too)
    assert "Visa" not in sdr.description and "Visa" not in growth.description
    assert "Visa: US citizen/visa only" in backend.description
    assert "Experience: 5+ years" in backend.description
    assert growth.posted_at is None and growth.raw["role"] == "eng"


def test_yc_parse_garbage():
    assert yc.parse("<html>no data</html>", "X") == []
    assert yc.parse('<div data-page="{not json"></div>', "X") == []


def test_pick_companies():
    items = [
        {"name": "A", "slug": "a", "isHiring": True, "regions": ["India", "South Asia"]},
        {"name": "B", "slug": "b", "isHiring": True, "regions": ["Remote", "America / Canada"]},
        {"name": "C", "slug": "c", "isHiring": True, "regions": ["America / Canada"]},
        {"name": "D", "slug": "d", "isHiring": False, "regions": ["India"]},
        {"name": "E", "slug": "e", "isHiring": True, "regions": [], "all_locations": "Pune, MH, India"},
    ]
    assert [c["slug"] for c in pick_companies(items)] == ["a", "b", "e"]
    assert _name_key("Bolna AI") == _name_key("Bolna")


def test_remote_abroad_preference():
    base = Preferences(target_titles=["Backend Engineer"], locations=["Remote India", "Pune"], years_experience=2)
    title = "Backend Engineer"
    off = PrefChecker(base).check(title=title, company="X", location="Remote (US)", description=None)
    on = PrefChecker(base.model_copy(update={"remote_abroad": True})).check(
        title=title, company="X", location="Remote (US)", description=None
    )
    assert not off.passed
    assert on.passed and on.location_note == "Remote abroad"
    # onsite abroad still fails
    assert not PrefChecker(base.model_copy(update={"remote_abroad": True})).check(
        title=title, company="X", location="London", description=None
    ).passed
