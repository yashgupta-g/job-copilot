"""Contacts: people and HR inboxes at companies you apply to.

Where they come from (all free, nothing logs in to LinkedIn / Naukri):
- linkedin_csv: your own Connections.csv from LinkedIn "Get a copy of your data".
- extension:    hiring team / a profile on a page you have open, saved by your click.
- yc:           founders listed on the public YC jobs page we already fetch.
- jd_text:      HR emails written in job descriptions we already have.
- website:      HR emails on a company website you ask us to scan (app/site_scan.py).
- manual:       typed by you.

`contact_key` keeps one row per person across sources.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from urllib.parse import unquote, urlsplit

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app import models as m
from app.textnorm import norm, norm_company

FREE_MAIL = {
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "outlook.com", "hotmail.com",
    "live.com", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com", "rediffmail.com",
    "zoho.com", "ymail.com",
}
# Hosts that are never a company's own mail domain (ATS, job boards, social sites).
NOT_COMPANY_HOSTS = (
    "linkedin.com", "naukri.com", "ycombinator.com", "workatastartup.com", "greenhouse.io",
    "lever.co", "ashbyhq.com", "workable.com", "notion.site", "notion.so", "google.com",
    "github.com", "github.io", "medium.com", "wellfound.com", "angel.co", "himalayas.app",
    "jobicy.com", "remoteok.com", "remotive.com", "keka.com", "darwinbox.in", "zohorecruit.com",
    "freshteam.com", "myworkdayjobs.com", "smartrecruiters.com", "twitter.com", "x.com",
    "instagram.com", "facebook.com", "youtube.com", "bit.ly", "typeform.com", "forms.gle",
)
# Inboxes that are about hiring.
_HR_LOCAL = re.compile(
    r"^(careers?|jobs?|hr|hiring|recruit\w*|talent\w*|people|ta|humanresources|human\.resources"
    r"|work|joinus|join|apply|resume|cv|internships?|campus|hr[._-]?\w+|\w+[._-]?(hr|careers|jobs|hiring|talent|recruiting))$"
)
# Inboxes that are never a hiring contact (legal boilerplate in most US job posts).
_BLOCK_LOCAL = re.compile(
    r"(privacy|security|legal|dpo|gdpr|accommodat|accessib|benefit|support|no-?reply|abuse|press"
    r"|media|sales|billing|compliance|ethics|investor|^ir$|^cx$|fraud|unsubscribe|payroll|eeo"
    r"|disabilit|ombuds|whistle|example|test)"
)
_EMAIL = re.compile(r"(?<![\w.+-])([A-Za-z0-9][A-Za-z0-9._%+-]{0,63}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24})")
_LI_SLUG = re.compile(r"linkedin\.com/in/([^/?#]+)", re.IGNORECASE)


# ------------------------------------------------------------- helpers ----


def linkedin_slug(url: str | None) -> str | None:
    if not url:
        return None
    mt = _LI_SLUG.search(url)
    if not mt:
        return None
    return unquote(mt.group(1)).strip().lower() or None


def clean_profile_url(url: str | None) -> str | None:
    """http(s) only. LinkedIn profiles become https://www.linkedin.com/in/<slug>/."""
    if not url:
        return None
    url = url.strip()
    if not url.lower().startswith(("http://", "https://")):
        return None
    slug = linkedin_slug(url)
    return f"https://www.linkedin.com/in/{slug}/" if slug else url[:2000]


def clean_email(email: str | None) -> str | None:
    if not email:
        return None
    email = email.strip().strip(".,;:<>()[]\"'").lower()
    return email if _EMAIL.fullmatch(email) else None


def domain_of(url_or_email: str | None) -> str | None:
    """Mail domain from a website URL or an email. None for job boards / social sites."""
    if not url_or_email:
        return None
    s = url_or_email.strip().lower()
    if "@" in s and "/" not in s:
        host = s.rsplit("@", 1)[1]
    else:
        if "://" not in s:
            s = "https://" + s
        host = urlsplit(s).hostname or ""
    host = host.removeprefix("www.").strip(".")
    if not host or "." not in host:
        return None
    if any(host == h or host.endswith("." + h) for h in NOT_COMPANY_HOSTS):
        return None
    return host


def contact_key(name: str, company: str | None, profile_url: str | None, email: str | None) -> str:
    slug = linkedin_slug(profile_url)
    if slug:
        return f"li:{slug}"[:400]
    if email:
        return f"email:{email.lower()}"[:400]
    if profile_url:
        return f"url:{profile_url.lower().rstrip('/')}"[:400]
    return f"name:{norm(name)}|{norm_company(company or '')}"[:400]


