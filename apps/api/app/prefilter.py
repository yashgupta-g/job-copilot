"""Free preference filter: drop jobs that clearly don't fit preferences.yaml, before any LLM.

Checks (all in code, no Claude):
- title matches one of target_titles: its words in order, at most 1 extra word between them
  ("AI/ML Engineer" fits "AI Engineer", "Customer Engineer AI" does not), with synonyms
  (developer = engineer, Software Development Engineer = SDE, ...)
- title has none of avoid_title_keywords
- title + description have none of avoid_keywords, and all must_have_keywords
- location is one of your cities, or remote in India, or not given
- company is not in skip_companies

Each job gets jobs.pref_pass (true / false) and jobs.pref_result (why). Nothing is deleted.
The rules lean towards keeping a job when the data is unclear (no location, "India").
"""

from __future__ import annotations

import re
import uuid
from dataclasses import asdict, dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import models as m
from app.classify import classify
from app.data_files import Preferences
from app.textnorm import CITY_ALIASES, norm, norm_company

# ------------------------------------------------------------- titles ----

# Applied in order on the normalized title (lowercase words separated by single spaces).
_TITLE_PHRASES: list[tuple[str, str]] = [
    (r"\bmember (of )?(the )?technical staff\b", "mts"),  # common AI-startup title, not "staff" level
    (r"\bsoftware development engineer\b", "sde"),
    (r"\bsoftware developer engineer\b", "sde"),
    (r"\bfront end\b", "frontend"),
    (r"\bback end\b", "backend"),
    (r"\bfull stack\b", "fullstack"),
    (r"\bgen ai\b", "genai"),
    (r"\bgenerative ai\b", "genai"),
    (r"\bartificial intelligence\b", "ai"),
    (r"\blarge language models?\b", "llm"),
    (r"\bnext js\b", "nextjs"),
    (r"\breact js\b", "react"),
    (r"\breactjs\b", "react"),
    (r"\bnode js\b", "nodejs"),
]
_TITLE_WORDS = {
    "developer": "engineer",
    "developers": "engineer",
    "dev": "engineer",
    "programmer": "engineer",
    "engineers": "engineer",
    "sr": "senior",
    "llms": "llm",
}


def _title_base(title: str) -> str:
    s = norm(title)
    for pattern, repl in _TITLE_PHRASES:
        s = re.sub(pattern, repl, s)
    return s


def title_words(title: str) -> list[str]:
    return [_TITLE_WORDS.get(w, w) for w in _title_base(title).split()]


MAX_GAP = 1  # extra title words allowed between two words of a target title


def title_matches(target: list[str], words: list[str]) -> bool:
    """Target words appear in the title in order, each within MAX_GAP words of the previous."""

    def from_pos(ti: int, start: int, first: bool) -> bool:
        if ti == len(target):
            return True
        end = len(words) if first else min(len(words), start + MAX_GAP + 1)
        return any(
            words[i] == target[ti] and from_pos(ti + 1, i + 1, False) for i in range(start, end)
        )

    return bool(target) and from_pos(0, 0, True)


def _has_word(text: str, phrase: str) -> bool:
    """Whole-word match of a normalized phrase inside normalized text."""
    return bool(phrase) and re.search(rf"\b{re.escape(phrase)}\b", text) is not None


def _keyword_re(keyword: str) -> re.Pattern[str]:
    """'5+ years' matches '5+  years' but not '15+ years'. Case-insensitive."""
    body = r"\s+".join(re.escape(part) for part in keyword.lower().split())
    return re.compile(rf"(?<!\w){body}(?!\w)", re.IGNORECASE)


# ---------------------------------------------------------- locations ----

_LOCAL_CITY_ALIASES = {**CITY_ALIASES, "ncr": "delhi"}
_REMOTE_WORDS = {"remote", "wfh", "anywhere"}
# Words that say nothing about which city. "India" is here: it is fine, but not a city.
_GENERIC_LOCATION_WORDS = _REMOTE_WORDS | {
    "india", "work", "from", "home", "hybrid", "onsite", "on", "site", "office", "in", "only",
    "based", "first", "friendly", "flexible", "or", "and", "multiple", "locations", "location",
}


def _norm_location(s: str) -> str:
    s = norm(s)
    for alias, canonical in _LOCAL_CITY_ALIASES.items():
        s = re.sub(rf"\b{alias}\b", canonical, s)
    return s


