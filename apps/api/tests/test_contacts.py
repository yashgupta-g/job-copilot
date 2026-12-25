"""Contacts: LinkedIn CSV import, hiring team capture, HR emails in job posts, email guesser."""

from __future__ import annotations

import pytest

from app.contacts import (
    clean_profile_url,
    contact_key,
    domain_of,
    guess_relation,
    hiring_emails_in,
    parse_linkedin_csv,
    split_name,
)
from app.email_finder import candidates, detect_pattern

CSV = """Notes:
"When exporting your connection data, you may notice that some of the email addresses are missing."

First Name,Last Name,URL,Email Address,Company,Position,Connected On
Priya,Sharma,https://www.linkedin.com/in/Priya-Sharma-12ab,priya.sharma@groww.in,Groww,Talent Acquisition Partner,15 Dec 2024
Rahul,Verma,https://www.linkedin.com/in/rahulv,,Groww Pvt Ltd,Senior Software Engineer,03 Jan 2025
Hidden,,,,,,01 Feb 2025
"""


def test_parse_linkedin_csv_skips_notes_and_reads_dates():
    rows = parse_linkedin_csv(CSV)
    assert len(rows) == 3
    assert rows[0]["name"] == "Priya Sharma" and rows[0]["email"] == "priya.sharma@groww.in"
    assert rows[0]["connected_on"].isoformat() == "2024-12-15"
    assert rows[1]["email"] is None


def test_parse_linkedin_csv_rejects_other_files():
    with pytest.raises(ValueError):
        parse_linkedin_csv("name,email\na,b\n")


@pytest.mark.parametrize(
    ("title", "rel"),
    [
        ("Talent Acquisition Partner", "recruiter"),
        ("Technical Recruiter at Zeta", "recruiter"),
        ("HR Business Partner", "hr"),
        ("Co-Founder & CTO", "founder"),
        ("Engineering Manager, Payments", "hiring_manager"),
        ("SDE 2", "employee"),
        (None, "employee"),
    ],
)
def test_guess_relation(title, rel):
    assert guess_relation(title) == rel


def test_names_urls_keys():
    assert split_name("Dr. Priya K. Sharma, PhD") == ("priya", "sharma")
    assert split_name("José Núñez") == ("jose", "nunez")
    assert split_name("Madonna") == ("madonna", "")
    assert clean_profile_url("https://in.linkedin.com/in/Priya-Sharma-12ab?trk=x") == (
        "https://www.linkedin.com/in/priya-sharma-12ab/"
    )
    assert clean_profile_url("javascript:alert(1)") is None
    assert contact_key("P", "Groww", "https://www.linkedin.com/in/p1/", "p@x.com") == "li:p1"
    assert contact_key("P", "Groww", None, "P@X.com") == "email:p@x.com"
    assert contact_key("Priya S", "Groww Pvt Ltd", None, None) == "name:priya s|groww"


def test_domain_of_skips_job_boards():
    assert domain_of("https://www.sarvam.ai/careers") == "sarvam.ai"
    assert domain_of("hr@cloudflare.com") == "cloudflare.com"
    assert domain_of("https://jobs.lever.co/zeta") is None
    assert domain_of("https://www.ycombinator.com/companies/x") is None


def test_hiring_emails_in_job_posts():
    text = (
        "Need accommodation? Email accommodations@airbnb.com. Privacy: privacy@airbnb.com. "
        "Send your CV to careers@airbnb.com or reach jane.doe@airbnb.com. "
        "Partner: help@employ-ability.org.uk, personal mail x.y@gmail.com"
    )
    got = hiring_emails_in(text, "Airbnb")
    assert got == [("careers@airbnb.com", "careers@airbnb.com", "hr"),
                   ("jane.doe@airbnb.com", "Jane Doe", "recruiter")]
    assert hiring_emails_in("mail hiring@sarvam.ai", "Sarvam AI") == [
        ("hiring@sarvam.ai", "hiring@sarvam.ai", "hr")
    ]


