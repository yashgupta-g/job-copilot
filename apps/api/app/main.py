from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from redis.asyncio import Redis
from sqlalchemy import Select, case, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app import models as m
from app.classify import LEVEL_LABELS, LOCATION_LABELS, ROLE_LABELS
from app.config import get_settings
from app.db import get_session, get_session_factory
from app.schemas import (
    AgreementOut,
    BoardOut,
    CaptureIn,
    CaptureOut,
    CompanyOut,
    ContactCounts,
    ContactIn,
    ContactList,
    ContactOut,
    ContactPatch,
    EvalRowOut,
    Facets,
    FetchQueued,
    FindEmailOut,
    FindEmailsIn,
    FindEmailsOut,
    ImportIn,
    ImportOut,
    JobContactOut,
    JobDetail,
    JobFacts,
    JobList,
    JobListItem,
    JobSourceRef,
    LabelIn,
    MatchReason,
    MatchSummary,
    PagePeopleIn,
    PrefSummary,
    ScanSiteIn,
    ScanSiteOut,
    ScoreRunIn,
    ScoringStatus,
    Stats,
)

app = FastAPI(title="Job Copilot API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().web_origins,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
)

Session = Depends(get_session)


@app.get("/health")
async def health() -> dict:
    status: dict = {"db": "down", "redis": "down"}
    try:
        async with get_session_factory()() as s:
            await s.execute(text("SELECT 1"))
        status["db"] = "ok"
    except Exception as e:  # noqa: BLE001 - report, don't crash health
        status["db_error"] = type(e).__name__
    try:
        r = Redis.from_url(get_settings().redis_url)
        await r.ping()
        await r.aclose()
        status["redis"] = "ok"
    except Exception as e:  # noqa: BLE001
        status["redis_error"] = type(e).__name__
    status["ok"] = status["db"] == "ok" and status["redis"] == "ok"
    return status


async def _count(s: AsyncSession, q: Select) -> int:
    return (await s.execute(select(func.count()).select_from(q.subquery()))).scalar_one()


@app.get("/stats", response_model=Stats)
async def stats(s: AsyncSession = Session) -> Stats:
    active = (
        await s.execute(select(m.ResumeVersion.id).where(m.ResumeVersion.is_active))
    ).scalar_one_or_none()
    by_source = await s.execute(
        select(m.JobSource.source, func.count(func.distinct(m.JobSource.job_id)))
        .join(m.Job, m.Job.id == m.JobSource.job_id)
        .where(m.Job.is_open.is_(True))
        .group_by(m.JobSource.source)
    )
    since = datetime.now(UTC) - timedelta(hours=24)
    return Stats(
        resume_versions=await _count(s, select(m.ResumeVersion.id)),
        active_resume_facts=await _count(
            s, select(m.ResumeFact.id).where(m.ResumeFact.version_id == active)
        )
        if active
        else 0,
        answers=await _count(s, select(m.Answer.id)),
        companies=await _count(s, select(m.Company.id)),
        watched_companies=await _count(s, select(m.Company.id).where(m.Company.watch.is_(True))),
        jobs=await _count(s, select(m.Job.id)),
        open_jobs=await _count(s, select(m.Job.id).where(m.Job.is_open.is_(True))),
        open_jobs_pref_pass=await _count(
            s, select(m.Job.id).where(m.Job.is_open.is_(True), m.Job.pref_pass.is_(True))
        ),
        jobs_last_24h=await _count(s, select(m.Job.id).where(m.Job.first_seen_at >= since)),
        jobs_by_source={src: n for src, n in by_source.all()},
        applications=await _count(s, select(m.Application.id)),
        last_fetch_at=(await s.execute(select(func.max(m.Company.last_fetched_at)))).scalar_one(),
    )


def _job_item(job: m.Job, cls: type[JobListItem] = JobListItem, **extra) -> JobListItem:
    sources = sorted(job.sources, key=lambda x: x.seen_at, reverse=True)
    return cls(
        id=job.id,
        title=job.title,
        company_name=job.company_name,
        company_id=job.company_id,
        location=job.location,
        posted_at=job.posted_at,
        first_seen_at=job.first_seen_at,
        last_seen_at=job.last_seen_at,
        is_open=job.is_open,
        sources=[JobSourceRef(source=x.source, url=x.url) for x in sources],
        pref=PrefSummary.model_validate(job.pref_result) if job.pref_result else None,
        role_category=job.role_category,
        seniority=job.seniority,
        location_kind=job.location_kind,
        **extra,
    )


