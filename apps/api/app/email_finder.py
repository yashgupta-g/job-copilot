"""Work-email guesser: the same idea as paid email finders, kept small and honest.

1. Find the company mail domain: one you set, else the domain of a known email at the
   same company, else the company website, else a guess from the company name
   ("Razorpay" -> razorpay.com / .in / .ai / .io / .co, first one with a mail server).
2. Learn the company's pattern from a known email there (priya.sharma@x.com -> first.last).
3. Ask DNS if the domain has a mail server (MX). DNS only: we never connect to the mail
   server or send anything, so a guess stays a guess (marked "pattern" or "guess").

Paid tools also do an SMTP "RCPT TO" probe. We skip it: home ISPs block port 25, and
probing many addresses gets your IP blocklisted.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

import dns.asyncresolver
import dns.exception
import dns.resolver
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import models as m
from app.contacts import FREE_MAIL, _domain_fits_company, domain_of, split_name
from app.textnorm import norm_company

# Most common work-email patterns first (Assumption: order from public pattern surveys).
PATTERNS: dict[str, str] = {
    "first.last": "{f}.{l}",
    "first": "{f}",
    "firstlast": "{f}{l}",
    "flast": "{fi}{l}",
    "f.last": "{fi}.{l}",
    "first_last": "{f}_{l}",
    "firstl": "{f}{li}",
    "last.first": "{l}.{f}",
    "first-last": "{f}-{l}",
    "last": "{l}",
}


def render(pattern: str, first: str, last: str) -> str | None:
    fmt = PATTERNS[pattern]
    if not first or ("{l" in fmt and not last):
        return None
    return fmt.format(f=first, l=last, fi=first[:1], li=last[:1])


def detect_pattern(name: str, email: str) -> str | None:
    """Which pattern turns this name into this email's local part."""
    first, last = split_name(name)
    local = email.split("@", 1)[0].lower()
    for p in PATTERNS:
        if render(p, first, last) == local:
            return p
    return None


def candidates(name: str, domain: str, preferred: str | None = None) -> list[str]:
    first, last = split_name(name)
    order = ([preferred] if preferred else []) + [p for p in PATTERNS if p != preferred]
    out: list[str] = []
    for p in order:
        local = render(p, first, last)
        if local and f"{local}@{domain}" not in out:
            out.append(f"{local}@{domain}")
    return out


_mx_cache: dict[str, bool | None] = {}


async def has_mx(domain: str) -> bool | None:
    """True = domain has a mail server. False = it does not. None = DNS did not answer."""
    if domain in _mx_cache:
        return _mx_cache[domain]
    resolver = dns.asyncresolver.Resolver()
    resolver.lifetime = 5.0
    try:
        answer = await resolver.resolve(domain, "MX")
        ok: bool | None = any(str(r.exchange).strip(".") for r in answer)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        ok = False
    except (dns.exception.DNSException, OSError):
        ok = None
    if ok is not None:
        _mx_cache[domain] = ok
    return ok


@dataclass
class FindResult:
    domain: str | None
    mx: bool | None
    pattern: str | None
    note: str


GUESS_TLDS = ("com", "in", "ai", "io", "co")
# Words in legal / long company names that are rarely part of the mail domain.
_FILLER = {
    "software", "technologies", "technology", "solutions", "services", "systems", "india",
    "global", "group", "private", "limited", "pvt", "ltd", "inc", "llc", "llp", "corp",
    "corporation", "company", "the",
}


async def guess_domain(company: str | None) -> str | None:
    """'Razorpay Software Pvt Ltd' -> razorpay.com if it has a mail server. A guess: a short or
    common name can belong to another company (zeta.com is not Zeta Suite), so callers say so."""
    words = [w for w in norm_company(company or "").split() if w not in _FILLER]
    slug = re.sub(r"[^a-z0-9]", "", "".join(words))
    if len(slug) < 3:
        return None
    for tld in GUESS_TLDS:
        domain = f"{slug}.{tld}"
        mx = await has_mx(domain)
        if mx:
            return domain
        if mx is None:  # DNS is not answering: stop, don't hammer it
            return None
    return None


async def _company_domain(
    session: AsyncSession, c: m.Contact
) -> tuple[str | None, list[tuple[str, str]], bool]:
    """(domain, [(name, email)] known at this company, domain_was_guessed_from_name)."""
    known: list[tuple[str, str]] = []
    if c.company_key:
        rows = await session.execute(
            select(m.Contact.name, m.Contact.email).where(
                m.Contact.company_key == c.company_key,
                m.Contact.email_status == "known",
                m.Contact.email.is_not(None),
                m.Contact.id != c.id,
            )
        )
        known = [(n, e) for n, e in rows.all()]
    if c.email_domain:
        return c.email_domain, known, False
    # Learn the domain only from emails that look like the company's (a shared personal
    # email such as priya@priyan.dev must not become "the Razorpay domain").
    domains = Counter(
        d for _, e in known
        if (d := domain_of(e)) and d not in FREE_MAIL and _domain_fits_company(d, c.company_name or "")
    )
    if domains:
        return domains.most_common(1)[0][0], known, False
    if c.company_id:
        co = await session.get(m.Company, c.company_id)
        for url in (co.website, co.careers_url) if co else ():
            if d := domain_of(url):
                return d, known, False
    guessed = await guess_domain(c.company_name)
    return guessed, known, guessed is not None


async def find_email(session: AsyncSession, c: m.Contact) -> FindResult:
    """Fill c.email_candidates (and c.email when it is not already known). Caller commits."""
    first, _ = split_name(c.name)
    if c.email_status == "known" and c.email:
        return FindResult(domain_of(c.email), None, None, "Email already known, nothing to guess.")
    if not first:
        return FindResult(None, None, None, "This contact has no person name to build an email from.")
    domain, known, guessed = await _company_domain(session, c)
    if not domain:
        return FindResult(
            None, None, None,
            "No company email domain found. Set the email domain (e.g. company.com) and try again.",
        )
    patterns = Counter(p for n, e in known if domain_of(e) == domain and (p := detect_pattern(n, e)))
    pattern = patterns.most_common(1)[0][0] if patterns else None
    mx = await has_mx(domain)
    cands = candidates(c.name, domain, pattern)
    c.email_domain = domain
    c.email_candidates = cands[:6]
    if mx is False:
        c.email, c.email_status = None, "no_mx"
        return FindResult(domain, mx, pattern, f"{domain} has no mail server. Check the domain.")
    c.email = cands[0] if cands else None
    c.email_status = ("pattern" if pattern else "guess") if c.email else None
    if pattern:
        note = f"Built with the {pattern} pattern seen on a known {domain} email. Likely right."
    else:
        note = f"Common pattern guess. {domain} accepts mail, but this address is not verified."
    if guessed:
        note += f" The domain {domain} was guessed from the company name: check it is theirs."
    if mx is None:
        note += " (DNS did not answer, mail server not checked.)"
    return FindResult(domain, mx, pattern, note)


@dataclass
class BatchResult:
    checked: int = 0
    found: int = 0
    no_domain: int = 0
    no_mx: int = 0


async def find_emails(session: AsyncSession, contacts: list[m.Contact]) -> BatchResult:
    """Run find_email on each contact without a known email. Caller commits."""
    out = BatchResult()
    for c in contacts:
        if c.email_status == "known" and c.email:
            continue
        out.checked += 1
        r = await find_email(session, c)
        if c.email_status in ("pattern", "guess"):
            out.found += 1
        elif c.email_status == "no_mx":
            out.no_mx += 1
        elif r.domain is None:
            out.no_domain += 1
    return out