def test_email_patterns():
    assert detect_pattern("Priya Sharma", "priya.sharma@groww.in") == "first.last"
    assert detect_pattern("Priya Sharma", "psharma@groww.in") == "flast"
    assert detect_pattern("Priya Sharma", "ps.team@groww.in") is None
    c = candidates("Rahul Verma", "groww.in", preferred="flast")
    assert c[0] == "rverma@groww.in" and "rahul.verma@groww.in" in c
    assert candidates("Madonna", "x.com") == ["madonna@x.com"]


def test_yc_parse_keeps_company_block():
    import html
    import json

    from app.sources import yc

    data = {"props": {"jobPostings": [{"id": 1, "title": "SDE", "url": "/companies/a/jobs/1"}],
                      "company": {"website": "https://a.dev", "founders": [
                          {"full_name": "A B", "title": None, "is_active": True,
                           "linkedin_url": "https://www.linkedin.com/in/ab", "avatar_thumb_url": "x"}]}}}
    page = f'<div data-page="{html.escape(json.dumps(data))}"></div>'
    jobs = yc.parse(page, "A")
    assert len(jobs) == 1 and jobs.company["website"] == "https://a.dev"
    assert jobs.company["founders"][0] == {"full_name": "A B", "title": None,
                                           "linkedin_url": "https://www.linkedin.com/in/ab",
                                           "is_active": True}


# ------------------------------------------------------------------ DB ----


async def test_import_twice_updates_and_keeps_your_edits(session):
    from sqlalchemy import func, select

    from app import models as m
    from app.contacts import import_linkedin_csv

    session.add(m.Company(name="Groww", ats="greenhouse", ats_slug="groww"))
    await session.flush()
    r1 = await import_linkedin_csv(session, CSV)
    assert (r1.rows, r1.new, r1.updated, r1.skipped) == (3, 2, 0, 1)

    priya = (await session.execute(select(m.Contact).where(m.Contact.name == "Priya Sharma"))).scalar_one()
    assert priya.relation == "recruiter" and priya.is_connection and priya.company_id is not None
    assert priya.email_status == "known" and priya.email_domain == "groww.in"
    priya.status, priya.notes = "messaged", "asked for referral"
    await session.flush()

    r2 = await import_linkedin_csv(session, CSV.replace("Talent Acquisition Partner", "TA Lead"))
    assert (r2.new, r2.updated) == (0, 2)
    await session.refresh(priya)
    assert priya.title == "TA Lead" and priya.status == "messaged" and priya.notes == "asked for referral"
    assert (await session.execute(select(func.count(m.Contact.id)))).scalar_one() == 2


async def test_find_email_learns_company_pattern(session, monkeypatch):
    from sqlalchemy import select

    from app import email_finder
    from app import models as m
    from app.contacts import import_linkedin_csv

    async def fake_mx(domain):
        return True

    monkeypatch.setattr(email_finder, "has_mx", fake_mx)
    await import_linkedin_csv(session, CSV)
    rahul = (await session.execute(select(m.Contact).where(m.Contact.name == "Rahul Verma"))).scalar_one()
    r = await email_finder.find_email(session, rahul)
    # Priya's known email at the same company teaches the first.last pattern and the domain.
    assert r.domain == "groww.in" and r.pattern == "first.last"
    assert rahul.email == "rahul.verma@groww.in" and rahul.email_status == "pattern"


async def test_capture_saves_hiring_team_and_job_contacts(session):
    from sqlalchemy import select

    from app import models as m
    from app.capture import capture
    from app.contacts import import_linkedin_csv
    from app.main import job_contacts
    from app.schemas import CaptureIn

    await import_linkedin_csv(session, CSV)
    data = CaptureIn(
        source="linkedin", url="https://www.linkedin.com/jobs/view/4012345678/", external_id="4012345678",
        title="Backend Engineer", company="Groww", location="Bengaluru",
        description="Questions? write to careers@groww.in",
        people=[{"name": "Anita Rao", "title": "Engineering Manager",
                 "profile_url": "https://www.linkedin.com/in/anitarao"},
                {"name": "Priya Sharma", "profile_url": "https://www.linkedin.com/in/priya-sharma-12ab"}],
    )
    _, job, saved = await capture(session, data)
    assert saved == 2
    anita = (await session.execute(select(m.Contact).where(m.Contact.name == "Anita Rao"))).scalar_one()
    assert anita.relation == "hiring_manager" and anita.source == "extension"
    # careers@groww.in from the JD: Groww's domain fits the company name.
    assert (await session.execute(select(m.Contact).where(m.Contact.email == "careers@groww.in"))).scalar_one()

    people = await job_contacts(job.id, session)
    links = [(p.name, p.link) for p in people]
    # Hiring team first (your connection Priya before Anita), then others at Groww.
    assert links[:2] == [("Priya Sharma", "hiring_team"), ("Anita Rao", "hiring_team")]
    assert ("Rahul Verma", "same_company") in links


