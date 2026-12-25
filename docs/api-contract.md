# API contract (Phase 1 + preference filter + tags + boards + capture + contacts)

Base URL (local): `http://localhost:8010`. All JSON. Timestamps are ISO 8601 UTC strings.
CORS allows `http://localhost:3010` (the web dashboard). The browser extension calls the API from its own pages with `host_permissions` for `http://localhost:8010/*`, so it needs no CORS entry.

Backend owns `apps/api`, frontend owns `apps/web`. If either side needs a change, update this file first.

## Types

```ts
type JobSourceRef = {
  source: string;          // company ATS: "greenhouse" | "lever" | "ashby" | "yc" | "keka"
                           //   | "workday" | "zoho_recruit" | "freshteam"
                           // remote boards: "himalayas" | "jobicy" | "remoteok" | "remotive"
                           //   | "weworkremotely" | "workingnomads" | "hn"
                           // extension capture: "linkedin" | "naukri" | "web"
  url: string | null;      // public job page link
};

type MatchReason = { text: string; fact_keys: string[] };  // resume facts the point relies on
type Verdict = "strong" | "good" | "stretch" | "weak";      // score >= 75, >= 60, >= 40, below
type Label = "good" | "maybe" | "bad";                       // your own verdict on a job

type MatchSummary = {      // latest Claude score; null = not scored
  score: number;           // 0-100 = sum of parts
  verdict: Verdict;
  parts: Record<string, number>;  // skills 0-40, level 0-25, role 0-15, place 0-10, terms 0-10
  reasons: MatchReason[];
  missing_skills: string[];
  red_flags: string[];
  model: string;           // model that answered (a refusal fallback can change it)
  scored_at: string;
  current: boolean;        // made with the active resume and the current prompt version
  cost_usd: number | null; // estimate from tokens and list prices
};

type JobFacts = {          // what Claude read from the job text (jobs.normalized)
  role_summary: string;
  must_have_skills: string[];
  nice_to_have_skills: string[];
  min_years: number | null;
  work_mode: "remote" | "hybrid" | "onsite" | "unclear";
  locations: string[];
  remote_scope: string | null;
  salary: string | null;
  limits: string[];
};

type EvalRow = { job_id: string; title: string; company_name: string; label: Label;
                 score: number | null; verdict: Verdict | null; agree: boolean | null };
type Agreement = { labeled: number; scored: number; agreed: number; rate: number | null;
                   target: number; min_labels: number; ready: boolean; rows: EvalRow[] };
type ScoringStatus = {
  configured: boolean;     // ANTHROPIC_API_KEY present
  model: string; effort: string; prompt_version: string;
  auto: boolean;           // SCORE_AUTO
  daily_limit: number; scored_24h: number; cost_24h_usd: number;
  waiting: number;         // open fitting jobs without a current score
  agreement: Agreement;    // labels vs score bands (good = strong/good, maybe = stretch, bad = weak)
};

type RoleCategory = "ai_ml" | "fullstack" | "frontend" | "backend" | "software" | "mobile"
  | "devops_infra" | "data" | "qa" | "security" | "fde_solutions" | "non_eng" | "other";
type Seniority = "intern" | "entry" | "mid" | "senior" | "lead_staff" | "manager";  // mid = also "not stated"
type LocationKind = "india" | "remote_india" | "remote_global" | "remote_abroad" | "abroad" | "unknown";

type Facets = {            // counts of OPEN jobs per value, with all other active filters applied
  role: Record<RoleCategory, number>;
  level: Record<Seniority, number>;
  loc: Record<LocationKind, number>;
  pref: { pass: number; fail: number };
  source: Record<string, number>;  // only sources that have matching jobs, biggest first
};

type Board = {             // a remote job board feed
  key: string;             // same as JobSourceRef.source
  name: string;            // "Himalayas", "Remote OK", ...
  site: string;            // board home page (credit link, required by their terms)
  enabled: boolean;
  last_fetched_at: string | null;
  last_error: string | null;
  last_count: number | null;  // postings returned by the last run
  open_jobs: number;
};

type CaptureIn = {         // POST /capture body (browser extension)
  source: "linkedin" | "naukri" | "web";
  url: string;             // http(s) page URL
  external_id?: string | null;  // LinkedIn / Naukri job id; else the URL (no query) is the id
  title: string;           // 2-300 chars
  company: string;         // 1-200 chars
  location?: string | null;
  description?: string | null;  // plain text, <= 60,000 chars
  posted_at?: string | null;
  people?: PersonIn[];     // <= 10, hiring team shown on the page; saved as contacts linked to the job
};

type CaptureOut = {
  result: "new" | "merged" | "updated";  // new job | added to a job we already had | seen before
  job: JobListItem;
  people_saved: number;    // CaptureIn.people saved as contacts (0 when none sent)
};

// ---- contacts (people you know, recruiters, founders, HR emails)
type ContactRelation = "recruiter" | "hr" | "hiring_manager" | "founder" | "employee" | "other";
type ContactStatus = "new" | "to_contact" | "messaged" | "replied" | "referred" | "closed";
type EmailStatus = "known" | "pattern" | "guess" | "no_mx";
//   known   = from your CSV, a page, or typed by you
//   pattern = guessed with the pattern of a known email at the same company (good guess)
//   guess   = most common pattern, domain accepts mail (not verified)
//   no_mx   = domain has no mail server, guesses are useless
type ContactSource = "linkedin_csv" | "extension" | "yc" | "jd_text" | "website" | "manual";

type Contact = {
  id: string;
  name: string;
  title: string | null;            // headline / position
  company_name: string | null;
  company_id: string | null;       // set when the company is on the watchlist
  profile_url: string | null;      // LinkedIn or other profile, http(s)
  email: string | null;
  email_status: EmailStatus | null;
  email_domain: string | null;     // company mail domain used by the email finder (you can set it)
  email_candidates: string[];      // other guesses, best first
  phone: string | null;            // only when the person shared it (LinkedIn Contact info) or you typed it
  relation: ContactRelation;
  source: ContactSource;
  is_connection: boolean;          // in your LinkedIn connections export
  connected_on: string | null;     // YYYY-MM-DD
  status: ContactStatus;           // outreach pipeline
  notes: string | null;
  last_contacted_at: string | null;
  created_at: string;
  updated_at: string;
};

type ContactList = {
  items: Contact[];
  total: number;
  counts: { status: Record<ContactStatus, number>; relation: Record<ContactRelation, number>; connections: number };
};

type JobContact = Contact & {
  link: "hiring_team" | "same_company";  // saved with this job | works at the same company
};

type PersonIn = {          // one person shown on a job page (hiring team / poster)
  name: string;            // 1-200 chars
  title?: string | null;   // <= 300
  profile_url?: string | null;  // http(s)
};

type ContactIn = {         // POST /contacts
  name: string;            // 1-200 chars
  title?: string | null;
  company?: string | null;
  profile_url?: string | null;
  email?: string | null;
  phone?: string | null;   // <= 40
  relation?: ContactRelation;   // default: guessed from title
  notes?: string | null;
  source?: "extension" | "manual";  // default "manual"
  job_id?: string | null;  // link to a job (as hiring_team)
};

type ContactPatch = {      // PATCH /contacts/{id}: send only what changes
  status?: ContactStatus;  // "messaged" also sets last_contacted_at
  notes?: string | null;
  email?: string | null;   // a typed email becomes email_status "known"
  phone?: string | null;
  email_domain?: string | null;
  relation?: ContactRelation;
  title?: string | null;
  company?: string | null;
};

type ImportOut = { rows: number; new: number; updated: number; skipped: number; emails: number };  // emails = work emails guessed

type FindEmailsOut = {     // POST /contacts/find-emails
  checked: number;         // contacts looked at (known emails are left alone)
  found: number;           // got a guessed / pattern email
  no_domain: number;       // no company mail domain found
  no_mx: number;           // domain has no mail server
};

type PagePersonIn = {      // one person card read from a LinkedIn list page by the extension
  name: string;            // 1-200 chars. "LinkedIn Member" (hidden name) is skipped
  headline?: string | null;  // <= 300, saved as title
  current?: string | null;   // <= 300, search page "Current: X at Y" line; used to find the company
  company?: string | null;   // <= 200; else taken from " at " / " @ " in current or headline
  profile_url: string;     // must be a linkedin.com/in/ URL
  degree?: "1st" | "2nd" | "3rd" | null;
  connected_on?: string | null;  // YYYY-MM-DD ("Connected on ..." on the connections page)
};

type PagePeopleIn = {      // POST /contacts/bulk
  page: "connections" | "search" | "company_people" | "other";
  people: PagePersonIn[];  // 1-200
  find_emails?: boolean;   // default false: also guess work emails for people without one
};

type FindEmailOut = {
  contact: Contact;
  domain: string | null;   // null = no company domain known, set email_domain first
  mx: boolean | null;      // domain has a mail server
  pattern: string | null;  // e.g. "first.last" learned from a known email at this company
  note: string;            // plain-English result
};

type ScanSiteIn = { url: string; company: string };  // company website (http(s)), company name
type ScanSiteOut = {
  pages: string[];         // pages read (max 3, robots.txt respected)
  found: string[];         // emails on those pages at the company's domain
  saved: number;           // new contacts saved (HR-style addresses only)
  note: string | null;
};

type PrefSummary = {       // free preference filter (preferences.yaml), no LLM
  passed: boolean;
  matched_title: string | null;  // which target_titles entry matched
  location_note: string | null;  // "Bengaluru" | "Remote India" | "not listed" | ...
  reasons: string[];             // why it was filtered out; [] when passed
};

type JobListItem = {
  id: string;              // uuid
  title: string;
  company_name: string;
  company_id: string | null;
  location: string | null;
  posted_at: string | null;
  first_seen_at: string;
  last_seen_at: string;
  is_open: boolean;
  sources: JobSourceRef[]; // >= 1
  pref: PrefSummary | null;     // null = not checked yet (no preferences loaded)
  role_category: RoleCategory | null;  // rule-based tags (app/classify.py); null = not tagged yet
  seniority: Seniority | null;
  location_kind: LocationKind | null;
  match: MatchSummary | null;
  label: Label | null;          // your verdict, for the agreement check
  status: string | null;        // application status, always null in Phase 1
};

type JobDetail = JobListItem & {
  description: string | null;   // PLAIN TEXT (HTML already stripped). Render as text, never as HTML.
  job_facts: JobFacts | null;   // after scoring
};

type Company = {
  id: string;
  name: string;
  ats: string;             // "greenhouse" | "lever" | "ashby" | "yc" | "keka" | "workday"
                           // | "zoho_recruit" | "freshteam"
  ats_slug: string | null;
  careers_url: string | null;
  website: string | null;  // company home page (YC companies get it from YC), used for email domain
  watch: boolean;
  last_fetched_at: string | null;
  last_error: string | null;   // last fetch error message, null when last fetch was OK
  open_jobs: number;
};

type Stats = {
  resume_versions: number;
  active_resume_facts: number;
  answers: number;
  companies: number;
  watched_companies: number;
  jobs: number;
  open_jobs: number;
  open_jobs_pref_pass: number;    // open jobs that pass the preference filter
  jobs_last_24h: number;          // first_seen_at within 24h
  jobs_by_source: Record<string, number>;
  applications: number;
  last_fetch_at: string | null;   // max(companies.last_fetched_at)
};
```

