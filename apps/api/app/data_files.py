"""Schemas for your YAML files in data/, plus turning the resume into atomic facts.

If a YAML file has a typo or a missing field, validation fails with a clear
message instead of bad data silently reaching the matcher.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------ resume ----


class Bullet(_Strict):
    text: str
    tags: list[str] = Field(default_factory=list)


def _coerce_bullets(v: list) -> list:
    """Allow bullets as plain strings or {text, tags} objects."""
    return [{"text": b} if isinstance(b, str) else b for b in v]


Bullets = Annotated[list[Bullet], BeforeValidator(_coerce_bullets)]


class Basics(_Strict):
    name: str
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    links: dict[str, str] = Field(default_factory=dict)


class Experience(_Strict):
    id: str = Field(pattern=r"^[a-z0-9_-]+$")
    company: str
    title: str
    location: str | None = None
    start: str  # "2023-01"
    end: str | None = None  # None or "present" means current
    bullets: Bullets = Field(default_factory=list)


class Project(_Strict):
    id: str = Field(pattern=r"^[a-z0-9_-]+$")
    name: str
    link: str | None = None
    tech: list[str] = Field(default_factory=list)
    bullets: Bullets = Field(default_factory=list)


class Education(_Strict):
    school: str
    degree: str
    start: str | None = None
    end: str | None = None
    grade: str | None = None


class Resume(_Strict):
    basics: Basics
    summary: str | None = None
    experience: list[Experience] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    skills: dict[str, list[str]] = Field(default_factory=dict)  # group -> items
    education: list[Education] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    achievements: list[str] = Field(default_factory=list)  # awards, publications, ranks


# ------------------------------------------------------- preferences ----


class Preferences(_Strict):
    target_titles: list[str] = Field(min_length=1)
    locations: list[str] = Field(default_factory=list)
    # Order = priority (first is most wanted). Scoring boosts earlier modes.
    # Remote jobs based in another country (US, EU, ...) also fit.
    remote_abroad: bool = False
    work_mode: list[Literal["remote", "hybrid", "onsite"]] = Field(
        default_factory=lambda: ["remote", "hybrid", "onsite"], min_length=1
    )
    years_experience: float = Field(ge=0)
    min_ctc_lpa: float | None = Field(default=None, ge=0)
    notice_period_days: int | None = Field(default=None, ge=0)
    must_have_keywords: list[str] = Field(default_factory=list)
    avoid_keywords: list[str] = Field(default_factory=list)  # anywhere in title or JD
    avoid_title_keywords: list[str] = Field(default_factory=list)  # title only
    skip_companies: list[str] = Field(default_factory=list)
    score_threshold: int = Field(default=70, ge=0, le=100)
    daily_approval_cap: int = Field(default=15, ge=1)


# ----------------------------------------------------- answers / cos ----


class AnswerItem(_Strict):
    key: str = Field(pattern=r"^[a-z0-9_]+$")
    question: str
    answer: str


class CompanyItem(_Strict):
    name: str
    ats: Literal[
        "greenhouse", "lever", "ashby", "yc", "workday", "keka", "darwinbox", "zoho_recruit",
        "freshteam", "other",
    ]
    slug: str | None = None
    careers_url: str | None = None
    watch: bool = True


class AnswersFile(_Strict):
    answers: list[AnswerItem]


class CompaniesFile(_Strict):
    companies: list[CompanyItem]


# ------------------------------------------------------------ facts -----


@dataclass(frozen=True)
class Fact:
    fact_key: str
    kind: str
    section: str | None
    text: str
    tags: tuple[str, ...] = ()


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def resume_to_facts(r: Resume) -> list[Fact]:
    """Flatten the resume into atomic facts with stable keys.

    Keys depend on ids and positions (e.g. exp.acme.0), so editing the text of
    a bullet keeps its key; reordering bullets changes keys, which is fine
    because a new resume version is created anyway.
    """
    facts: list[Fact] = []
    if r.summary:
        facts.append(Fact("summary", "summary", None, r.summary.strip()))
    for e in r.experience:
        section = f"{e.company}, {e.title}"
        for i, b in enumerate(e.bullets):
            facts.append(Fact(f"exp.{e.id}.{i}", "experience", section, b.text.strip(), tuple(b.tags)))
    for p in r.projects:
        for i, b in enumerate(p.bullets):
            tags = tuple(dict.fromkeys([*b.tags, *p.tech]))
            facts.append(Fact(f"proj.{p.id}.{i}", "project", p.name, b.text.strip(), tags))
    for group, items in r.skills.items():
        for item in items:
            facts.append(Fact(f"skill.{_slug(group)}.{_slug(item)}", "skill", group, item.strip()))
    for i, ed in enumerate(r.education):
        text = f"{ed.degree}, {ed.school}" + (f" ({ed.grade})" if ed.grade else "")
        facts.append(Fact(f"edu.{i}", "education", ed.school, text))
    for i, c in enumerate(r.certifications):
        facts.append(Fact(f"cert.{i}", "certification", None, c.strip()))
    for i, a in enumerate(r.achievements):
        facts.append(Fact(f"ach.{i}", "achievement", None, a.strip()))

    keys = [f.fact_key for f in facts]
    dupes = {k for k in keys if keys.count(k) > 1}
    if dupes:
        raise ValueError(f"Duplicate resume fact keys (check experience/project ids): {sorted(dupes)}")
    return facts


def content_hash(data: dict) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


# ----------------------------------------------------------- loading ----


@dataclass
class DataBundle:
    resume: Resume
    resume_raw: dict
    preferences: Preferences
    answers: list[AnswerItem]
    companies: list[CompanyItem]


FILES = ("resume", "preferences", "answers", "companies")


def _read_yaml(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Copy data/{path.name.split('.')[0]}.example.yaml to "
            f"data/{path.name.split('.')[0]}.yaml "
            "and fill it in."
        )
    with path.open() as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise TypeError(f"{path} must be a YAML mapping at the top level")
    return data


def load_bundle(data_dir: Path, examples: bool = False) -> DataBundle:
    """Read + validate all four files. examples=True reads data/*.example.yaml."""
    if examples:
        paths = {n: data_dir / f"{n}.example.yaml" for n in FILES}
    else:
        paths = {n: data_dir / f"{n}.yaml" for n in FILES}

    resume_raw = _read_yaml(paths["resume"])
    return DataBundle(
        resume=Resume.model_validate(resume_raw),
        resume_raw=resume_raw,
        preferences=Preferences.model_validate(_read_yaml(paths["preferences"])),
        answers=AnswersFile.model_validate(_read_yaml(paths["answers"])).answers,
        companies=CompaniesFile.model_validate(_read_yaml(paths["companies"])).companies,
    )
