"""Response models. Must match docs/api-contract.md exactly (the dashboard is typed on it)."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class JobSourceRef(BaseModel):
    source: str
    url: str | None


class MatchReason(BaseModel):
    text: str
    fact_keys: list[str]  # resume facts this point relies on


Verdict = Literal["strong", "good", "stretch", "weak"]
Label = Literal["good", "maybe", "bad"]


class MatchSummary(BaseModel):
    score: float  # 0-100, sum of the rubric parts
    verdict: Verdict  # strong >= 75, good >= 60, stretch >= 40, weak
    parts: dict[str, int]  # skills / level / role / place / terms points
    reasons: list[MatchReason]
    missing_skills: list[str]
    red_flags: list[str]
    model: str
    scored_at: datetime
    current: bool  # scored with the active resume and the current prompt version
    cost_usd: float | None = None


class JobFacts(BaseModel):
    """What Claude read from the job text (jobs.normalized)."""

    role_summary: str
    must_have_skills: list[str]
    nice_to_have_skills: list[str]
    min_years: int | None
    work_mode: Literal["remote", "hybrid", "onsite", "unclear"]
    locations: list[str]
    remote_scope: str | None
    salary: str | None
    limits: list[str]


class PrefSummary(BaseModel):
    passed: bool
    matched_title: str | None = None
    location_note: str | None = None
    reasons: list[str] = []


class JobListItem(BaseModel):
    id: uuid.UUID
    title: str
    company_name: str
    company_id: uuid.UUID | None
    location: str | None
    posted_at: datetime | None
    first_seen_at: datetime
    last_seen_at: datetime
    is_open: bool
    sources: list[JobSourceRef]
    pref: PrefSummary | None = None
    role_category: str | None = None
    seniority: str | None = None
    location_kind: str | None = None
    match: MatchSummary | None = None
    label: Label | None = None  # your own verdict (for the agreement check)
    status: str | None = None


class JobDetail(JobListItem):
    description: str | None
    job_facts: JobFacts | None = None


class JobList(BaseModel):
    items: list[JobListItem]
    total: int


class CompanyOut(BaseModel):
    id: uuid.UUID
    name: str
    ats: str
    ats_slug: str | None
    careers_url: str | None
    website: str | None
    watch: bool
    last_fetched_at: datetime | None
    last_error: str | None
    open_jobs: int


class Stats(BaseModel):
    resume_versions: int
    active_resume_facts: int
    answers: int
    companies: int
    watched_companies: int
    jobs: int
    open_jobs: int
    open_jobs_pref_pass: int
    jobs_last_24h: int
    jobs_by_source: dict[str, int]
    applications: int
    last_fetch_at: datetime | None


class FetchQueued(BaseModel):
    queued: bool
    task_id: str


class LabelIn(BaseModel):
    label: Label
    note: str | None = Field(default=None, max_length=1000)


class ScoreRunIn(BaseModel):
    limit: int = Field(default=10, ge=1, le=200)


class EvalRowOut(BaseModel):
    job_id: uuid.UUID
    title: str
    company_name: str
    label: Label
    score: float | None
    verdict: Verdict | None
    agree: bool | None  # None = not scored yet


class AgreementOut(BaseModel):
    labeled: int
    scored: int  # labelled jobs that also have a score
    agreed: int
    rate: float | None  # agreed / scored
    target: float  # 0.8
    min_labels: int  # 20
    ready: bool  # enough labels and rate >= target: alerts may be built on the score
    rows: list[EvalRowOut]


class ScoringStatus(BaseModel):
    configured: bool  # ANTHROPIC_API_KEY present
    model: str
    effort: str
    prompt_version: str
    auto: bool  # SCORE_AUTO: score new fitting jobs every 2 h
    daily_limit: int
    scored_24h: int
    cost_24h_usd: float
    waiting: int  # open fitting jobs without a current score
    agreement: AgreementOut


class Facets(BaseModel):
    role: dict[str, int]
    level: dict[str, int]
    loc: dict[str, int]
    pref: dict[str, int]
    source: dict[str, int]  # every source that has jobs, count of jobs per source


class BoardOut(BaseModel):
    key: str
    name: str
    site: str
    enabled: bool
    last_fetched_at: datetime | None
    last_error: str | None
    last_count: int | None
    open_jobs: int


CaptureSource = Literal["linkedin", "naukri", "web"]


def _http_url(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    if not v:
        return None
    if not v.lower().startswith(("http://", "https://")):
        raise ValueError("must start with http:// or https://")
    return v


def _required_http_url(v: str) -> str:
    out = _http_url(v)
    if not out:
        raise ValueError("a website URL is required")
    return out


def _squash(v):
    return " ".join(v.split()) if isinstance(v, str) else v


def _blank_none(v):
    return (v.strip() or None) if isinstance(v, str) else v


def _phone(v):
    """'+91 98765 43210 (Mobile)' -> '+91 98765 43210'. Digits, spaces, + - ( ) . only."""
    if not isinstance(v, str):
        return v
    v = re.sub(r"\s*\((mobile|work|home|other)\)\s*$", "", " ".join(v.split()), flags=re.IGNORECASE)
    if not v:
        return None
    if not re.fullmatch(r"\+?[\d\s\-().]{6,40}", v) or sum(ch.isdigit() for ch in v) < 6:
        raise ValueError("not a phone number")
    return v


class PersonIn(BaseModel):
    """One person shown on a job page (hiring team / job poster)."""

    name: str = Field(min_length=1, max_length=200)
    title: str | None = Field(None, max_length=300)
    profile_url: str | None = Field(None, max_length=2000)

    _url = field_validator("profile_url")(classmethod(lambda cls, v: _http_url(v)))
    _name = field_validator("name", mode="before")(classmethod(lambda cls, v: _squash(v)))
    _title = field_validator("title", mode="before")(classmethod(lambda cls, v: _blank_none(_squash(v))))


class CaptureIn(BaseModel):
    """A job the user saved from a page they had open (browser extension)."""

    source: CaptureSource
    url: str = Field(max_length=2000)
    external_id: str | None = Field(None, max_length=300)
    title: str = Field(min_length=2, max_length=300)
    company: str = Field(min_length=1, max_length=200)
    location: str | None = Field(None, max_length=300)
    description: str | None = Field(None, max_length=60_000)
    posted_at: datetime | None = None
    people: list[PersonIn] = Field(default_factory=list, max_length=10)

    @field_validator("url")
    @classmethod
    def _http_only(cls, v: str) -> str:
        v = v.strip()
        if not v.lower().startswith(("http://", "https://")):
            raise ValueError("url must start with http:// or https://")
        return v

    @field_validator("title", "company", mode="before")
    @classmethod
    def _strip(cls, v):
        return " ".join(v.split()) if isinstance(v, str) else v

    @field_validator("location", "description", "external_id", mode="before")
    @classmethod
    def _blank_is_none(cls, v):
        return (v.strip() or None) if isinstance(v, str) else v


class CaptureOut(BaseModel):
    result: Literal["new", "merged", "updated"]  # new job / added to a job we had / seen before
    job: JobListItem
    people_saved: int = 0


# ---------------------------------------------------------- contacts ----

ContactRelation = Literal["recruiter", "hr", "hiring_manager", "founder", "employee", "other"]
ContactStatus = Literal["new", "to_contact", "messaged", "replied", "referred", "closed"]
EmailStatus = Literal["known", "pattern", "guess", "no_mx"]
ContactSource = Literal["linkedin_csv", "extension", "yc", "jd_text", "website", "manual"]


class ContactOut(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    name: str
    title: str | None
    company_name: str | None
    company_id: uuid.UUID | None
    profile_url: str | None
    email: str | None
    email_status: EmailStatus | None
    email_domain: str | None
    email_candidates: list[str]
    phone: str | None
    relation: ContactRelation
    source: ContactSource
    is_connection: bool
    connected_on: date | None
    status: ContactStatus
    notes: str | None
    last_contacted_at: datetime | None
    created_at: datetime
    updated_at: datetime


class JobContactOut(ContactOut):
    link: Literal["hiring_team", "same_company"]


class ContactCounts(BaseModel):
    status: dict[str, int]
    relation: dict[str, int]
    connections: int


class ContactList(BaseModel):
    items: list[ContactOut]
    total: int
    counts: ContactCounts


class ContactIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    title: str | None = Field(None, max_length=300)
    company: str | None = Field(None, max_length=200)
    profile_url: str | None = Field(None, max_length=2000)
    email: str | None = Field(None, max_length=320)
    phone: str | None = Field(None, max_length=60)
    relation: ContactRelation | None = None
    notes: str | None = Field(None, max_length=5000)
    source: Literal["extension", "manual"] = "manual"
    job_id: uuid.UUID | None = None

    _url = field_validator("profile_url")(classmethod(lambda cls, v: _http_url(v)))
    _phone = field_validator("phone", mode="before")(classmethod(lambda cls, v: _phone(v)))
    _name = field_validator("name", mode="before")(classmethod(lambda cls, v: _squash(v)))
    _opt = field_validator("title", "company", "email", "notes", mode="before")(
        classmethod(lambda cls, v: _blank_none(v))
    )


class ContactPatch(BaseModel):
    """Only the fields sent are changed."""

    status: ContactStatus | None = None
    notes: str | None = Field(None, max_length=5000)
    email: str | None = Field(None, max_length=320)
    email_domain: str | None = Field(None, max_length=200)
    relation: ContactRelation | None = None
    title: str | None = Field(None, max_length=300)
    company: str | None = Field(None, max_length=200)
    phone: str | None = Field(None, max_length=60)

    _phone = field_validator("phone", mode="before")(classmethod(lambda cls, v: _phone(v)))
    _opt = field_validator("notes", "email", "email_domain", "title", "company", mode="before")(
        classmethod(lambda cls, v: _blank_none(v))
    )


class ImportIn(BaseModel):
    csv: str = Field(min_length=1, max_length=10_000_000)


class PagePersonIn(BaseModel):
    """One person card the extension read from a LinkedIn list page."""

    name: str = Field(min_length=1, max_length=200)
    headline: str | None = Field(None, max_length=300)
    current: str | None = Field(None, max_length=300)
    company: str | None = Field(None, max_length=200)
    profile_url: str = Field(max_length=2000)
    degree: Literal["1st", "2nd", "3rd"] | None = None
    connected_on: date | None = None

    _name = field_validator("name", mode="before")(classmethod(lambda cls, v: _squash(v)))
    _opt = field_validator("headline", "current", "company", mode="before")(
        classmethod(lambda cls, v: _blank_none(_squash(v) if isinstance(v, str) else v))
    )

    @field_validator("profile_url")
    @classmethod
    def _linkedin_profile(cls, v: str) -> str:
        from app.contacts import linkedin_slug

        if not linkedin_slug(v):
            raise ValueError("must be a linkedin.com/in/ profile URL")
        return v


class PagePeopleIn(BaseModel):
    page: Literal["connections", "search", "company_people", "other"]
    people: list[PagePersonIn] = Field(min_length=1, max_length=200)
    find_emails: bool = False


class ImportOut(BaseModel):
    rows: int
    new: int
    updated: int
    skipped: int
    emails: int = 0


class FindEmailsIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


class FindEmailsOut(BaseModel):
    checked: int
    found: int
    no_domain: int
    no_mx: int


class FindEmailOut(BaseModel):
    contact: ContactOut
    domain: str | None
    mx: bool | None
    pattern: str | None
    note: str


class ScanSiteIn(BaseModel):
    url: str = Field(max_length=2000)
    company: str = Field(min_length=1, max_length=200)

    _url = field_validator("url")(classmethod(lambda cls, v: _required_http_url(v)))


class ScanSiteOut(BaseModel):
    pages: list[str]
    found: list[str]
    saved: int
    note: str | None