_RELATION_RULES = (
    ("recruiter", re.compile(r"\b(recruit\w*|talent acquisition|talent partner|sourcer|sourcing|headhunt\w*|ta (lead|partner|specialist|manager))\b")),
    ("hr", re.compile(r"\b(hr|hrbp|human resources?|people (ops|operations|partner|team)|people and culture|chief people)\b")),
    ("founder", re.compile(r"\b(co ?founder|founder|ceo)\b")),
    ("hiring_manager", re.compile(r"\b(engineering manager|head of|director|vp|vice president|cto|chief technology|tech lead|team lead|manager)\b")),
)


def guess_relation(title: str | None) -> str:
    t = norm(title).replace("co founder", "cofounder").replace("cofounder", "co founder")
    for rel, rx in _RELATION_RULES:
        if rx.search(t):
            return rel
    return "employee"


def split_name(name: str) -> tuple[str, str]:
    """'Dr. Priya K. Sharma, PhD' -> ('priya', 'sharma'). Letters only, lower case."""
    base = name.split(",")[0]
    base = re.sub(r"\(.*?\)", " ", base)
    base = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode()
    words = [w for w in base.lower().split() if w.rstrip(".") not in ("dr", "mr", "ms", "mrs", "prof")]
    parts = [re.sub(r"[^a-z]", "", w) for w in words]
    parts = [p for p in parts if len(p) > 1]  # drop initials like "K."
    if not parts:
        return "", ""
    return parts[0], parts[-1] if len(parts) > 1 else ""


class CompanyIndex:
    """norm_company(name) -> company id, loaded once per request / run."""

    def __init__(self) -> None:
        self._by_key: dict[str, uuid.UUID] | None = None

    async def get(self, session: AsyncSession, name: str | None) -> uuid.UUID | None:
        if not name:
            return None
        if self._by_key is None:
            rows = await session.execute(
                select(m.Company.id, m.Company.name, m.Company.watch).order_by(m.Company.watch)
            )
            # watched companies win when two rows share a name (later rows overwrite)
            self._by_key = {norm_company(n): cid for cid, n, _ in rows.all()}
        return self._by_key.get(norm_company(name))


async def upsert_contact(
    session: AsyncSession,
    *,
    name: str,
    source: str,
    title: str | None = None,
    company: str | None = None,
    company_id: uuid.UUID | None = None,
    profile_url: str | None = None,
    email: str | None = None,
    email_status: str | None = None,
    phone: str | None = None,
    relation: str | None = None,
    is_connection: bool = False,
    connected_on: date | None = None,
    notes: str | None = None,
    companies: CompanyIndex | None = None,
) -> tuple[m.Contact, bool]:
    """Insert or update one contact. Returns (contact, is_new). Never overwrites your status,
    notes, or a known email; only fills gaps and refreshes title / company."""
    name = " ".join(name.split())[:200] or (email or "Unknown")
    profile_url = clean_profile_url(profile_url)
    email = clean_email(email)
    title = (" ".join(title.split())[:300] or None) if title else None
    company = (" ".join(company.split())[:200] or None) if company else None
    if company_id is None and companies is not None:
        company_id = await companies.get(session, company)
    key = contact_key(name, company, profile_url, email)

    c = (await session.execute(select(m.Contact).where(m.Contact.contact_key == key))).scalar_one_or_none()
    if c is None and email:
        # Same person saved earlier by email only (e.g. from a job post), now with a profile.
        c = (
            await session.execute(select(m.Contact).where(m.Contact.email == email).limit(1))
        ).scalar_one_or_none()
    if c is None:
        c = m.Contact(
            id=uuid.uuid4(),
            contact_key=key,
            name=name,
            title=title,
            company_name=company,
            company_key=norm_company(company) if company else None,
            company_id=company_id,
            profile_url=profile_url,
            email=email,
            email_status=(email_status or "known") if email else None,
            email_domain=domain_of(email) if email and domain_of(email) not in FREE_MAIL else None,
            email_candidates=[],
            phone=phone,
            relation=relation or guess_relation(title),
            source=source,
            is_connection=is_connection,
            connected_on=connected_on,
            status="new",
            notes=notes,
        )
        session.add(c)
        await session.flush()
        return c, True

    if title:
        c.title = title
    if company and (company != c.company_name):
        c.company_name, c.company_key = company, norm_company(company)
        c.company_id = company_id
    elif company_id and not c.company_id:
        c.company_id = company_id
    if profile_url and not c.profile_url:
        c.profile_url = profile_url
    if email and c.email_status != "known":
        c.email, c.email_status = email, email_status or "known"
        d = domain_of(email)
        if d and d not in FREE_MAIL:
            c.email_domain = d
    if phone:
        c.phone = phone
    if is_connection:
        c.is_connection = True
    if connected_on:
        c.connected_on = connected_on
    if relation and c.relation in ("other", "employee"):
        c.relation = relation
    if notes and not c.notes:
        c.notes = notes
    await session.flush()
    return c, False