async def test_save_yc_founders(session):
    from sqlalchemy import select

    from app import models as m
    from app.contacts import save_yc_founders

    c = m.Company(name="Agape", ats="yc", ats_slug="agape", origin="yc")
    session.add(c)
    await session.flush()
    info = {"website": "https://www.getdailyagape.com", "founders": [
        {"full_name": "Kadie O", "title": None, "linkedin_url": "https://www.linkedin.com/in/kadie", "is_active": True},
        {"full_name": "Ron R", "title": None, "linkedin_url": "https://scholar.google.com/x", "is_active": True},
        {"full_name": "Gone G", "title": None, "linkedin_url": "", "is_active": False},
    ]}
    assert await save_yc_founders(session, c, info) == 2
    assert await save_yc_founders(session, c, info) == 0  # second fetch: no duplicates
    assert c.website == "https://www.getdailyagape.com"
    rows = (await session.execute(select(m.Contact).order_by(m.Contact.name))).scalars().all()
    assert [(x.name, x.relation, x.profile_url) for x in rows] == [
        ("Kadie O", "founder", "https://www.linkedin.com/in/kadie/"),
        ("Ron R", "founder", None),
    ]


# ------------------------------------------------- LinkedIn list pages ----


@pytest.mark.parametrize(
    ("current", "headline", "company"),
    [
        (None, "SDE-2 at Razorpay | ex-Amazon", "Razorpay"),
        (None, "Talent Acquisition @Zeta • Hiring for SDE", "Zeta"),
        ("Current: Engineering Manager at Groww - Bengaluru", "Building things", "Groww"),
        (None, "Full Stack Developer | React | Node", None),
    ],
)
def test_company_from_headline(current, headline, company):
    from app.contacts import company_from_headline

    assert company_from_headline(current, headline) == company


def test_page_people_schema_rejects_non_profiles():
    from pydantic import ValidationError

    from app.schemas import PagePeopleIn

    ok = PagePeopleIn(page="search", people=[{"name": " Asha  R ", "profile_url": "https://www.linkedin.com/in/asha-r/"}])
    assert ok.people[0].name == "Asha R"
    with pytest.raises(ValidationError):
        PagePeopleIn(page="search", people=[{"name": "X", "profile_url": "https://www.linkedin.com/company/zeta/"}])
    with pytest.raises(ValidationError):
        PagePeopleIn(page="search", people=[])