def _check_location(
    location: str | None, wanted: list[str], remote_abroad: bool = False
) -> tuple[str | None, str | None]:
    """Return (note when OK, reason when not OK)."""
    if not wanted:
        return "any location", None
    if not location or not norm(location):
        return "not listed", None

    remote_ok = any("remote" in norm(w).split() for w in wanted)
    cities = [
        c for c in (_norm_location(w) for w in wanted) if c and "remote" not in c.split()
    ]
    loc = _norm_location(location)
    for city in cities:
        if _has_word(loc, city):
            return city.title(), None

    words = set(loc.split()) | ({"wfh"} if "work from home" in loc else set())
    leftover = words - _GENERIC_LOCATION_WORDS
    if words & _REMOTE_WORDS:
        if not remote_ok:
            return None, f"Remote job, but remote is not in your locations ({location})"
        if "india" in words or not leftover:
            return "Remote India", None
        if remote_abroad:
            return "Remote abroad", None
        return None, f"Remote, but outside India ({location})"
    if not leftover:
        return "India, city not given", None
    return None, f"Location not in your cities ({location})"


# -------------------------------------------------------------- check ----


@dataclass
class PrefResult:
    passed: bool
    matched_title: str | None = None
    location_note: str | None = None
    reasons: list[str] = field(default_factory=list)  # why it failed; empty when passed

    def as_dict(self) -> dict:
        return asdict(self)


class PrefChecker:
    """Compile preferences once, then check many jobs."""

    def __init__(self, prefs: Preferences) -> None:
        self.prefs = prefs
        # Longest first, so "Applied AI Engineer" wins over "AI Engineer" as the reported match.
        self.targets = sorted(
            ((t, title_words(t)) for t in prefs.target_titles if title_words(t)),
            key=lambda x: len(x[1]),
            reverse=True,
        )
        self.avoid_title = [(k, norm(k)) for k in prefs.avoid_title_keywords if norm(k)]
        self.avoid_any = [(k, _keyword_re(k)) for k in prefs.avoid_keywords if k.strip()]
        self.must_have = [(k, _keyword_re(k)) for k in prefs.must_have_keywords if k.strip()]
        self.skip = {norm_company(c) for c in prefs.skip_companies if norm_company(c)}

    def check(
        self, *, title: str, company: str, location: str | None, description: str | None
    ) -> PrefResult:
        reasons: list[str] = []

        words = title_words(title)
        matched = next((t for t, need in self.targets if title_matches(need, words)), None)
        if matched is None:
            reasons.append("Title is not one of your target roles")

        base = _title_base(title)
        hits = [k for k, n in self.avoid_title if _has_word(base, n)]
        if hits:
            reasons.append("Title has: " + ", ".join(hits))

        text = f"{title}\n{description or ''}"
        hits = [k for k, rx in self.avoid_any if rx.search(text)]
        if hits:
            reasons.append("Mentions: " + ", ".join(hits))
        missing = [k for k, rx in self.must_have if not rx.search(text)]
        if missing:
            reasons.append("Missing must-have: " + ", ".join(missing))

        loc_note, loc_reason = _check_location(
            location, self.prefs.locations, self.prefs.remote_abroad
        )
        if loc_reason:
            reasons.append(loc_reason)

        if self.skip and norm_company(company) in self.skip:
            reasons.append("Company is in your skip list")

        return PrefResult(
            passed=not reasons, matched_title=matched, location_note=loc_note, reasons=reasons
        )


# ----------------------------------------------------------------- db ----


@dataclass
class RefilterReport:
    checked: int = 0
    passed: int = 0


async def current_prefs(session: AsyncSession) -> Preferences | None:
    row = (await session.execute(select(m.Preferences))).scalar_one_or_none()
    return Preferences.model_validate(row.data) if row else None


async def refilter(
    session: AsyncSession,
    company_id: uuid.UUID | None = None,
    job_ids: list[uuid.UUID] | None = None,
) -> RefilterReport:
    """Re-tag and re-check jobs (all, one company's, or the given ids). Caller commits.

    Tags (role / level / location type) are always set. The preference check needs
    preferences in the DB; without them pref_pass stays None.
    """
    prefs = await current_prefs(session)
    checker = PrefChecker(prefs) if prefs else None
    report = RefilterReport()
    q = select(m.Job)
    if company_id:
        q = q.where(m.Job.company_id == company_id)
    if job_ids is not None:
        if not job_ids:
            return report
        q = q.where(m.Job.id.in_(set(job_ids)))
    for job in (await session.execute(q)).scalars():
        tags = classify(job.title, job.location)
        job.role_category = tags.role_category
        job.seniority = tags.seniority
        job.location_kind = tags.location_kind
        if checker is None:
            continue
        r = checker.check(
            title=job.title,
            company=job.company_name,
            location=job.location,
            description=job.description,
        )
        job.pref_pass = r.passed
        job.pref_result = r.as_dict()
        report.checked += 1
        report.passed += r.passed
    await session.flush()
    return report
