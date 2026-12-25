/**
 * Typed client for the Job Copilot API.
 * Types mirror docs/api-contract.md exactly. If the contract changes, change it
 * there first, then here.
 */

/** The API address the browser uses. Baked into the client bundle at build time. */
export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8010").replace(/\/+$/, "");

/**
 * Base URL for a request. Today every fetch runs in the browser, but if one ever
 * runs on the server (e.g. inside Docker, where localhost isn't the API) it uses
 * API_INTERNAL_URL (compose sets http://api:8000). Never use this for display:
 * it differs between server and browser.
 */
function baseUrl(): string {
  if (typeof window === "undefined") {
    return (process.env.API_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8010").replace(/\/+$/, "");
  }
  return API_URL;
}

// ---------------------------------------------------------------- types

export type JobSourceRef = {
  /** Company ATS (greenhouse, lever, ashby, yc, keka, workday, zoho_recruit, freshteam), remote board (himalayas, jobicy, remoteok,
   *  remotive, weworkremotely, workingnomads, hn) or extension capture (linkedin, naukri, web). */
  source: string;
  url: string | null;
};

export type MatchReason = { text: string; fact_keys: string[] }; // resume facts the point relies on

export type Verdict = "strong" | "good" | "stretch" | "weak"; // >= 75, >= 60, >= 40, below
export type Label = "good" | "maybe" | "bad";

export type MatchSummary = {
  score: number; // 0-100, sum of the rubric parts
  verdict: Verdict;
  parts: Record<string, number>; // skills / level / role / place / terms
  reasons: MatchReason[];
  missing_skills: string[];
  red_flags: string[];
  model: string;
  scored_at: string;
  current: boolean; // scored with the active resume and the current prompt
  cost_usd: number | null;
};

export type JobFacts = {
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

/** Rule-based tags (app/classify.py). Keys and labels for the filter chips. */
export const ROLE_LABELS = {
  ai_ml: "AI / ML",
  fullstack: "Full stack",
  frontend: "Frontend",
  backend: "Backend",
  software: "Software (general)",
  mobile: "Mobile",
  devops_infra: "DevOps / Infra",
  data: "Data",
  qa: "QA / Test",
  security: "Security",
  fde_solutions: "FDE / Solutions",
  non_eng: "Non-engineering",
  other: "Other",
} as const;
export const LEVEL_LABELS = {
  intern: "Intern",
  entry: "Entry / junior",
  mid: "Mid / not stated",
  senior: "Senior",
  lead_staff: "Lead / Staff+",
  manager: "Manager+",
} as const;
export const LOCATION_LABELS = {
  india: "India (onsite / hybrid)",
  remote_india: "Remote: India",
  remote_global: "Remote: anywhere",
  remote_abroad: "Remote: other country",
  abroad: "Abroad (onsite)",
  unknown: "Not listed",
} as const;
export type RoleCategory = keyof typeof ROLE_LABELS;
export type Seniority = keyof typeof LEVEL_LABELS;
export type LocationKind = keyof typeof LOCATION_LABELS;

export type Facets = {
  role: Record<RoleCategory, number>;
  level: Record<Seniority, number>;
  loc: Record<LocationKind, number>;
  pref: { pass: number; fail: number };
  source: Record<string, number>; // only sources with matching jobs, biggest first
};

/** A remote job board feed and its last run. */
export type Board = {
  key: string; // same as JobSourceRef.source
  name: string;
  site: string;
  enabled: boolean;
  last_fetched_at: string | null;
  last_error: string | null;
  last_count: number | null;
  open_jobs: number;
};

/** Free preference filter (preferences.yaml). No LLM. */
export type PrefSummary = {
  passed: boolean;
  matched_title: string | null;
  location_note: string | null;
  reasons: string[]; // why it was filtered out; [] when passed
};

export type JobListItem = {
  id: string;
  title: string;
  company_name: string;
  company_id: string | null;
  location: string | null;
  posted_at: string | null;
  first_seen_at: string;
  last_seen_at: string;
  is_open: boolean;
  sources: JobSourceRef[];
  pref: PrefSummary | null; // null = not checked yet
  role_category: RoleCategory | null;
  seniority: Seniority | null;
  location_kind: LocationKind | null;
  match: MatchSummary | null;
  label: Label | null; // your own verdict, for the agreement check
  status: string | null;
};

export type JobDetail = JobListItem & {
  description: string | null; // PLAIN TEXT. Never render as HTML.
  job_facts: JobFacts | null; // what Claude read from the job text
};

export type Company = {
  id: string;
  name: string;
  ats: string;
  ats_slug: string | null;
  careers_url: string | null;
  website: string | null; // company home page (YC gives it), used for the email domain
  watch: boolean;
  last_fetched_at: string | null;
  last_error: string | null;
  open_jobs: number;
};

export type Stats = {
  resume_versions: number;
  active_resume_facts: number;
  answers: number;
  companies: number;
  watched_companies: number;
  jobs: number;
  open_jobs: number;
  open_jobs_pref_pass: number;
  jobs_last_24h: number;
  jobs_by_source: Record<string, number>;
  applications: number;
  last_fetch_at: string | null;
};

export type Health = {
  db: "ok" | "down";
  redis: "ok" | "down";
  ok: boolean;
};

export type JobList = { items: JobListItem[]; total: number };

export type FetchQueued = { queued: true; task_id: string };

export type EvalRow = {
  job_id: string;
  title: string;
  company_name: string;
  label: Label;
  score: number | null;
  verdict: Verdict | null;
  agree: boolean | null; // null = not scored yet
};

export type Agreement = {
  labeled: number;
  scored: number;
  agreed: number;
  rate: number | null;
  target: number; // 0.8
  min_labels: number; // 20
  ready: boolean;
  rows: EvalRow[];
};

export type ScoringStatus = {
  configured: boolean; // ANTHROPIC_API_KEY present
  model: string;
  effort: string;
  prompt_version: string;
  auto: boolean;
  daily_limit: number;
  scored_24h: number;
  cost_24h_usd: number;
  waiting: number; // open fitting jobs without a current score
  agreement: Agreement;
};

export type PrefFilter = "pass" | "fail" | "all";

export type JobSort = "first_seen_desc" | "posted_desc" | "title_asc" | "score_desc";

export type JobQuery = {
  q?: string;
  company_id?: string;
  source?: string; // comma list of sources
  open?: boolean;
  since_hours?: number;
  pref?: PrefFilter;
  role?: string; // comma list of RoleCategory
  level?: string; // comma list of Seniority
  loc?: string; // comma list of LocationKind
  min_score?: number;
  sort?: JobSort;
  limit?: number;
  offset?: number;
};

// ---------------------------------------------------------------- contacts

export const RELATION_LABELS = {
  recruiter: "Recruiter",
  hr: "HR",
  hiring_manager: "Hiring manager",
  founder: "Founder",
  employee: "Employee",
  other: "Other",
} as const;
export const CONTACT_STATUS_LABELS = {
  new: "New",
  to_contact: "To contact",
  messaged: "Messaged",
  replied: "Replied",
  referred: "Referred",
  closed: "Closed",
} as const;
export const CONTACT_SOURCE_LABELS = {
  linkedin_csv: "LinkedIn export",
  extension: "Extension",
  yc: "YC page",
  jd_text: "Job post",
  website: "Company site",
  manual: "Added by you",
} as const;
export type ContactRelation = keyof typeof RELATION_LABELS;
export type ContactStatus = keyof typeof CONTACT_STATUS_LABELS;
export type ContactSource = keyof typeof CONTACT_SOURCE_LABELS;
/** known = real address; pattern = guess from a known email's pattern; guess = common pattern; no_mx = domain takes no mail. */
export type EmailStatus = "known" | "pattern" | "guess" | "no_mx";

export type Contact = {
  id: string;
  name: string;
  title: string | null;
  company_name: string | null;
  company_id: string | null;
  profile_url: string | null;
  email: string | null;
  email_status: EmailStatus | null;
  email_domain: string | null;
  email_candidates: string[];
  phone: string | null;
  relation: ContactRelation;
  source: ContactSource;
  is_connection: boolean;
  connected_on: string | null; // YYYY-MM-DD
  status: ContactStatus;
  notes: string | null;
  last_contacted_at: string | null;
  created_at: string;
  updated_at: string;
};

export type JobContact = Contact & { link: "hiring_team" | "same_company" };

export type ContactList = {
  items: Contact[];
  total: number;
  counts: { status: Record<ContactStatus, number>; relation: Record<ContactRelation, number>; connections: number };
};

export type ContactQuery = {
  q?: string;
  status?: string; // comma list
  relation?: string; // comma list
  source?: string; // comma list
  connection?: boolean;
  company_id?: string;
  limit?: number;
  offset?: number;
};

export type ContactIn = {
  name: string;
  title?: string | null;
  company?: string | null;
  profile_url?: string | null;
  email?: string | null;
  phone?: string | null;
  relation?: ContactRelation | null;
  notes?: string | null;
  source?: "extension" | "manual";
  job_id?: string | null;
};

export type ContactPatch = Partial<{
  status: ContactStatus;
  notes: string | null;
  email: string | null;
  email_domain: string | null;
  relation: ContactRelation;
  title: string | null;
  company: string | null;
  phone: string | null;
}>;

export type ImportOut = { rows: number; new: number; updated: number; skipped: number; emails: number };
export type FindEmailsOut = { checked: number; found: number; no_domain: number; no_mx: number };
export type FindEmailOut = { contact: Contact; domain: string | null; mx: boolean | null; pattern: string | null; note: string };
export type ScanSiteOut = { pages: string[]; found: string[]; saved: number; note: string | null };

// ---------------------------------------------------------------- errors

export class ApiError extends Error {
  /** HTTP status, or 0 when the API could not be reached at all. */
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }

  get unreachable() {
    return this.status === 0;
  }
}

// ---------------------------------------------------------------- core

const TIMEOUT_MS = 15_000;

async function request<T>(
  path: string,
  { timeoutMs, ...init }: RequestInit & { signal?: AbortSignal; timeoutMs?: number } = {}
): Promise<T> {
  const timeout = AbortSignal.timeout(timeoutMs ?? TIMEOUT_MS);
  const signal = init.signal ? AbortSignal.any([init.signal, timeout]) : timeout;

  let res: Response;
  try {
    res = await fetch(`${baseUrl()}${path}`, {
      ...init,
      signal,
      cache: "no-store",
      headers: { Accept: "application/json", ...init.headers },
    });
  } catch (err) {
    // Let callers ignore their own aborts (unmount, superseded request).
    if (init.signal?.aborted) throw err;
    throw new ApiError(0, `Can't reach the API at ${baseUrl()}. Is the backend running?`);
  }

  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`.trim();
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body?.detail === "string") message = body.detail;
    } catch {
      // Non-JSON error body; keep the status text.
    }
    throw new ApiError(res.status, message);
  }

  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

function jsonBody(method: string, body: unknown): { method: string; body: string; headers: Record<string, string> } {
  return { method, body: JSON.stringify(body), headers: { "Content-Type": "application/json" } };
}

function toQuery(params: Record<string, string | number | boolean | undefined | null>): string {
  const qs = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    qs.set(key, String(value));
  }
  const s = qs.toString();
  return s ? `?${s}` : "";
}

// ---------------------------------------------------------------- endpoints

export const api = {
  health: (signal?: AbortSignal) => request<Health>("/health", { signal }),

  stats: (signal?: AbortSignal) => request<Stats>("/stats", { signal }),

  jobs: (query: JobQuery = {}, signal?: AbortSignal) => request<JobList>(`/jobs${toQuery(query)}`, { signal }),

  /** Counts per filter value for the same filters (sort / limit / offset are ignored). */
  facets: (query: JobQuery = {}, signal?: AbortSignal) =>
    request<Facets>(`/jobs/facets${toQuery({ ...query, sort: undefined, limit: undefined, offset: undefined })}`, {
      signal,
    }),

  job: (id: string, signal?: AbortSignal) => request<JobDetail>(`/jobs/${encodeURIComponent(id)}`, { signal }),

  companies: (signal?: AbortSignal) => request<Company[]>("/companies", { signal }),

  boards: (signal?: AbortSignal) => request<Board[]>("/boards", { signal }),

  contacts: (query: ContactQuery = {}, signal?: AbortSignal) =>
    request<ContactList>(`/contacts${toQuery(query)}`, { signal }),

  /** People saved with this job (hiring team), then people at the same company. */
  jobContacts: (jobId: string, signal?: AbortSignal) =>
    request<JobContact[]>(`/jobs/${encodeURIComponent(jobId)}/contacts`, { signal }),

  createContact: (body: ContactIn) => request<Contact>("/contacts", jsonBody("POST", body)),

  updateContact: (id: string, patch: ContactPatch) =>
    request<Contact>(`/contacts/${encodeURIComponent(id)}`, jsonBody("PATCH", patch)),

  deleteContact: (id: string) => request<void>(`/contacts/${encodeURIComponent(id)}`, { method: "DELETE" }),

  /** LinkedIn Connections.csv text (from "Get a copy of your data"). */
  importLinkedin: (csv: string) =>
    request<ImportOut>("/contacts/import/linkedin", { ...jsonBody("POST", { csv }), timeoutMs: 60_000 }),

  findEmails: (ids: string[]) =>
    request<FindEmailsOut>("/contacts/find-emails", { ...jsonBody("POST", { ids }), timeoutMs: 90_000 }),
  findEmail: (id: string) =>
    request<FindEmailOut>(`/contacts/${encodeURIComponent(id)}/find-email`, { method: "POST", timeoutMs: 20_000 }),

  scanSite: (url: string, company: string) =>
    request<ScanSiteOut>("/contacts/scan-site", { ...jsonBody("POST", { url, company }), timeoutMs: 90_000 }),

  /** Queue a fetch of all watched companies, or one company when `companyId` is given. */
  scoreJob: (id: string) =>
    request<JobDetail>(`/jobs/${encodeURIComponent(id)}/score`, { method: "POST", timeoutMs: 120_000 }),

  labelJob: (id: string, label: Label) =>
    request<JobDetail>(`/jobs/${encodeURIComponent(id)}/label`, jsonBody("POST", { label })),

  unlabelJob: (id: string) => request<void>(`/jobs/${encodeURIComponent(id)}/label`, { method: "DELETE" }),

  scoring: (signal?: AbortSignal) => request<ScoringStatus>("/scoring", { signal }),

  runScoring: (limit: number) => request<FetchQueued>("/scoring/run", jsonBody("POST", { limit })),

  fetchNow: (companyId?: string) =>
    request<FetchQueued>(`/fetch${toQuery({ company_id: companyId })}`, { method: "POST" }),
};
