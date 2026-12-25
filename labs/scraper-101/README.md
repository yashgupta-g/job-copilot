# Scraper 101: a web scraping learning lab

Learn how scrapers work by building one, step by step, on sites **made for scraping practice**:

- https://books.toscrape.com (fake book shop)
- https://quotes.toscrape.com (quotes, with a login form, a JavaScript page and an infinite scroll page)

Zyte, a scraping company, runs both sites so people can practise without harming anyone. Every technique here is the same one used on real sites. The only thing that changes is the target, and choosing a target that allows scraping is what makes a scraper legal and safe.

This lab is separate from the Job Copilot app. It has its own venv and touches nothing in `apps/`.

## Setup

```bash
cd labs/scraper-101
uv venv --python 3.12
uv pip install -e '.[dev]'
.venv/bin/pytest -q                      # offline tests, no network
```

## Web UI (easiest way to learn)

```bash
.venv/bin/python -m scraper101.webapp     # then open http://localhost:3020
```

| Page | What you do there |
|---|---|
| How scrapers work | The 6 steps on one page, and why not LinkedIn with a dummy account |
| Lesson 1 to 6 | Read the explanation, press Run, watch the output live (blue = real request, green = cache), read the code next to it |
| Selector playground | Fetch a practice page, type any CSS selector, see what it matches (presets included) |
| Saved data | Rows in `books.sqlite` and `tracking.sqlite`, cache size, reset buttons |

Built on Python's own `http.server`, so nothing extra to install. It listens on `127.0.0.1` only, runs only the 6 lesson files, and the playground only fetches books.toscrape.com and quotes.toscrape.com through the same polite client. Code: `scraper101/webapp.py` + `scraper101/static/`.

Optional, only for lesson 4 `--browser`:

```bash
uv pip install -e '.[browser]'
.venv/bin/playwright install chromium     # downloads ~150 MB
```

## How a scraper works, in 6 steps

| # | Step | What it means | Where in this lab |
|---|---|---|---|
| 1 | **Fetch** | Send an HTTP request, get HTML or JSON back | `scraper101/polite.py` |
| 2 | **Parse** | Turn the HTML into a tree and pick out fields with CSS selectors | `scraper101/parsers.py` |
| 3 | **Follow links** | Go to the next page and to each item's detail page | lesson 2 |
| 4 | **Store** | Save rows to CSV / SQLite / Postgres | lesson 2, `scraper101/store.py` |
| 5 | **Dedupe** | Use a unique key (URL or id), so a re-run updates rows instead of copying them | lesson 2 (upsert) |
| 6 | **Schedule** | Run every few hours, detect new / changed / gone items | lesson 6 |

Around all 6 steps sits **politeness**: an honest User-Agent, a robots.txt check, a delay between requests, backoff on errors, and a cache. That is all in `polite.py`, and every lesson uses it.

## Lessons

| Lesson | Run | Technique | What you see |
|---|---|---|---|
| 1 | `.venv/bin/python lessons/01_static_list.py` | Static HTML + CSS selectors | 20 books with price, stars, stock |
| 2 | `.venv/bin/python lessons/02_pagination_detail.py --max-pages 2` | Pagination, detail pages, CSV + SQLite upsert | 40 books; re-run gives 0 new rows and 0 network requests (cache) |
| 3 | `.venv/bin/python lessons/03_login_session.py` | Login: CSRF token, POST form, cookie session | Goodreads links: 0 logged out, 10 logged in |
| 4 | `.venv/bin/python lessons/04_js_rendered.py [--browser]` | JavaScript pages: find data hidden in `<script>`; optional headless browser | Selectors find 0, script data gives 10 |
| 5 | `.venv/bin/python lessons/05_hidden_api.py` | Find the JSON API in DevTools Network tab, call it directly | 100 quotes from 10 API pages |
| 6 | `.venv/bin/python lessons/06_change_tracking.py [--simulate]` | Content hash per item; new / changed / gone between runs | Run 1: 20 new. With `--simulate`: 1 changed, 1 gone |

Each lesson file starts with a long comment explaining the what and the why. Read it before running.

Output goes to `out/` (CSV, SQLite). Cached pages go to `.cache/`. Delete either folder to start fresh.

## How commercial LinkedIn scraper APIs work (concept only)

Sites like Anysite, Looot and the old Proxycurl sell "LinkedIn data by API". Their setup is not public, so this section is **Assumption** (the usual setup, as widely described), except where marked **Fact**.

