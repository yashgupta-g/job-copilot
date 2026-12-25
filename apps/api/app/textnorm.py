"""Tiny text helpers shared by ingest, classify and prefilter. No app imports (avoids cycles)."""

from __future__ import annotations

import re

# Same city written differently on different sites. Grows as we add Indian sources.
CITY_ALIASES = {
    "bangalore": "bengaluru",
    "gurgaon": "gurugram",
    "bombay": "mumbai",
    "new delhi": "delhi",
    "calcutta": "kolkata",
    "madras": "chennai",
}
_COMPANY_SUFFIXES = re.compile(
    r"\b(private limited|pvt ltd|pvt|ltd|limited|inc|llc|technologies|technology|labs)\b"
)


def norm(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def norm_company(s: str) -> str:
    return re.sub(r"\s+", " ", _COMPANY_SUFFIXES.sub("", norm(s))).strip()