async def link_contact_job(session: AsyncSession, contact_id: uuid.UUID, job_id: uuid.UUID) -> None:
    await session.execute(
        insert(m.ContactJob)
        .values(id=uuid.uuid4(), contact_id=contact_id, job_id=job_id, role="hiring_team")
        .on_conflict_do_nothing(constraint="uq_contact_jobs_pair")
    )


# --------------------------------------------------- LinkedIn CSV import ----


@dataclass
class ImportReport:
    rows: int = 0
    new: int = 0
    updated: int = 0
    skipped: int = 0
    saved: list[m.Contact] = field(default_factory=list)


def _parse_connected_on(s: str | None) -> date | None:
    s = (s or "").strip()
    for fmt in ("%d %b %Y", "%d %B %Y", "%m/%d/%y", "%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def parse_linkedin_csv(text: str) -> list[dict]:
    """Connections.csv starts with a few 'Notes:' lines, then the header row:
    First Name, Last Name, URL, Email Address, Company, Position, Connected On."""
    text = text.lstrip("﻿")
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines) if ln.lower().startswith("first name")), None)
    if start is None:
        raise ValueError(
            "This does not look like LinkedIn Connections.csv (no 'First Name' header row)."
        )
    reader = csv.DictReader(io.StringIO("\n".join(lines[start:])))
    out = []
    for row in reader:
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        out.append(
            {
                "name": f"{r.get('first name', '')} {r.get('last name', '')}".strip(),
                "profile_url": r.get("url") or None,
                "email": r.get("email address") or None,
                "company": r.get("company") or None,
                "title": r.get("position") or None,
                "connected_on": _parse_connected_on(r.get("connected on")),
            }
        )
    return out


async def import_linkedin_csv(session: AsyncSession, text: str) -> ImportReport:
    rows = parse_linkedin_csv(text)
    report = ImportReport(rows=len(rows))
    companies = CompanyIndex()
    for r in rows:
        if not r["name"] or not (r["profile_url"] or r["company"]):
            report.skipped += 1  # people who hid their details from exports
            continue
        _, is_new = await upsert_contact(
            session,
            name=r["name"],
            source="linkedin_csv",
            title=r["title"],
            company=r["company"],
            profile_url=r["profile_url"],
            email=r["email"],
            is_connection=True,
            connected_on=r["connected_on"],
            companies=companies,
        )
        if is_new:
            report.new += 1
        else:
            report.updated += 1
    return report


# ------------------------------------------------- LinkedIn list pages ----

# "SDE-2 at Razorpay | ex-Amazon" -> "Razorpay". Stops at the usual headline separators.
_AT_COMPANY = re.compile(r"(?:^|\s)(?:at|@)\s*([^|•·,;/()\n]+)", re.IGNORECASE)
_HIDDEN_NAME = re.compile(r"^linkedin member$", re.IGNORECASE)


def company_from_headline(*texts: str | None) -> str | None:
    """First ' at X' / ' @ X' in the given texts (search 'Current:' line first, then headline)."""
    for text in texts:
        if not text:
            continue
        text = re.sub(r"^\s*current\s*:\s*", "", text, flags=re.IGNORECASE)
        mt = _AT_COMPANY.search(text)
        if mt:
            company = re.split(r"\s+[-–]\s+", mt.group(1))[0].strip(" .")
            if 1 < len(company) <= 200:
                return company
    return None


async def save_page_people(session: AsyncSession, page: str, people: Iterable[dict]) -> ImportReport:
    """People the user saw on a LinkedIn connections / search / company page (read on click by
    the extension). Same upsert as everything else, so saving a page twice changes nothing."""
    people = list(people)
    report = ImportReport(rows=len(people))
    companies = CompanyIndex()
    for p in people:
        if _HIDDEN_NAME.match(p["name"]) or not linkedin_slug(p["profile_url"]):
            report.skipped += 1  # out-of-network people LinkedIn hides
            continue
        connection = page == "connections" or p.get("degree") == "1st"
        c, is_new = await upsert_contact(
            session,
            name=p["name"],
            source="extension",
            title=p.get("headline") or p.get("current"),
            company=p.get("company") or company_from_headline(p.get("current"), p.get("headline")),
            profile_url=p["profile_url"],
            is_connection=connection,
            connected_on=p.get("connected_on"),
            companies=companies,
        )
        report.saved.append(c)
        if is_new:
            report.new += 1
        else:
            report.updated += 1
    return report


