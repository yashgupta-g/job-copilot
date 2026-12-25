"use client";

import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { CaretLeft, CaretRight, CircleNotch, MagnifyingGlass, X, Briefcase } from "@phosphor-icons/react";
import { api, type JobQuery, type JobSort, type PrefFilter } from "@/lib/api";
import { JobFilters, type ChipFilters } from "@/components/job-filters";
import { useApi } from "@/lib/use-api";
import { useNow } from "@/lib/use-now";
import { formatCount } from "@/lib/format";
import { cn } from "@/lib/cn";
import { Card } from "@/components/ui/card";
import { EmptyState, ErrorState, InlineError, RowsSkeleton } from "@/components/ui/states";
import { JobListHeader, JobRow } from "@/components/job-row";
import { PageHeader } from "@/components/page-header";

const PAGE_SIZE = 25;
const SEARCH_DEBOUNCE_MS = 300;

const SORTS: { value: JobSort; label: string }[] = [
  { value: "first_seen_desc", label: "Newest first seen" },
  { value: "posted_desc", label: "Newest posted" },
  { value: "title_asc", label: "Title A to Z" },
  { value: "score_desc", label: "Best fit score" },
];

/** Filter keys kept in the URL. Names match the API's query params. */
type Filters = {
  q: string;
  company_id: string;
  source: string;
  since_hours: string;
  pref: string;
  role: string;
  level: string;
  loc: string;
  min_score: string;
  sort: string;
  offset: string;
};

function readFilters(sp: URLSearchParams): Filters {
  return {
    q: sp.get("q") ?? "",
    company_id: sp.get("company_id") ?? "",
    source: sp.get("source") ?? "",
    since_hours: sp.get("since_hours") ?? "",
    pref: sp.get("pref") ?? "",
    role: sp.get("role") ?? "",
    level: sp.get("level") ?? "",
    loc: sp.get("loc") ?? "",
    min_score: sp.get("min_score") ?? "",
    sort: sp.get("sort") ?? "",
    offset: sp.get("offset") ?? "",
  };
}

function toApiQuery(f: Filters): JobQuery {
  const since = Number.parseInt(f.since_hours, 10);
  const minScore = Number.parseInt(f.min_score, 10);
  const offset = Math.max(0, Number.parseInt(f.offset, 10) || 0);
  const sort = SORTS.some((s) => s.value === f.sort) ? (f.sort as JobSort) : undefined;
  const pref: PrefFilter = f.pref === "pass" || f.pref === "fail" ? f.pref : "all";
  return {
    q: f.q.trim() || undefined,
    company_id: f.company_id || undefined,
    source: f.source || undefined,
    since_hours: Number.isFinite(since) && since > 0 ? since : undefined,
    pref,
    role: f.role || undefined,
    level: f.level || undefined,
    loc: f.loc || undefined,
    min_score: Number.isFinite(minScore) && minScore >= 0 && minScore <= 100 ? minScore : undefined,
    sort,
    limit: PAGE_SIZE,
    offset,
  };
}

/** Write filters to the URL without a server round trip (Next syncs useSearchParams). */
function writeUrl(patch: Partial<Filters>, current: URLSearchParams, mode: "replace" | "push" = "replace") {
  const next = new URLSearchParams(current.toString());
  for (const [k, v] of Object.entries(patch)) {
    if (v) next.set(k, v);
    else next.delete(k);
  }
  // Any filter change goes back to the first page.
  if (!("offset" in patch)) next.delete("offset");
  if (next.get("offset") === "0") next.delete("offset");
  const qs = next.toString();
  const url = qs ? `/jobs?${qs}` : "/jobs";
  if (mode === "push") window.history.pushState(null, "", url);
  else window.history.replaceState(null, "", url);
}

function Select({
  label,
  value,
  onChange,
  children,
  className,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <label className={cn("flex min-w-0 flex-col gap-1", className)}>
      <span className="sr-only">{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)} className="field w-full cursor-pointer pr-8">
        {children}
      </select>
    </label>
  );
}