async def _items_with_scores(s: AsyncSession, jobs: list[m.Job], detail: bool = False) -> list:
    """Job items plus the latest score and your label, in two queries for the whole page."""
    from sqlalchemy.dialects.postgresql import distinct_on

    from app.matching import PROMPT_VERSION, verdict

    ids = [j.id for j in jobs]
    latest: dict[uuid.UUID, m.Match] = {}
    labels: dict[uuid.UUID, str] = {}
    if ids:
        rows = await s.execute(
            select(m.Match).where(m.Match.job_id.in_(ids)).ext(distinct_on(m.Match.job_id))
            .order_by(m.Match.job_id, m.Match.created_at.desc())
        )
        latest = {x.job_id: x for x in rows.scalars()}
        rows = await s.execute(select(m.JobLabel.job_id, m.JobLabel.label).where(m.JobLabel.job_id.in_(ids)))
        labels = dict(rows.all())
    active = (
        await s.execute(select(m.ResumeVersion.id).where(m.ResumeVersion.is_active.is_(True)))
    ).scalar_one_or_none() if latest else None

    def summary(x: m.Match | None) -> MatchSummary | None:
        if x is None:
            return None
        d = x.details or {}
        return MatchSummary(
            score=x.score, verdict=verdict(x.score), parts=d.get("parts") or {},
            reasons=[MatchReason(**r) if isinstance(r, dict) else MatchReason(text=str(r), fact_keys=[])
                     for r in x.reasons or []],
            missing_skills=x.missing_skills or [], red_flags=x.red_flags or [], model=x.model,
            scored_at=x.created_at,
            current=x.resume_version_id == active and x.prompt_version == PROMPT_VERSION,
            cost_usd=d.get("cost_usd"),
        )

    out = []
    for j in jobs:
        extra = {"match": summary(latest.get(j.id)), "label": labels.get(j.id)}
        if detail:
            facts = None
            if j.normalized:
                try:
                    facts = JobFacts.model_validate(j.normalized)
                except ValueError:
                    facts = None
            out.append(_job_item(j, JobDetail, description=j.description, job_facts=facts, **extra))
        else:
            out.append(_job_item(j, **extra))
    return out


def _csv(name: str, allowed: dict[str, str]):
    """Query param holding a comma list of known values, e.g. role=ai_ml,backend."""

    def parse(value: str | None = Query(None, alias=name, max_length=300)) -> list[str]:
        items = [v.strip() for v in (value or "").split(",") if v.strip()]
        bad = [v for v in items if v not in allowed]
        if bad:
            raise HTTPException(422, f"Unknown {name} value(s): {', '.join(bad)}")
        return items

    return Depends(parse)


@dataclass
class JobFilters:
    """Filters shared by /jobs and /jobs/facets. conditions(skip=...) leaves one filter out."""

    q: str | None
    company_id: uuid.UUID | None
    source: list[str]
    open: bool
    since_hours: int | None
    pref: str
    role: list[str]
    level: list[str]
    loc: list[str]
    min_score: int | None = None

    def conditions(self, skip: str | None = None) -> list:
        c: list = [m.Job.is_open.is_(self.open)]
        if self.q:
            like = f"%{self.q.strip()}%"
            c.append(or_(m.Job.title.ilike(like), m.Job.company_name.ilike(like)))
        if self.company_id:
            c.append(m.Job.company_id == self.company_id)
        if self.source and skip != "source":
            c.append(
                select(m.JobSource.id)
                .where(m.JobSource.job_id == m.Job.id, m.JobSource.source.in_(self.source))
                .exists()
            )
        if self.since_hours:
            c.append(m.Job.first_seen_at >= datetime.now(UTC) - timedelta(hours=self.since_hours))
        if self.pref != "all" and skip != "pref":
            c.append(m.Job.pref_pass.is_(self.pref == "pass"))
        if self.role and skip != "role":
            c.append(m.Job.role_category.in_(self.role))
        if self.level and skip != "level":
            c.append(m.Job.seniority.in_(self.level))
        if self.loc and skip != "loc":
            c.append(m.Job.location_kind.in_(self.loc))
        if self.min_score is not None:
            c.append(m.Job.score >= self.min_score)
        return c


_SOURCE_KEY = re.compile(r"^[a-z0-9_]{1,40}$")