async def test_save_page_people_twice_no_duplicates(session):
    from datetime import date

    from sqlalchemy import select

    from app import models as m
    from app.contacts import save_page_people

    session.add(m.Company(name="Groww", ats="greenhouse", ats_slug="groww"))
    await session.flush()
    people = [
        {"name": "Asha Rao", "headline": "Talent Acquisition at Groww | Hiring", "profile_url":
         "https://www.linkedin.com/in/asha-rao/", "degree": "2nd"},
        {"name": "Vikram S", "headline": "Engineering Manager", "current": "Current: Engineering Manager at Zeta",
         "profile_url": "https://www.linkedin.com/in/vikram-s?miniProfileUrn=x", "degree": "1st"},
        {"name": "LinkedIn Member", "headline": "Recruiter", "profile_url": "https://www.linkedin.com/in/ACoAAB123/"},
    ]
    r1 = await save_page_people(session, "search", people)
    assert (r1.rows, r1.new, r1.updated, r1.skipped) == (3, 2, 0, 1)
    rows = {c.name: c for c in (await session.execute(select(m.Contact))).scalars()}
    asha, vikram = rows["Asha Rao"], rows["Vikram S"]
    assert asha.relation == "recruiter" and asha.company_name == "Groww" and asha.company_id is not None
    assert not asha.is_connection and vikram.is_connection
    assert vikram.company_name == "Zeta" and vikram.profile_url == "https://www.linkedin.com/in/vikram-s/"

    # Same people seen again on the connections page: updated, now connections, with a date.
    again = [{**people[0], "degree": None, "connected_on": date(2026, 12, 1)}]
    r2 = await save_page_people(session, "connections", again)
    assert (r2.new, r2.updated) == (0, 1)
    await session.refresh(asha)
    assert asha.is_connection and asha.connected_on == date(2026, 12, 1)
    assert len((await session.execute(select(m.Contact))).scalars().all()) == 2


# ------------------------------------------- phone + emails for many ----


def test_phone_cleaning():
    from pydantic import ValidationError

    from app.schemas import ContactIn, ContactPatch

    assert ContactIn(name="A", phone="+91 98765  43210 (Mobile)").phone == "+91 98765 43210"
    assert ContactPatch(phone="  ").phone is None
    with pytest.raises(ValidationError):
        ContactIn(name="A", phone="call me maybe")
    with pytest.raises(ValidationError):
        ContactIn(name="A", phone="12-34")


async def test_guess_domain_tries_tlds_in_order(monkeypatch):
    from app import email_finder

    asked = []

    async def fake_mx(domain):
        asked.append(domain)
        return domain == "razorpay.in"

    monkeypatch.setattr(email_finder, "has_mx", fake_mx)
    assert await email_finder.guess_domain("Razorpay Software Pvt Ltd") == "razorpay.in"
    assert asked == ["razorpay.com", "razorpay.in"]
    assert await email_finder.guess_domain("HP") is None  # too short to guess safely


async def test_bulk_save_with_find_emails(session, monkeypatch):
    from app import email_finder
    from app.contacts import save_page_people

    async def fake_mx(domain):
        return domain in ("razorpay.com",)

    monkeypatch.setattr(email_finder, "has_mx", fake_mx)
    report = await save_page_people(session, "search", [
        {"name": "Asha Rao", "headline": "TA at Razorpay", "profile_url": "https://www.linkedin.com/in/asha-rao/"},
        {"name": "Om T", "headline": "Engineer at Qqzzxx", "profile_url": "https://www.linkedin.com/in/om-t/"},
        {"name": "No Co", "headline": "Student", "profile_url": "https://www.linkedin.com/in/no-co/"},
    ])
    r = await email_finder.find_emails(session, report.saved)
    assert (r.checked, r.found, r.no_domain, r.no_mx) == (3, 1, 2, 0)
    asha = report.saved[0]
    assert asha.email == "asha.rao@razorpay.com" and asha.email_status == "guess"
    assert asha.email_domain == "razorpay.com" and "arao@razorpay.com" in asha.email_candidates

    # A known email is never replaced by a guess.
    asha.email, asha.email_status = "asha@razorpay.com", "known"
    r2 = await email_finder.find_emails(session, [asha])
    assert r2.checked == 0 and asha.email == "asha@razorpay.com"


async def test_personal_email_does_not_become_company_domain(session, monkeypatch):
    from app import email_finder
    from app.contacts import upsert_contact

    async def fake_mx(domain):
        return domain == "razorpay.com"

    monkeypatch.setattr(email_finder, "has_mx", fake_mx)
    await upsert_contact(session, name="Priya N", source="extension", company="Razorpay",
                         email="priya@priyan.dev")  # shared on LinkedIn, her own domain
    asha, _ = await upsert_contact(session, name="Asha Rao", source="extension", company="Razorpay")
    r = await email_finder.find_email(session, asha)
    assert r.domain == "razorpay.com" and asha.email == "asha.rao@razorpay.com"
