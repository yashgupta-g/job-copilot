"""Preference filter rules. Cases come from real titles / locations seen in the DB."""

from __future__ import annotations

import pytest

from app.data_files import Preferences
from app.prefilter import PrefChecker

PREFS = Preferences(
    target_titles=[
        "AI Engineer", "Applied AI Engineer", "GenAI Engineer", "Full Stack Engineer",
        "Software Engineer", "SDE", "Frontend Engineer", "Next.js Developer", "Backend Engineer",
        "Python Developer",
    ],
    locations=["Remote India", "Gurugram", "Delhi", "Noida", "Bengaluru", "Pune"],
    years_experience=2,
    avoid_keywords=["5+ years", "bpo"],
    avoid_title_keywords=["staff", "manager", "lead", "intern", "support", "sales"],
    skip_companies=["Evil Corp Pvt Ltd"],
)
CHECK = PrefChecker(PREFS)


def run(title: str, location: str | None = "Bengaluru", description: str = "", company: str = "Zeta"):
    return CHECK.check(title=title, company=company, location=location, description=description)


@pytest.mark.parametrize(
    ("title", "matched"),
    [
        ("Software Developer, Services", "Software Engineer"),  # developer = engineer
        ("Software Engineer, Full-Stack", "Software Engineer"),  # words must be in order
        ("Fullstack Engineer, Product Team (New Grad)", "Full Stack Engineer"),
        ("Software Development Engineer 2, Frontend", "SDE"),
        ("SDE 2 Infra", "SDE"),
        ("Senior Software Engineer - Backend", "Software Engineer"),  # ties: first in prefs order
        ("Member Technical Staff - Applied AI Engineer", "Applied AI Engineer"),  # MTS is not "staff"
        ("Gen AI Engineer", "GenAI Engineer"),
        ("NextJS Developer", "Next.js Developer"),  # "nextjs" and "next js" normalize the same
        ("Next.js Developer", "Next.js Developer"),
        ("AI/ML Engineer", "AI Engineer"),  # one extra word in between is fine
        ("Backend Software Engineer", "Software Engineer"),
    ],
)
def test_title_matches(title, matched):
    r = run(title)
    assert r.passed, r.reasons
    assert r.matched_title == matched


@pytest.mark.parametrize(
    "title",
    [
        "Devops Engineer",
        "QA Engineer- 1",
        "Area Collection Manager - Manager - Lending Collections (Frontend)",
        "Technical Support Engineer II",
        "Staff Software Engineer",
        "Automation Lead Engineer",
        "Security Engineer Intern",
        "Senior Sales Engineer",
        "Customer Engineer AI/ Start Up's",  # words out of order
        "AI Security Research & Red Team Engineer",  # too far apart
        "Machine Learning Engineer II - Backend",
    ],
)
def test_titles_filtered_out(title):
    assert not run(title).passed


def test_avoid_title_is_whole_word():
    # "lead" must not hit "leading", "intern" must not hit "internal"
    assert run("Software Engineer, Internal Tools (Leading team)").passed


@pytest.mark.parametrize(
    ("location", "ok", "note"),
    [
        ("Bangalore, Karnataka", True, "Bengaluru"),
        ("Bangalore - DD", True, "Bengaluru"),
        ("Bengaluru-VTP, India", True, "Bengaluru"),
        ("Noida, Uttar Pradesh, Mumbai, Maharashtra", True, "Noida"),
        ("Delhi-NCR", True, "Delhi"),
        ("Gurgaon", True, "Gurugram"),
        ("Remote - India", True, "Remote India"),
        ("Remote", True, "Remote India"),
        ("India", True, "India, city not given"),
        (None, True, "not listed"),
        ("sf", False, None),
        ("Chennai, Tamil Nadu", False, None),
        ("United Kingdom (Remote)", False, None),
        ("Remote-US", False, None),
        ("sf, Remote (US: PST or EST)", False, None),
    ],
)
def test_locations(location, ok, note):
    r = run("Backend Engineer", location=location)
    assert r.passed is ok, r.reasons
    assert r.location_note == note


def test_remote_needs_remote_in_prefs():
    no_remote = PrefChecker(PREFS.model_copy(update={"locations": ["Pune"]}))
    r = no_remote.check(title="Backend Engineer", company="X", location="Remote", description=None)
    assert not r.passed


def test_no_locations_means_any():
    anywhere = PrefChecker(PREFS.model_copy(update={"locations": []}))
    assert anywhere.check(title="AI Engineer", company="X", location="Tokyo", description=None).passed


def test_avoid_keywords_in_description():
    r = run("Backend Engineer", description="You have 5+  years of experience")
    assert not r.passed and r.reasons == ["Mentions: 5+ years"]
    assert run("Backend Engineer", description="15+ years old company, 2+ years needed").passed


def test_must_have_and_skip_company():
    must = PrefChecker(PREFS.model_copy(update={"must_have_keywords": ["python"]}))
    assert not must.check(title="AI Engineer", company="X", location=None, description="Go").passed
    assert must.check(title="AI Engineer", company="X", location=None, description="Python").passed
    assert not run("AI Engineer", company="Evil Corp").passed


def test_all_reasons_are_reported():
    r = run("Sales Manager", location="sf", description="bpo")
    assert len(r.reasons) == 4