def _source_list(value: str | None = Query(None, alias="source", max_length=300)) -> list[str]:
    """source=himalayas,linkedin (any of). Sources are open-ended, so only the shape is checked."""
    items = [v.strip() for v in (value or "").split(",") if v.strip()]
    bad = [v for v in items if not _SOURCE_KEY.match(v)]
    if bad:
        raise HTTPException(422, f"Bad source value(s): {', '.join(bad)}")
    return items


SourceParam = Depends(_source_list)
RoleParam = _csv("role", ROLE_LABELS)
LevelParam = _csv("level", LEVEL_LABELS)
LocParam = _csv("loc", LOCATION_LABELS)


def job_filters(
    q: str | None = Query(None, max_length=200),
    company_id: uuid.UUID | None = None,
    source: list[str] = SourceParam,
    open: bool = True,
    since_hours: int | None = Query(None, ge=1, le=24 * 365),
    pref: Literal["pass", "fail", "all"] = "all",
    role: list[str] = RoleParam,
    level: list[str] = LevelParam,
    loc: list[str] = LocParam,
    min_score: int | None = Query(None, ge=0, le=100),
) -> JobFilters:
    return JobFilters(q, company_id, source, open, since_hours, pref, role, level, loc, min_score)


Filters = Depends(job_filters)


