"""Tag every job with role type, level and location type (rules on title / location, no LLM).

These power the dashboard filters. They describe the job; they do not decide anything.
First matching rule wins, so the order of the lists matters.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.textnorm import CITY_ALIASES, norm


def _rx(*phrases: str) -> re.Pattern[str]:
    return re.compile(r"\b(" + "|".join(phrases) + r")\b")


# ---------------------------------------------------------------- role ----

ROLES: list[tuple[str, re.Pattern[str]]] = [
    ("non_eng", _rx(
        "sales", "account executive", "account manager", "business development", "bdr", "sdr",
        "marketing", "growth marketing", "recruiter", "recruiting", "talent", "hr", "people partner",
        "finance", "accountant", "accounting", "legal", "counsel", "paralegal", "customer success",
        "customer support", "support specialist", "operations", "ops manager", "collections",
        "underwriter", "collection", "product manager", "program manager", "project manager", "designer",
        "design", "content", "copywriter", "community manager", "office", "executive assistant",
        "analyst",
    )),
    ("fde_solutions", _rx(
        "forward deployed", "fde", "solutions engineer", "solution engineer", "sales engineer",
        "customer engineer", "implementation", "technical account", "solutions architect",
        "deployment engineer", "support engineer",
    )),
    ("mobile", _rx("android", "ios", "mobile", "flutter", "react native")),
    ("qa", _rx("qa", "quality", "test", "tester", "testing", "sdet", "automation engineer")),
    ("security", _rx("security", "appsec", "infosec", "devsecops", "red team")),
    ("ai_ml", _rx(
        "ai", "ml", "machine learning", "llm", "genai", "gen ai", "nlp", "computer vision",
        "deep learning", "data scientist", "applied scientist", "research scientist",
        "research engineer", "mlops", "inference", "artificial intelligence",
    )),
    ("data", _rx("data", "analytics engineer", "etl", "bi engineer", "big data")),
    ("devops_infra", _rx(
        "devops", "sre", "site reliability", "infrastructure", "infra", "platform", "cloud",
        "kubernetes", "production engineer", "reliability", "systems engineer", "network",
        "database", "dba",
    )),
    ("fullstack", _rx("full stack", "fullstack")),
    ("frontend", _rx("frontend", "front end", "ui engineer", "react", "angular", "vue", "web engineer")),
    ("backend", _rx("backend", "back end", "api", "java", "golang", "python", "node", "nodejs", "ruby", "rust", "c")),
    ("software", _rx(
        "software", "sde", "developer", "programmer", "product engineer", "member of technical staff",
        "mts", "engineer", "engineering", "founding engineer",
    )),
]
# A title with one of these is engineering work, so the non_eng rule is skipped for it
# ("Sales Engineer" -> FDE / Solutions, "ML Operations Engineer" -> AI / ML).
_ENG_WORDS = _rx("engineer", "developer", "sde", "programmer", "scientist", "mts", "architect")
ROLE_LABELS = {
    "ai_ml": "AI / ML", "fullstack": "Full stack", "frontend": "Frontend", "backend": "Backend",
    "software": "Software (general)", "mobile": "Mobile", "devops_infra": "DevOps / Infra",
    "data": "Data", "qa": "QA / Test", "security": "Security", "fde_solutions": "FDE / Solutions",
    "non_eng": "Non-engineering", "other": "Other",
}


def _title_text(title: str) -> str:
    s = norm(title)
    s = re.sub(r"\bfront end\b", "frontend", s)
    s = re.sub(r"\bback end\b", "backend", s)
    s = re.sub(r"\bfull stack\b", "fullstack", s)
    return s


def role_category(title: str) -> str:
    t = _title_text(title)
    is_eng = bool(_ENG_WORDS.search(t))
    for key, rx in ROLES:
        if key == "non_eng" and is_eng:
            continue
        if rx.search(t):
            return key
    # No rule matched: without any engineering word it is not an engineering job.
    return "other" if is_eng else "non_eng"


# --------------------------------------------------------------- level ----

LEVELS: list[tuple[str, re.Pattern[str]]] = [
    ("manager", _rx(
        "manager", "director", "head", "vp", "vice president", "chief", "cto", "ceo", "coo",
        "engineering leader", "associate director",
    )),
    ("lead_staff", _rx(
        "lead", "staff", "principal", "architect", "distinguished", "fellow", "iv", "v", "4", "5",
    )),
    ("senior", _rx("senior", "sr", "iii", "3")),
    ("intern", _rx("intern", "internship", "trainee", "apprentice")),
    ("entry", _rx(
        "new grad", "graduate", "fresher", "junior", "jr", "entry level", "associate", "i", "1",
    )),
]
LEVEL_LABELS = {
    "intern": "Intern", "entry": "Entry / junior", "mid": "Mid / not stated",
    "senior": "Senior", "lead_staff": "Lead / Staff+", "manager": "Manager+",
}


def seniority(title: str) -> str:
    t = norm(title)
    # Member of Technical Staff is a normal IC title at AI startups, not "staff" level.
    t = re.sub(r"\bmember (of )?(the )?technical staff\b", "mts", t)
    for key, rx in LEVELS:
        if rx.search(t):
            return key
    return "mid"


# ------------------------------------------------------------ location ----

INDIA_WORDS = {
    "india", "ind", "bengaluru", "mumbai", "delhi", "gurugram", "noida", "pune", "hyderabad",
    "chennai", "kolkata", "ahmedabad", "jaipur", "chandigarh", "kochi", "indore", "coimbatore",
    "lucknow", "thiruvananthapuram", "trivandrum", "mysuru", "mysore", "nagpur", "surat",
    "vadodara", "bhubaneswar", "mohali", "faridabad", "ghaziabad", "goa", "visakhapatnam",
    "patna", "ncr", "karnataka", "maharashtra", "telangana", "haryana", "kerala", "gujarat",
    "rajasthan", "punjab", "bihar", "odisha",
}
INDIA_PHRASES = ("tamil nadu", "uttar pradesh", "west bengal", "andhra pradesh", "madhya pradesh")
REMOTE_WORDS = {"remote", "wfh", "anywhere", "worldwide", "global", "distributed"}
GENERIC_WORDS = {
    "work", "from", "home", "hybrid", "onsite", "on", "site", "office", "in", "only", "based",
    "first", "friendly", "flexible", "or", "and", "multiple", "locations", "location", "the",
    "time", "zone", "timezone", "full", "part", "any", "hq", "world",
}
LOCATION_LABELS = {
    "india": "India (onsite / hybrid)", "remote_india": "Remote: India",
    "remote_global": "Remote: anywhere", "remote_abroad": "Remote: other country",
    "abroad": "Abroad (onsite)", "unknown": "Not listed",
}


def _loc_words(location: str) -> tuple[str, set[str]]:
    s = norm(location)
    for alias, canonical in CITY_ALIASES.items():
        s = re.sub(rf"\b{alias}\b", canonical, s)
    words = set(s.split())
    if "work from home" in s:
        words.add("wfh")
    return s, words


def location_kind(location: str | None) -> str:
    if not location or not norm(location):
        return "unknown"
    s, words = _loc_words(location)
    in_india = bool(words & INDIA_WORDS) or any(p in s for p in INDIA_PHRASES)
    leftover = words - GENERIC_WORDS - REMOTE_WORDS - INDIA_WORDS
    if words & REMOTE_WORDS:
        if in_india:
            return "remote_india"
        return "remote_abroad" if leftover else "remote_global"
    if in_india:
        return "india"
    return "abroad" if leftover else "unknown"


# ---------------------------------------------------------------- all -----


@dataclass(frozen=True)
class Tags:
    role_category: str
    seniority: str
    location_kind: str


def classify(title: str, location: str | None) -> Tags:
    return Tags(role_category(title), seniority(title), location_kind(location))