## Endpoints

| Method | Path | Returns |
|---|---|---|
| GET | `/health` | `{ db: "ok"\|"down", redis: "ok"\|"down", ok: boolean }` |
| GET | `/stats` | `Stats` |
| GET | `/jobs` | `{ items: JobListItem[], total: number }` |
| GET | `/jobs/facets` | `Facets`. Takes the same query params as `/jobs` (except sort / limit / offset). |
| GET | `/jobs/{id}` | `JobDetail` (404 `{detail}` if missing) |
| GET | `/companies` | `Company[]` (sorted by name) |
| GET | `/boards` | `Board[]` |
| POST | `/capture` | `CaptureOut` (422 on bad body). Same posting saved twice = `updated`. |
| GET | `/jobs/{id}/contacts` | `JobContact[]`: people saved with this job, then people at the same company (connections first) |
| GET | `/contacts` | `ContactList`. Query: `q` (name / title / company / email), `status`, `relation` (comma lists), `source`, `connection` (`true`), `limit` 1-200 (50), `offset` |
| POST | `/contacts` | `Contact` (201). Same profile URL / email / name+company = updated, not duplicated. |
| PATCH | `/contacts/{id}` | `Contact` |
| DELETE | `/contacts/{id}` | 204 |
| POST | `/contacts/import/linkedin` | `ImportOut`. Body `{ csv: string }`: Connections.csv from LinkedIn "Get a copy of your data". Re-import updates, never duplicates. |
| POST | `/contacts/bulk` | `ImportOut`. Body `PagePeopleIn`: people the user saw on a LinkedIn list page, read by the extension on click (no LinkedIn requests). `page=connections` or `degree=1st` marks them as connections. Same dedupe as `/contacts`. |
| POST | `/contacts/find-emails` | `FindEmailsOut`. Body `{ ids: string[] }` (1-200). Runs the email finder on each; contacts with a known email are skipped. |
| POST | `/contacts/{id}/find-email` | `FindEmailOut`. Guesses work emails + checks the domain's mail server (DNS only, no email is sent). |
| POST | `/contacts/scan-site` | `ScanSiteOut`. Reads up to 3 pages of a company website for HR emails. |
| POST | `/jobs/{id}/score` | `JobDetail`. Scores one job with Claude now (10-40 s). 503 `{detail}` when no API key / key rejected / rate limited, 502 when the call failed. Not counted against the daily batch limit. |
| POST | `/jobs/{id}/label` | `JobDetail`. Body `{ label: Label, note?: string }`. Replaces your label. |
| DELETE | `/jobs/{id}/label` | 204 |
| GET | `/scoring` | `ScoringStatus` |
| POST | `/scoring/run` | 202 `{ queued: true, task_id }`. Body `{ limit: 1-200 }` (10). Background scoring of waiting jobs, newest first, capped by `SCORE_DAILY_LIMIT`. 503 without an API key. |
| POST | `/fetch` | 202 `{ queued: true, task_id: string }`. Queues a fetch of all watched companies. Optional query `company_id` to fetch one. |

### `GET /jobs` query params (all optional)

| Param | Meaning | Default |
|---|---|---|
| `q` | case-insensitive search in title + company name | none |
| `company_id` | filter one company | none |
| `source` | comma list of sources, e.g. `himalayas,linkedin` (job seen on any of them) | none |
| `open` | `true` / `false` | `true` |
| `since_hours` | only jobs first seen in last N hours | none |
| `pref` | `pass` (fits preferences) \| `fail` (filtered out) \| `all` | `all` |
| `role` | comma list of `RoleCategory`, e.g. `ai_ml,backend` | none |
| `level` | comma list of `Seniority`, e.g. `entry,mid` | none |
| `loc` | comma list of `LocationKind`, e.g. `india,remote_india,remote_global` | none |
| `min_score` | 0-100: only jobs whose latest score is at least this | none |
| `sort` | `first_seen_desc` \| `posted_desc` \| `title_asc` \| `score_desc` (unscored last) | `first_seen_desc` |
| `limit` | 1-200 | 50 |
| `offset` | >= 0 | 0 |