# ------------------------------------------------------ emails in text ----


def is_hr_local(local: str) -> bool:
    return bool(_HR_LOCAL.match(local.lower()))


def is_blocked_local(local: str) -> bool:
    return bool(_BLOCK_LOCAL.search(local.lower()))


def extract_emails(text: str | None) -> list[str]:
    seen: list[str] = []
    for raw in _EMAIL.findall(text or ""):
        e = clean_email(raw)
        if e and e not in seen:
            seen.append(e)
    return seen


def _domain_fits_company(domain: str, company: str) -> bool:
    """Third-party addresses (an agency, a disability org) are skipped: the company name
    must show up in the mail domain. 'Sarvam AI' fits 'sarvam.ai'."""
    words = [w for w in norm_company(company).split() if len(w) >= 3 and w not in ("the", "and")]
    flat = domain.replace("-", "")
    return any(w in flat for w in words) or norm_company(company).replace(" ", "") in flat


def _name_from_local(local: str) -> str | None:
    parts = [p for p in re.split(r"[._-]", local) if p.isalpha() and len(p) > 1]
    return " ".join(p.capitalize() for p in parts) if len(parts) >= 2 else None


def hiring_emails_in(text: str | None, company: str) -> list[tuple[str, str, str]]:
    """(email, name, relation) for hiring contacts written in a job post."""
    out = []
    for e in extract_emails(text):
        local, domain = e.rsplit("@", 1)
        if domain in FREE_MAIL or is_blocked_local(local) or not _domain_fits_company(domain, company):
            continue
        if is_hr_local(local):
            out.append((e, e, "hr"))
        elif person := _name_from_local(local):
            out.append((e, person, "recruiter"))  # Assumption: a person's email in a JD is the recruiter
    return out


async def scan_job_emails(session: AsyncSession, job_ids: Iterable[uuid.UUID] | None = None) -> int:
    """Save hiring emails found in job descriptions (all open jobs, or only `job_ids`).
    One contact per address, however many posts repeat it. Returns how many are new."""
    q = select(m.Job.title, m.Job.company_name, m.Job.company_id, m.Job.description).where(
        m.Job.description.contains("@")
    )
    if job_ids is not None:
        ids = list(job_ids)
        if not ids:
            return 0
        q = q.where(m.Job.id.in_(ids))
    else:
        q = q.where(m.Job.is_open.is_(True))
    found: dict[str, tuple[str, str, str, uuid.UUID | None, str]] = {}
    for title, company, company_id, desc in (await session.execute(q)).all():
        for email, name, relation in hiring_emails_in(desc, company):
            found.setdefault(email, (name, relation, company, company_id, title))
    if not found:
        return 0
    have = set(
        (await session.execute(select(m.Contact.email).where(m.Contact.email.in_(list(found))))).scalars()
    )
    new = 0
    for email, (name, relation, company, company_id, title) in found.items():
        if email in have:
            continue
        await upsert_contact(
            session,
            name=name,
            source="jd_text",
            company=company,
            company_id=company_id,
            email=email,
            relation=relation,
            notes=f"Email written in the job post: {title}"[:500],
        )
        new += 1
    return new


# ------------------------------------------------------------ YC founders ----


async def save_yc_founders(session: AsyncSession, company: m.Company, info: dict) -> int:
    """Founders + website from the YC jobs page (same request as the jobs, nothing extra)."""
    website = (info.get("website") or "").strip()
    if website.lower().startswith(("http://", "https://")) and company.website != website:
        company.website = website[:2000]
    new = 0
    for f in info.get("founders") or []:
        name = (f.get("full_name") or "").strip()
        if not name or f.get("is_active") is False:
            continue
        url = f.get("linkedin_url") or ""
        _, is_new = await upsert_contact(
            session,
            name=name,
            source="yc",
            title=(f.get("title") or "Founder"),
            company=company.name,
            company_id=company.id,
            profile_url=url if linkedin_slug(url) else None,
            relation="founder",
        )
        new += is_new
    return new