export function JobsBrowser() {
  const searchParams = useSearchParams();
  const filters = readFilters(searchParams);
  const query = toApiQuery(filters);
  const queryKey = JSON.stringify(query);
  const now = useNow();

  const jobs = useApi(`jobs:${queryKey}`, (signal) => api.jobs(query, signal));
  const facetQuery: JobQuery = { ...query, sort: undefined, limit: undefined, offset: undefined };
  const facets = useApi(`facets:${JSON.stringify(facetQuery)}`, (signal) => api.facets(facetQuery, signal));
  const companies = useApi("companies", api.companies);

  // ---- search box: local text, debounced into the URL
  const [text, setText] = useState(filters.q);
  const [seenUrlQ, setSeenUrlQ] = useState(filters.q);
  const [pushedQ, setPushedQ] = useState(filters.q);
  if (filters.q !== seenUrlQ) {
    // URL changed (back button, clear, link). Adopt it unless we wrote it ourselves.
    setSeenUrlQ(filters.q);
    if (filters.q !== pushedQ) setText(filters.q);
  }

  useEffect(() => {
    const next = text.trim();
    if (next === filters.q) return;
    const id = setTimeout(() => {
      setPushedQ(next);
      writeUrl({ q: next }, new URLSearchParams(window.location.search));
    }, SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(id);
  }, [text, filters.q]);

  const set = (patch: Partial<Filters>) => writeUrl(patch, searchParams);

  const companyList = companies.data ?? [];
  const selectedCompany = companyList.find((c) => c.id === filters.company_id);

  const total = jobs.data?.total ?? 0;
  const offset = query.offset ?? 0;
  const items = jobs.data?.items ?? [];
  const from = total === 0 ? 0 : offset + 1;
  const to = Math.min(offset + items.length, total);
  const hasFilters = Boolean(
    filters.q || filters.company_id || filters.source || filters.since_hours ||
      filters.role || filters.level || filters.loc || query.min_score !== undefined || query.pref !== "all"
  );
  const split = (v: string) => v.split(",").filter(Boolean);
  const chips: ChipFilters = {
    source: split(filters.source),
    role: split(filters.role),
    level: split(filters.level),
    loc: split(filters.loc),
    pref: query.pref === "all" ? "" : (query.pref ?? ""),
  };
  const setChips = (next: Partial<ChipFilters>) =>
    set({
      ...(next.source && { source: next.source.join(",") }),
      ...(next.role && { role: next.role.join(",") }),
      ...(next.level && { level: next.level.join(",") }),
      ...(next.loc && { loc: next.loc.join(",") }),
      ...(next.pref !== undefined && { pref: next.pref }),
    });
  const newOnly = filters.since_hours === "24";
  const summary =
    `${formatCount(total)} ${hasFilters ? "matching" : "open"} job${total === 1 ? "" : "s"}` +
    (query.min_score !== undefined ? ` · fit score ${query.min_score}+` : "");

  const goTo = (nextOffset: number) => {
    writeUrl({ offset: nextOffset > 0 ? String(nextOffset) : "" }, searchParams, "push");
    window.scrollTo({ top: 0 });
  };

  const clearAll = () => {
    setText("");
    setPushedQ("");
    writeUrl({ q: "", company_id: "", source: "", since_hours: "", role: "", level: "", loc: "", pref: "", min_score: "" }, searchParams);
  };

  return (
    <>
      <PageHeader
        title={selectedCompany ? `Jobs at ${selectedCompany.name}` : "Jobs"}
        description={
          jobs.data ? summary : "Open jobs from your companies, remote boards and saved pages."
        }
      />

      {/* Filters */}
      <div className="mb-4 flex flex-col gap-3 lg:flex-row lg:items-center">
        <label className="relative block lg:max-w-sm lg:flex-1">
          <span className="sr-only">Search jobs</span>
          <MagnifyingGlass
            size={16}
            className="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-muted-foreground"
          />
          <input
            type="search"
            inputMode="search"
            autoComplete="off"
            spellCheck={false}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Search title or company"
            className="field w-full rounded-full pr-9 pl-10 [&::-webkit-search-cancel-button]:hidden"
          />
          {text && (
            <button
              type="button"
              onClick={() => setText("")}
              aria-label="Clear search"
              className="absolute top-1/2 right-2 grid size-6 -translate-y-1/2 place-items-center rounded-full bg-transparent text-muted-foreground hover:text-foreground"
            >
              <X size={14} />
            </button>
          )}
        </label>

        <div className="grid grid-cols-2 gap-3 sm:flex sm:flex-wrap sm:items-center">
          <Select
            label="Company"
            value={filters.company_id}
            onChange={(v) => set({ company_id: v })}
            className="sm:w-48"
          >
            <option value="">All companies</option>
            {companyList.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
            {filters.company_id && !selectedCompany && <option value={filters.company_id}>Selected company</option>}
          </Select>

          <Select
            label="Sort"
            value={query.sort ?? "first_seen_desc"}
            onChange={(v) => set({ sort: v === "first_seen_desc" ? "" : v })}
            className="sm:w-48"
          >
            {SORTS.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </Select>

          <button
            type="button"
            role="switch"
            aria-checked={newOnly}
            onClick={() => set({ since_hours: newOnly ? "" : "24" })}
            className={cn(
              "btn h-10 justify-start border px-3.5",
              newOnly ? "border-ring bg-accent text-accent-foreground" : "border-input bg-card text-body shadow-xs hover:border-foreground/30"
            )}
          >
            <span
              aria-hidden
              className={cn(
                "relative h-4 w-7 rounded-full transition-colors duration-200",
                newOnly ? "bg-primary-ink" : "bg-secondary"
              )}
            >
              <span
                className={cn(
                  "absolute top-0.5 left-0.5 size-3 rounded-full bg-card shadow-xs transition-transform duration-200",
                  newOnly && "translate-x-3"
                )}
              />
            </span>
            New in 24h
          </button>

          {hasFilters && (
            <button type="button" onClick={clearAll} className="btn btn-sm bg-transparent text-muted-foreground hover:text-foreground">
              Clear filters
            </button>
          )}
        </div>
      </div>

      <JobFilters value={chips} facets={facets.data} onChange={setChips} />

      {companies.error && !companies.data && (
        <p className="mb-3 text-[12.5px] text-muted-foreground">Company list unavailable: {companies.error.message}</p>
      )}

      <Card className="overflow-hidden">
        <div className="hidden border-b border-border md:block">
          <JobListHeader />
        </div>

        <div className={cn("transition-opacity duration-200", jobs.loading && jobs.data && "opacity-60")}>
          {jobs.data ? (
            <>
              {jobs.error && (
                <div className="px-5 pt-3">
                  <InlineError error={jobs.error} onRetry={jobs.reload} />
                </div>
              )}
              {items.length > 0 ? (
                <ul className="divide-y divide-border">
                  {items.map((job) => (
                    <JobRow key={job.id} job={job} now={now} />
                  ))}
                </ul>
              ) : (
                <EmptyState icon={<Briefcase size={28} />} title={hasFilters ? "No jobs match these filters" : "No jobs yet"}>
                  {hasFilters ? (
                    <button type="button" onClick={clearAll} className="bg-transparent font-medium text-primary-ink hover:underline">
                      Clear filters
                    </button>
                  ) : (
                    "Run a fetch from the overview to pull jobs from your watched companies."
                  )}
                </EmptyState>
              )}
            </>
          ) : jobs.error ? (
            <ErrorState error={jobs.error} onRetry={jobs.reload} />
          ) : (
            <RowsSkeleton rows={8} />
          )}
        </div>

        {/* Pagination */}
        {jobs.data && total > 0 && (
          <div className="flex items-center justify-between gap-3 border-t border-border px-5 py-3 text-[13.5px]">
            <p className="flex items-center gap-2 text-muted-foreground">
              {jobs.loading && <CircleNotch size={14} className="animate-spin" aria-label="Loading" />}
              Showing <span className="font-medium text-foreground">{formatCount(from)}</span>–
              <span className="font-medium text-foreground">{formatCount(to)}</span> of{" "}
              <span className="font-medium text-foreground">{formatCount(total)}</span>
            </p>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => goTo(Math.max(0, offset - PAGE_SIZE))}
                disabled={offset === 0}
                className="btn btn-outline btn-sm"
              >
                <CaretLeft size={14} />
                Previous
              </button>
              <button
                type="button"
                onClick={() => goTo(offset + PAGE_SIZE)}
                disabled={offset + PAGE_SIZE >= total}
                className="btn btn-outline btn-sm"
              >
                Next
                <CaretRight size={14} />
              </button>
            </div>
          </div>
        )}
      </Card>
    </>
  );
}
