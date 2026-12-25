"""Shared bits for remote job boards (one feed with many companies, not one company's ATS)."""

from __future__ import annotations

import html
from datetime import UTC, datetime

from app.sources.base import clean_title


def remote_location(region: str | None) -> str:
    """Boards list only remote jobs. 'US Only' -> 'Remote - US Only', '' -> 'Remote'."""
    region = clean_title(region or "")
    return f"Remote - {region}" if region else "Remote"


def text(value) -> str:
    """Board titles / names sometimes carry HTML entities ('R&amp;D')."""
    return clean_title(fix_mojibake(html.unescape(str(value or ""))) or "")


def fix_mojibake(value: str | None) -> str | None:
    """Undo UTF-8 text that was decoded as Latin-1 once ('Weâ\x80\x99re' -> 'We're').
    Remote OK descriptions come like this. Left unchanged if it does not round-trip."""
    if not value or not any(c in value for c in "âÃ"):
        return value
    for enc in ("latin-1", "cp1252"):
        try:
            return value.encode(enc).decode("utf-8")
        except UnicodeError:
            continue
    return value


def epoch(value) -> datetime | None:
    try:
        return datetime.fromtimestamp(float(value), tz=UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def salary(lo, hi, currency: str | None = None, period: str | None = None) -> str | None:
    try:
        lo_n, hi_n = int(float(lo or 0)), int(float(hi or 0))
    except (TypeError, ValueError):
        return None
    if not lo_n and not hi_n:
        return None
    rng = f"{lo_n:,} - {hi_n:,}" if lo_n and hi_n else f"{lo_n or hi_n:,}"
    return " ".join(x for x in (currency or "USD", rng, period or "") if x)


def with_header(lines: list[tuple[str, str | None]], body: str | None) -> str | None:
    head = "\n".join(f"{k}: {v}" for k, v in lines if v)
    return "\n\n".join(x for x in (head, body) if x) or None
