"""All tables. One file is enough for a single-user tool; split later if it grows.

Status / type columns are plain strings with CHECK constraints (not PG enums),
so adding a new value later is a one-line migration.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, IdMixin, TimestampMixin

APPLICATION_STATUSES = (
    "new",
    "shortlisted",
    "approved",
    "tailored",
    "applied",
    "interview",
    "offer",
    "rejected",
    "skipped",
)
DOCUMENT_KINDS = ("resume_pdf", "resume_html", "cover_note", "answers")
CONTACT_RELATIONS = ("recruiter", "hr", "hiring_manager", "founder", "employee", "other")
CONTACT_STATUSES = ("new", "to_contact", "messaged", "replied", "referred", "closed")
CONTACT_SOURCES = ("linkedin_csv", "extension", "yc", "jd_text", "website", "manual")
EMAIL_STATUSES = ("known", "pattern", "guess", "no_mx")


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


# ---------------------------------------------------------------- you ----


class Profile(IdMixin, TimestampMixin, Base):
    """Single row: who you are (from resume.yaml `basics`)."""

    __tablename__ = "profile"

    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(50))
    location: Mapped[str | None] = mapped_column(String(200))
    links: Mapped[dict] = mapped_column(JSONB, default=dict)


class Preferences(IdMixin, TimestampMixin, Base):
    """Single row: what jobs you want (preferences.yaml). Stored whole as JSON."""

    __tablename__ = "preferences"

    data: Mapped[dict] = mapped_column(JSONB)


class Answer(IdMixin, TimestampMixin, Base):
    """Standard answers for application forms (answers.yaml)."""

    __tablename__ = "answers"

    key: Mapped[str] = mapped_column(String(100), unique=True)
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)


class ResumeVersion(IdMixin, Base):
    """Each distinct resume.yaml content becomes a new version (by content hash)."""

    __tablename__ = "resume_versions"

    content_hash: Mapped[str] = mapped_column(String(64), unique=True)
    raw: Mapped[dict] = mapped_column(JSONB)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    loaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    facts: Mapped[list[ResumeFact]] = relationship(back_populates="version", cascade="all, delete-orphan")


class ResumeFact(IdMixin, Base):
    """One atomic true fact from your resume (a bullet, a skill, a degree).

    Tailoring may only reword / reorder these. Every tailored bullet must point
    back to a fact_key here, that is the no-fabrication guard.
    """

    __tablename__ = "resume_facts"
    __table_args__ = (
        UniqueConstraint("version_id", "fact_key", name="uq_resume_facts_version_key"),
        CheckConstraint(
            _in(
                "kind",
                (
                    "summary", "experience", "project", "skill", "education", "certification",
                    "achievement",
                ),
            ),
            name="kind",
        ),
    )

    version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resume_versions.id", ondelete="CASCADE"), index=True
    )
    fact_key: Mapped[str] = mapped_column(String(200))  # e.g. "exp.acme.2", "skill.languages.python"
    kind: Mapped[str] = mapped_column(String(30))
    section: Mapped[str | None] = mapped_column(String(200))  # e.g. "Acme Corp, Backend Engineer"
    text: Mapped[str] = mapped_column(Text)
    tags: Mapped[list] = mapped_column(JSONB, default=list)

    version: Mapped[ResumeVersion] = relationship(back_populates="facts")


# -------------------------------------------------------------- jobs ----


class Company(IdMixin, TimestampMixin, Base):
    """Watchlist companies and which ATS they use (companies.yaml)."""

    __tablename__ = "companies"
    __table_args__ = (UniqueConstraint("ats", "ats_slug", name="uq_companies_ats_slug"),)

    name: Mapped[str] = mapped_column(String(200))
    ats: Mapped[str] = mapped_column(String(40))  # greenhouse | lever | ashby | keka | ...
    ats_slug: Mapped[str | None] = mapped_column(String(200))
    # Where this row came from: "yaml" (companies.yaml), "yc" (daily YC sync) or "yc_ats"
    # (a YC company's own Ashby / Greenhouse / Lever board, found by app/yc_ats.py).
    # load-data only un-watches yaml companies, so discovered ones survive.
    origin: Mapped[str] = mapped_column(String(20), default="yaml", server_default="yaml")
    careers_url: Mapped[str | None] = mapped_column(Text)
    website: Mapped[str | None] = mapped_column(Text)  # home page (YC gives it); email finder domain
    watch: Mapped[bool] = mapped_column(Boolean, default=True)
    last_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    # YC rows: when we last looked for the company's own ATS board (app/yc_ats.py).
    ats_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Board(IdMixin, TimestampMixin, Base):
    """A remote job board feed (Himalayas, Remote OK, ...) and its last run. Rows are
    created by the first run; the list of boards lives in app/sources/__init__.py."""

    __tablename__ = "boards"

    key: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    last_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    last_count: Mapped[int | None] = mapped_column(Integer)


class Job(IdMixin, TimestampMixin, Base):
    """One real job. Same job seen on several sources collapses here via dedupe_hash."""

    __tablename__ = "jobs"

    dedupe_hash: Mapped[str] = mapped_column(String(64), unique=True)
    title: Mapped[str] = mapped_column(String(300))
    company_name: Mapped[str] = mapped_column(String(200), index=True)
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), index=True
    )
    location: Mapped[str | None] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)
    normalized: Mapped[dict | None] = mapped_column(JSONB)  # job facts read by Claude (app/matching.py)
    # Latest Claude fit score (0-100) for the active resume + prompt; history lives in matches.
    score: Mapped[float | None] = mapped_column(Float, index=True)
    scored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Free preference filter (app/prefilter.py). None = not checked yet (no preferences loaded).
    pref_pass: Mapped[bool | None] = mapped_column(Boolean, index=True)
    pref_result: Mapped[dict | None] = mapped_column(JSONB)  # matched_title, location_note, reasons
    # Rule-based tags for dashboard filters (app/classify.py).
    role_category: Mapped[str | None] = mapped_column(String(20), index=True)  # ai_ml | backend | ...
    seniority: Mapped[str | None] = mapped_column(String(20), index=True)  # intern | entry | mid | ...
    location_kind: Mapped[str | None] = mapped_column(String(20), index=True)  # india | remote_india | ...
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    is_open: Mapped[bool] = mapped_column(Boolean, default=True)

    sources: Mapped[list[JobSource]] = relationship(back_populates="job", cascade="all, delete-orphan")


class JobSource(IdMixin, Base):
    """Where we saw a job. One Job can have many (alert email + API + capture)."""

    __tablename__ = "job_sources"
    __table_args__ = (UniqueConstraint("source", "external_id", name="uq_job_sources_source_ext"),)

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), index=True
    )
    # greenhouse | lever | ashby | yc | himalayas | remoteok | ... | linkedin | naukri | web (capture)
    source: Mapped[str] = mapped_column(String(40), index=True)
    external_id: Mapped[str] = mapped_column(String(300))
    url: Mapped[str | None] = mapped_column(Text)
    raw: Mapped[dict | None] = mapped_column(JSONB)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    job: Mapped[Job] = relationship(back_populates="sources")


class Match(IdMixin, Base):
    """A score of one job against one resume version. Keep history, never overwrite."""

    __tablename__ = "matches"

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), index=True
    )
    resume_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resume_versions.id", ondelete="CASCADE")
    )
    score: Mapped[float] = mapped_column(Float)
    reasons: Mapped[list] = mapped_column(JSONB, default=list)
    missing_skills: Mapped[list] = mapped_column(JSONB, default=list)
    red_flags: Mapped[list] = mapped_column(JSONB, default=list)
    model: Mapped[str] = mapped_column(String(80))
    prompt_version: Mapped[str] = mapped_column(String(40))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    # verdict, reasons' fact keys check, cache tokens, cost estimate, request id
    details: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


LABELS = ("good", "maybe", "bad")


class JobLabel(IdMixin, TimestampMixin, Base):
    """Your own verdict on a job. Compared with Claude's score to check agreement
    (need >= 80% on ~20 labels before any alerts go out)."""

    __tablename__ = "job_labels"
    __table_args__ = (CheckConstraint(_in("label", LABELS), name="label"),)

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), unique=True
    )
    label: Mapped[str] = mapped_column(String(10))
    note: Mapped[str | None] = mapped_column(Text)


class Application(IdMixin, TimestampMixin, Base):
    """Your pipeline for one job: new -> ... -> applied -> interview -> offer/rejected."""

    __tablename__ = "applications"
    __table_args__ = (CheckConstraint(_in("status", APPLICATION_STATUSES), name="status"),)

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), unique=True
    )
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)


class Document(IdMixin, Base):
    """Generated files for an application (tailored resume, cover note, answers)."""

    __tablename__ = "documents"
    __table_args__ = (CheckConstraint(_in("kind", DOCUMENT_KINDS), name="kind"),)

    application_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(20))
    content: Mapped[str | None] = mapped_column(Text)
    file_path: Mapped[str | None] = mapped_column(Text)
    fact_keys: Mapped[list] = mapped_column(JSONB, default=list)  # facts this doc used (guard audit)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---------------------------------------------------------- contacts ----


class Contact(IdMixin, TimestampMixin, Base):
    """A person (or HR inbox) at a company: your LinkedIn connections, hiring team saved
    from a job page, YC founders, HR emails found in job posts or on company sites.

    `contact_key` stops duplicates across sources: "li:<profile slug>", else
    "email:<address>", else "name:<name>|<company>".
    """

    __tablename__ = "contacts"
    __table_args__ = (
        CheckConstraint(_in("relation", CONTACT_RELATIONS), name="relation"),
        CheckConstraint(_in("status", CONTACT_STATUSES), name="status"),
        CheckConstraint(_in("source", CONTACT_SOURCES), name="source"),
        CheckConstraint(
            f"email_status IS NULL OR {_in('email_status', EMAIL_STATUSES)}", name="email_status"
        ),
    )

    contact_key: Mapped[str] = mapped_column(String(400), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    title: Mapped[str | None] = mapped_column(String(300))
    company_name: Mapped[str | None] = mapped_column(String(200))
    company_key: Mapped[str | None] = mapped_column(String(200), index=True)  # norm_company()
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), index=True
    )
    profile_url: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(String(320), index=True)
    email_status: Mapped[str | None] = mapped_column(String(20))
    email_domain: Mapped[str | None] = mapped_column(String(200))
    email_candidates: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    phone: Mapped[str | None] = mapped_column(String(40))
    relation: Mapped[str] = mapped_column(String(20), default="other")
    source: Mapped[str] = mapped_column(String(20))
    is_connection: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    connected_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="new", server_default="new", index=True)
    notes: Mapped[str | None] = mapped_column(Text)
    last_contacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ContactJob(IdMixin, Base):
    """A contact shown on a job's page (hiring team / job poster)."""

    __tablename__ = "contact_jobs"
    __table_args__ = (UniqueConstraint("contact_id", "job_id", name="uq_contact_jobs_pair"),)

    contact_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"), index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(20), default="hiring_team")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