| Part | What it does | Which lesson it grows from |
|---|---|---|
| **Account pools** | Hundreds of logged-in LinkedIn accounts (fake, bought or rented), because most profile data needs a login | Lesson 3 (sessions), times hundreds |
| **Residential proxies** | Traffic sent through home internet connections in many countries, so the requests look like normal users and dodge IP blocks | none (we never do this) |
| **Headless browsers** | Real Chrome with no screen, to run LinkedIn's JavaScript and pass its checks | Lesson 4 `--browser` |
| **Hidden API calls** | Calling LinkedIn's internal JSON endpoints (like lesson 5) with a logged-in cookie | Lesson 5 |
| **Anti-detection** | Faking browser fingerprints, random delays, solving captchas | none (we never do this) |
| **Selector fixing team** | LinkedIn changes its pages often; someone fixes the parsers every week | Lesson tests (`tests/`) |
| **Database + resale** | Store millions of profiles, sell lookups by the call | Lessons 2 and 6, at huge scale |

Why this is risky, not just hard:

- **Fact:** LinkedIn sued Proxycurl in January 2025 for making fake accounts and scraping member data at scale. Proxycurl shut down in July 2025, and LinkedIn announced it had won the case. A similar case against ProAPIs is still going.
- **Fact:** LinkedIn's User Agreement bans bots, scrapers, and fake accounts (each person may only have one account, in their own real name). A "dummy account" is already a fake account, so it breaks the rules before the first request.
- Detection is good: bot-like sessions get restricted or banned. If any trail links the dummy account to you (same phone, same IP, same browser), your real account can be hit too (**Assumption**, based on how such systems usually work).
- Scraping and keeping other people's personal data (names, emails, phone numbers) may bring in India's data protection law (DPDP Act, 2023). How it applies here is an **Assumption**; check with a lawyer before collecting personal data at scale.
- The Job Copilot project rules also forbid bot logins to LinkedIn / Naukri / Wellfound and storing their passwords.

So: learn the skills here, then use them on targets that allow it (see below).

## Etiquette checklist (use on any site)

- [ ] Read the site's **Terms of Use**. If they ban scraping, stop, or look for an official API or data export.
- [ ] Check **robots.txt** (`polite.py` does it for you and refuses disallowed paths).
- [ ] Prefer an **official or public API** over HTML (Greenhouse, Lever, Ashby, RSS feeds).
- [ ] Use an **honest User-Agent**. Don't pretend to be a browser.
- [ ] **Rate limit**: 1 request a second or slower, one at a time. Stop at the first 429.
- [ ] **Cache** while developing, so fixing a parser does not re-hit the site.
- [ ] **Don't log in** on sites that ban bots. Never with a fake account.
- [ ] **No personal data hoarding**: keep only what you need, delete what you don't.
- [ ] **Credit and link back** when a site's terms ask for it (Himalayas, Remotive, Jobicy and Remote OK all do).

Good real targets to practise on next: public job APIs (Greenhouse, Lever, Ashby), RSS feeds (WeWorkRemotely), Hacker News "Who is hiring" (official Firebase API), your own websites, sites with open data licences.

## How this maps to Job Copilot

| Lab idea | Job Copilot code |
|---|---|
| Fetch + parse a public JSON API (lesson 5) | `apps/api/app/sources/greenhouse.py`, `lever.py`, `ashby.py`, `himalayas.py`, `remoteok.py` ... |
| Find data inside the page (lesson 4) | `apps/api/app/sources/yc.py` reads the `data-page` JSON on YC job pages |
| Polite delay, stop at 429 (polite.py) | `himalayas.py` (2 s apart, stop at 429), YC batch (1 request every 3 s, oldest first) |
| Unique key + upsert (lesson 2) | `apps/api/app/ingest.py`: same (source, external_id) = update |
| Dedupe across sources | `ingest.py`: same company + title + city = one job with several sources |
| New / changed / gone (lesson 6) | `ingest.py`: posting missing from the board = closed; board jobs close after 3 days unseen |
| Schedule | `apps/api/app/celery_app.py`: Celery beat runs fetchers every 2 to 6 hours |
| Page the user is viewing, one click (no crawling) | `apps/extension`: reads only the open tab when you click |

## Tests

```bash
.venv/bin/pytest -q
```

Tests parse saved pages in `tests/fixtures/` (saved 2026-12-17). No network. If a site changes its layout, save a fresh copy of the page there and the failing test shows which field broke.