@app.get("/jobs", response_model=JobList)
async def list_jobs(
    s: AsyncSession = Session,
    f: JobFilters = Filters,
    sort: Literal["first_seen_desc", "posted_desc", "title_asc", "score_desc"] = "first_seen_desc",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> JobList:
    base = select(m.Job).where(*f.conditions())
    order = {
        "first_seen_desc": (m.Job.first_seen_at.desc(), m.Job.id),
        "posted_desc": (m.Job.posted_at.desc().nulls_last(), m.Job.id),
        "title_asc": (m.Job.title.asc(), m.Job.id),
        "score_desc": (m.Job.score.desc().nulls_last(), m.Job.first_seen_at.desc(), m.Job.id),
    }[sort]
    total = await _count(s, base.with_only_columns(m.Job.id))
    rows = await s.execute(
        base.options(selectinload(m.Job.sources)).order_by(*order).limit(limit).offset(offset)
    )
    jobs = list(rows.scalars())
    return JobList(items=await _items_with_scores(s, jobs), total=total)


@app.get("/jobs/facets", response_model=Facets)
async def job_facets(s: AsyncSession = Session, f: JobFilters = Filters) -> Facets:
    """Counts per filter value. Each group ignores its own filter, so chips show what you'd get."""

    async def counts(col, dim: str, keys) -> dict[str, int]:
        rows = await s.execute(
            select(col, func.count()).where(*f.conditions(skip=dim)).group_by(col)
        )
        got = {k: n for k, n in rows.all() if k is not None}
        return {k: got.get(k, 0) for k in keys}

    pref = await counts(m.Job.pref_pass, "pref", (True, False))
    src_rows = await s.execute(
        select(m.JobSource.source, func.count(func.distinct(m.JobSource.job_id)))
        .join(m.Job, m.Job.id == m.JobSource.job_id)
        .where(*f.conditions(skip="source"))
        .group_by(m.JobSource.source)
        .order_by(func.count(func.distinct(m.JobSource.job_id)).desc())
    )
    return Facets(
        source={src: n for src, n in src_rows.all()},
        role=await counts(m.Job.role_category, "role", ROLE_LABELS),
        level=await counts(m.Job.seniority, "level", LEVEL_LABELS),
        loc=await counts(m.Job.location_kind, "loc", LOCATION_LABELS),
        pref={"pass": pref[True], "fail": pref[False]},
    )


@app.get("/jobs/{job_id}", response_model=JobDetail)
async def get_job(job_id: uuid.UUID, s: AsyncSession = Session) -> JobDetail:
    job = (
        await s.execute(
            select(m.Job).options(selectinload(m.Job.sources)).where(m.Job.id == job_id)
        )
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(404, "Job not found")
    return (await _items_with_scores(s, [job], detail=True))[0]


@app.post("/jobs/{job_id}/score", response_model=JobDetail)
async def score_job_now(job_id: uuid.UUID, s: AsyncSession = Session) -> JobDetail:
    """Score one job with Claude now (10-40 s). Does not count against the daily batch limit."""
    from app import llm
    from app.matching import score_jobs

    if await s.get(m.Job, job_id) is None:
        raise HTTPException(404, "Job not found")
    try:
        report = await score_jobs(job_ids=[job_id])
    except llm.LlmError as e:
        raise HTTPException(503, str(e)) from e
    if report.stopped:
        raise HTTPException(503, report.stopped)
    if report.failed:
        raise HTTPException(502, report.errors[0] if report.errors else "scoring failed")
    s.expire_all()
    return await get_job(job_id, s)


@app.post("/jobs/{job_id}/label", response_model=JobDetail)
async def label_job(job_id: uuid.UUID, data: LabelIn, s: AsyncSession = Session) -> JobDetail:
    from sqlalchemy.dialects.postgresql import insert

    if await s.get(m.Job, job_id) is None:
        raise HTTPException(404, "Job not found")
    await s.execute(
        insert(m.JobLabel).values(id=uuid.uuid4(), job_id=job_id, label=data.label, note=data.note)
        .on_conflict_do_update(
            index_elements=[m.JobLabel.job_id],
            set_={"label": data.label, "note": data.note, "updated_at": func.now()},
        )
    )
    await s.commit()
    return await get_job(job_id, s)


@app.delete("/jobs/{job_id}/label", status_code=204)
async def unlabel_job(job_id: uuid.UUID, s: AsyncSession = Session) -> Response:
    label = (await s.execute(select(m.JobLabel).where(m.JobLabel.job_id == job_id))).scalar_one_or_none()
    if label is not None:
        await s.delete(label)
        await s.commit()
    return Response(status_code=204)


@app.get("/scoring", response_model=ScoringStatus)
async def scoring_status(s: AsyncSession = Session) -> ScoringStatus:
    from app import llm
    from app.matching import AGREEMENT_TARGET, MIN_LABELS, PROMPT_VERSION, agreement

    st = get_settings()
    since = datetime.now(UTC) - timedelta(hours=24)
    recent = (await s.execute(select(m.Match.details).where(m.Match.created_at >= since))).scalars().all()
    active = (
        await s.execute(select(m.ResumeVersion.id).where(m.ResumeVersion.is_active.is_(True)))
    ).scalar_one_or_none()
    done = select(m.Match.job_id).where(
        m.Match.resume_version_id == active, m.Match.prompt_version == PROMPT_VERSION
    )
    waiting = await _count(
        s, select(m.Job.id).where(m.Job.is_open.is_(True), m.Job.pref_pass.is_(True), m.Job.id.not_in(done))
    )
    rows, scored, agreed = await agreement(s)
    rate = round(agreed / scored, 3) if scored else None
    return ScoringStatus(
        configured=llm.configured(), model=st.LLM_MODEL, effort=st.LLM_EFFORT,
        prompt_version=PROMPT_VERSION, auto=st.SCORE_AUTO, daily_limit=st.SCORE_DAILY_LIMIT,
        scored_24h=len(recent),
        cost_24h_usd=round(sum((d or {}).get("cost_usd") or 0 for d in recent), 4),
        waiting=waiting,
        agreement=AgreementOut(
            labeled=len(rows), scored=scored, agreed=agreed, rate=rate, target=AGREEMENT_TARGET,
            min_labels=MIN_LABELS,
            ready=scored >= MIN_LABELS and rate is not None and rate >= AGREEMENT_TARGET,
            rows=[EvalRowOut(**r.__dict__) for r in rows[:100]],
        ),
    )


@app.post("/scoring/run", response_model=FetchQueued, status_code=202)
async def queue_scoring(data: ScoreRunIn) -> FetchQueued:
    """Score up to `limit` waiting jobs in the background (still capped by SCORE_DAILY_LIMIT)."""
    from app import llm
    from app.celery_app import celery_app

    if not llm.configured():
        raise HTTPException(503, "No ANTHROPIC_API_KEY in .env: Claude scoring is off.")
    task = celery_app.send_task("score_jobs", kwargs={"limit": data.limit, "manual": True})
    return FetchQueued(queued=True, task_id=task.id)


@app.get("/companies", response_model=list[CompanyOut])
async def list_companies(s: AsyncSession = Session) -> list[CompanyOut]:
    open_counts = (
        select(m.Job.company_id, func.count().label("n"))
        .where(m.Job.is_open.is_(True))
        .group_by(m.Job.company_id)
        .subquery()
    )
    rows = await s.execute(
        select(m.Company, func.coalesce(open_counts.c.n, 0))
        .outerjoin(open_counts, open_counts.c.company_id == m.Company.id)
        .order_by(m.Company.name)
    )
    return [
        CompanyOut(
            id=c.id,
            name=c.name,
            ats=c.ats,
            ats_slug=c.ats_slug,
            careers_url=c.careers_url,
            website=c.website,
            watch=c.watch,
            last_fetched_at=c.last_fetched_at,
            last_error=c.last_error,
            open_jobs=n,
        )
        for c, n in rows.all()
    ]


@app.post("/fetch", response_model=FetchQueued, status_code=202)
async def queue_fetch(company_id: uuid.UUID | None = None, s: AsyncSession = Session) -> FetchQueued:
    if company_id and await s.get(m.Company, company_id) is None:
        raise HTTPException(404, "Company not found")
    from app.celery_app import celery_app

    task = celery_app.send_task(
        "fetch_jobs", kwargs={"company_id": str(company_id) if company_id else None}
    )
    return FetchQueued(queued=True, task_id=task.id)


@app.get("/boards", response_model=list[BoardOut])
async def list_boards(s: AsyncSession = Session) -> list[BoardOut]:
    from app.sources import BOARDS

    rows = {b.key: b for b in (await s.execute(select(m.Board))).scalars()}
    counts = dict(
        (
            await s.execute(
                select(m.JobSource.source, func.count(func.distinct(m.JobSource.job_id)))
                .join(m.Job, m.Job.id == m.JobSource.job_id)
                .where(m.Job.is_open.is_(True), m.JobSource.source.in_(list(BOARDS)))
                .group_by(m.JobSource.source)
            )
        ).all()
    )
    return [
        BoardOut(
            key=k,
            name=b.name,
            site=b.site,
            enabled=rows[k].enabled if k in rows else True,
            last_fetched_at=rows[k].last_fetched_at if k in rows else None,
            last_error=rows[k].last_error if k in rows else None,
            last_count=rows[k].last_count if k in rows else None,
            open_jobs=counts.get(k, 0),
        )
        for k, b in BOARDS.items()
    ]


@app.post("/capture", response_model=CaptureOut)
async def capture_job(data: CaptureIn, s: AsyncSession = Session) -> CaptureOut:
    """Save a job from a page the user has open (browser extension). Idempotent per posting."""
    from app.capture import capture

    result, job, people = await capture(s, data)
    out = CaptureOut(result=result, job=_job_item(job), people_saved=people)  # build before commit
    await s.commit()
    return out


# ----------------------------------------------------------- contacts ----

ContactStatusParam = _csv("status", {k: k for k in m.CONTACT_STATUSES})
ContactRelationParam = _csv("relation", {k: k for k in m.CONTACT_RELATIONS})
ContactSourceParam = _csv("source", {k: k for k in m.CONTACT_SOURCES})
# Who to ask first on a job page: people you know, then hiring people, then the rest.
_RELATION_RANK = {"recruiter": 0, "hiring_manager": 1, "hr": 2, "founder": 3, "employee": 4, "other": 5}


async def _contact_or_404(s: AsyncSession, contact_id: uuid.UUID) -> m.Contact:
    c = await s.get(m.Contact, contact_id)
    if c is None:
        raise HTTPException(404, "Contact not found")
    return c


@app.get("/contacts", response_model=ContactList)
async def list_contacts(
    s: AsyncSession = Session,
    q: str | None = Query(None, max_length=200),
    status: list[str] = ContactStatusParam,
    relation: list[str] = ContactRelationParam,
    source: list[str] = ContactSourceParam,
    connection: bool | None = None,
    company_id: uuid.UUID | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> ContactList:
    def conds(skip: str | None = None) -> list:
        c: list = []
        if q and q.strip():
            like = f"%{q.strip()}%"
            c.append(
                or_(
                    m.Contact.name.ilike(like),
                    m.Contact.title.ilike(like),
                    m.Contact.company_name.ilike(like),
                    m.Contact.email.ilike(like),
                )
            )
        if status and skip != "status":
            c.append(m.Contact.status.in_(status))
        if relation and skip != "relation":
            c.append(m.Contact.relation.in_(relation))
        if source:
            c.append(m.Contact.source.in_(source))
        if connection is not None and skip != "connection":
            c.append(m.Contact.is_connection.is_(connection))
        if company_id:
            c.append(m.Contact.company_id == company_id)
        return c

    base = select(m.Contact).where(*conds())
    total = await _count(s, base.with_only_columns(m.Contact.id))
    rows = await s.execute(
        base.order_by(
            case((m.Contact.status == "new", 1), else_=0),  # contacts you are working on first
            m.Contact.updated_at.desc(),
            m.Contact.id,
        )
        .limit(limit)
        .offset(offset)
    )

    async def counts(col, dim: str, keys) -> dict[str, int]:
        got = dict((await s.execute(select(col, func.count()).where(*conds(dim)).group_by(col))).all())
        return {k: got.get(k, 0) for k in keys}

    return ContactList(
        items=[ContactOut.model_validate(c) for c in rows.scalars()],
        total=total,
        counts=ContactCounts(
            status=await counts(m.Contact.status, "status", m.CONTACT_STATUSES),
            relation=await counts(m.Contact.relation, "relation", m.CONTACT_RELATIONS),
            connections=await _count(
                s, select(m.Contact.id).where(*conds("connection"), m.Contact.is_connection.is_(True))
            ),
        ),
    )


@app.post("/contacts", response_model=ContactOut, status_code=201)
async def create_contact(data: ContactIn, s: AsyncSession = Session) -> ContactOut:
    from app.contacts import CompanyIndex, link_contact_job, upsert_contact

    if data.job_id and await s.get(m.Job, data.job_id) is None:
        raise HTTPException(404, "Job not found")
    c, _ = await upsert_contact(
        s,
        name=data.name,
        source=data.source,
        title=data.title,
        company=data.company,
        profile_url=data.profile_url,
        email=data.email,
        phone=data.phone,
        relation=data.relation,
        notes=data.notes,
        companies=CompanyIndex(),
    )
    if data.job_id:
        await link_contact_job(s, c.id, data.job_id)
    await s.flush()
    await s.refresh(c)
    out = ContactOut.model_validate(c)
    await s.commit()
    return out


@app.patch("/contacts/{contact_id}", response_model=ContactOut)
async def update_contact(contact_id: uuid.UUID, data: ContactPatch, s: AsyncSession = Session) -> ContactOut:
    from app.contacts import CompanyIndex, clean_email, domain_of
    from app.textnorm import norm_company

    c = await _contact_or_404(s, contact_id)
    sent = data.model_dump(exclude_unset=True)
    if "status" in sent and sent["status"] is not None:
        if sent["status"] == "messaged" and c.status != "messaged":
            c.last_contacted_at = datetime.now(UTC)
        c.status = sent["status"]
    if "relation" in sent and sent["relation"] is not None:
        c.relation = sent["relation"]
    if "notes" in sent:
        c.notes = sent["notes"]
    if "title" in sent:
        c.title = sent["title"]
    if "phone" in sent:
        c.phone = sent["phone"]
    if "company" in sent:
        c.company_name = sent["company"]
        c.company_key = norm_company(sent["company"]) if sent["company"] else None
        c.company_id = await CompanyIndex().get(s, sent["company"])
    if "email_domain" in sent:
        d = domain_of(sent["email_domain"]) if sent["email_domain"] else None
        if sent["email_domain"] and not d:
            raise HTTPException(422, "email_domain must be a company domain like company.com")
        c.email_domain = d
    if "email" in sent:
        if sent["email"] is None:
            c.email, c.email_status = None, None
        else:
            e = clean_email(sent["email"])
            if not e:
                raise HTTPException(422, "That is not a valid email address")
            c.email, c.email_status = e, "known"
            c.email_candidates = [x for x in c.email_candidates or [] if x != e]
    await s.flush()
    await s.refresh(c)
    out = ContactOut.model_validate(c)
    await s.commit()
    return out


@app.delete("/contacts/{contact_id}", status_code=204)
async def delete_contact(contact_id: uuid.UUID, s: AsyncSession = Session) -> Response:
    c = await _contact_or_404(s, contact_id)
    await s.delete(c)
    await s.commit()
    return Response(status_code=204)


@app.post("/contacts/import/linkedin", response_model=ImportOut)
async def import_linkedin(data: ImportIn, s: AsyncSession = Session) -> ImportOut:
    from app.contacts import import_linkedin_csv

    try:
        report = await import_linkedin_csv(s, data.csv)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    await s.commit()
    return ImportOut(rows=report.rows, new=report.new, updated=report.updated, skipped=report.skipped)


@app.post("/contacts/bulk", response_model=ImportOut)
async def save_contacts_from_page(data: PagePeopleIn, s: AsyncSession = Session) -> ImportOut:
    """People the user saw on a LinkedIn list page; the extension read them on click."""
    from app.contacts import save_page_people

    report = await save_page_people(s, data.page, [p.model_dump() for p in data.people])
    emails = 0
    if data.find_emails:
        from app.email_finder import find_emails

        emails = (await find_emails(s, report.saved)).found
    await s.commit()
    return ImportOut(
        rows=report.rows, new=report.new, updated=report.updated, skipped=report.skipped, emails=emails
    )


@app.post("/contacts/find-emails", response_model=FindEmailsOut)
async def find_contact_emails(data: FindEmailsIn, s: AsyncSession = Session) -> FindEmailsOut:
    """Email finder on many contacts (e.g. the Contacts page you are looking at)."""
    from app.email_finder import find_emails

    rows = (await s.execute(select(m.Contact).where(m.Contact.id.in_(data.ids)))).scalars().all()
    r = await find_emails(s, list(rows))
    await s.commit()
    return FindEmailsOut(checked=r.checked, found=r.found, no_domain=r.no_domain, no_mx=r.no_mx)


@app.post("/contacts/{contact_id}/find-email", response_model=FindEmailOut)
async def find_contact_email(contact_id: uuid.UUID, s: AsyncSession = Session) -> FindEmailOut:
    from app.email_finder import find_email

    c = await _contact_or_404(s, contact_id)
    r = await find_email(s, c)
    await s.flush()
    await s.refresh(c)
    out = FindEmailOut(contact=ContactOut.model_validate(c), domain=r.domain, mx=r.mx, pattern=r.pattern, note=r.note)
    await s.commit()
    return out


@app.post("/contacts/scan-site", response_model=ScanSiteOut)
async def scan_company_site(data: ScanSiteIn, s: AsyncSession = Session) -> ScanSiteOut:
    from app.contacts import CompanyIndex, is_hr_local, upsert_contact
    from app.site_scan import scan_site
    from app.sources.base import make_client

    async with make_client() as client:
        r = await scan_site(client, data.url)
    if r.domain is None:
        raise HTTPException(422, r.note or "Not a company website")
    companies = CompanyIndex()
    company_id = await companies.get(s, data.company)
    if company_id:
        co = await s.get(m.Company, company_id)
        if co and not co.website:
            co.website = data.url
    saved = 0
    for e in r.emails:
        if not is_hr_local(e.split("@", 1)[0]):
            continue
        _, is_new = await upsert_contact(
            s, name=e, source="website", company=data.company, company_id=company_id, email=e,
            relation="hr", notes=f"Found on {r.pages[0] if r.pages else data.url}"[:500],
        )
        saved += is_new
    await s.commit()
    return ScanSiteOut(pages=r.pages, found=r.emails, saved=saved, note=r.note)


@app.get("/jobs/{job_id}/contacts", response_model=list[JobContactOut])
async def job_contacts(job_id: uuid.UUID, s: AsyncSession = Session) -> list[JobContactOut]:
    from app.textnorm import norm_company

    job = await s.get(m.Job, job_id)
    if job is None:
        raise HTTPException(404, "Job not found")
    linked = list(
        (
            await s.execute(
                select(m.Contact)
                .join(m.ContactJob, m.ContactJob.contact_id == m.Contact.id)
                .where(m.ContactJob.job_id == job_id)
            )
        ).scalars()
    )
    same_company = or_(m.Contact.company_key == norm_company(job.company_name))
    if job.company_id:
        same_company = or_(same_company, m.Contact.company_id == job.company_id)
    others = (
        await s.execute(
            select(m.Contact)
            .where(same_company, m.Contact.id.not_in([c.id for c in linked]) if linked else text("true"))
            .limit(200)
        )
    ).scalars()

    def rank(c: m.Contact) -> tuple:
        return (not c.is_connection, _RELATION_RANK.get(c.relation, 9), c.name.lower())

    return [JobContactOut(**ContactOut.model_validate(c).model_dump(), link="hiring_team") for c in sorted(linked, key=rank)] + [
        JobContactOut(**ContactOut.model_validate(c).model_dump(), link="same_company")
        for c in sorted(others, key=rank)
    ]
