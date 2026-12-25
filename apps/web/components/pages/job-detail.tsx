"use client";

import Link from "next/link";
import { ArrowLeft, ArrowUpRight, CheckCircle, MapPin, XCircle } from "@phosphor-icons/react";
import { ApiError, api, type JobDetail } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { useNow } from "@/lib/use-now";
import { formatDate, formatDateTime, isWithinHours, relativeTime, safeHref, sourceLabel, uniqueSources } from "@/lib/format";
import { cn } from "@/lib/cn";
import { Card, CardHeader } from "@/components/ui/card";
import { NewBadge, SourceBadge } from "@/components/ui/badges";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/states";
import { PeopleCard } from "@/components/pages/job-people";
import { JobFactsCard, ScoreCard } from "@/components/pages/job-score";

function BackLink() {
  return (
    <Link
      href="/jobs"
      className="mb-6 inline-flex items-center gap-1.5 text-[13.5px] font-medium text-muted-foreground transition-colors hover:text-foreground"
    >
      <ArrowLeft size={14} />
      All jobs
    </Link>
  );
}

function SourceLinks({ job }: { job: JobDetail }) {
  const links = job.sources
    .map((s) => ({ source: s.source, href: safeHref(s.url) }))
    .filter((s): s is { source: string; href: string } => Boolean(s.href));

  if (links.length === 0) {
    return <p className="text-[13.5px] text-muted-foreground">No public link for this job.</p>;
  }
  return (
    <div className="flex flex-wrap gap-2">
      {links.map((l, i) => (
        <a
          key={`${l.source}-${l.href}`}
          href={l.href}
          target="_blank"
          rel="noopener noreferrer"
          className={cn("btn", i === 0 ? "btn-primary" : "btn-outline")}
        >
          Open on {sourceLabel(l.source)}
          <ArrowUpRight size={15} weight="bold" />
        </a>
      ))}
    </div>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 px-5 py-3">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="text-right font-medium">{children}</dd>
    </div>
  );
}

/** Result of the free preference filter (titles, cities, keywords from preferences.yaml). */
function PrefCard({ job }: { job: JobDetail }) {
  const p = job.pref;
  return (
    <Card>
      <div className="px-5 py-5">
        <div className="flex items-center gap-2">
          {p?.passed ? (
            <CheckCircle size={18} weight="fill" className="text-primary-ink" />
          ) : (
            <XCircle size={18} className="text-muted-foreground" />
          )}
          <h2 className="text-[17px] font-medium tracking-[-0.01em]">Preference check</h2>
        </div>
        {!p ? (
          <p className="mt-2 text-[13.5px] text-muted-foreground">Not checked yet. Run load-data to load your preferences.</p>
        ) : p.passed ? (
          <dl className="mt-3 space-y-1.5 text-[13.5px]">
            <div className="flex justify-between gap-4">
              <dt className="text-muted-foreground">Matches role</dt>
              <dd className="text-right font-medium">{p.matched_title}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-muted-foreground">Location</dt>
              <dd className="text-right font-medium">{p.location_note}</dd>
            </div>
          </dl>
        ) : (
          <ul className="mt-3 space-y-1.5 text-[13.5px] text-body">
            {p.reasons.map((r) => (
              <li key={r} className="flex gap-2">
                <span aria-hidden className="text-muted-foreground">•</span>
                {r}
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  );
}

function DetailSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading job">
      <Skeleton className="h-4 w-32" />
      <Skeleton className="mt-3 h-9 w-2/3" />
      <Skeleton className="mt-3 h-4 w-48" />
      <div className="mt-8 grid gap-6 lg:grid-cols-3">
        <Card className="space-y-3 p-5 lg:col-span-2">
          {Array.from({ length: 8 }, (_, i) => (
            <Skeleton key={i} className={cn("h-3.5", i % 3 === 2 ? "w-2/3" : "w-full")} />
          ))}
        </Card>
        <Card className="h-48" />
      </div>
    </div>
  );
}

export function JobDetailView({ id }: { id: string }) {
  const now = useNow();
  const job = useApi(`job:${id}`, (signal) => api.job(id, signal));

  if (!job.data) {
    return (
      <>
        <BackLink />
        {job.error ? (
          <Card>
            {job.error instanceof ApiError && job.error.status === 404 && job.error.message !== "Not Found" ? (
              <EmptyState title="Job not found">This job may have been removed. {job.error.message}</EmptyState>
            ) : (
              <ErrorState error={job.error} onRetry={job.reload} />
            )}
          </Card>
        ) : (
          <DetailSkeleton />
        )}
      </>
    );
  }

  const j = job.data;
  const isNew = isWithinHours(j.first_seen_at, 24, now);

  return (
    <>
      <title>{`${j.title} at ${j.company_name} · Job Copilot`}</title>
      <BackLink />

      <div className="mb-8 flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
        <div className="min-w-0">
          <div className="mb-3 flex flex-wrap items-center gap-2">
            {j.company_id ? (
              <Link
                href={`/jobs?company_id=${encodeURIComponent(j.company_id)}`}
                className="text-[15px] font-medium text-body hover:text-foreground"
              >
                {j.company_name}
              </Link>
            ) : (
              <span className="text-[15px] font-medium text-body">{j.company_name}</span>
            )}
            {isNew && <NewBadge />}
            <span className={cn("chip h-5 px-2 text-[11.5px]", j.is_open ? "bg-muted text-body" : "bg-muted text-muted-foreground")}>
              {j.is_open ? "Open" : "Closed"}
            </span>
          </div>
          <h1 className="page-title">{j.title}</h1>
          <p className="mt-2 flex items-center gap-1.5 text-[15px] text-muted-foreground">
            <MapPin size={16} className="shrink-0" />
            {j.location || "Location not listed"}
          </p>
        </div>
        <SourceLinks job={j} />
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader title="Description" />
          <div className="px-5 pt-3 pb-6">
            {j.description ? (
              // Plain text from the API. Rendered as text only, never as HTML.
              <p className="text-[15px] leading-relaxed whitespace-pre-wrap text-body">{j.description}</p>
            ) : (
              <p className="text-[14px] text-muted-foreground">No description was captured for this job.</p>
            )}
          </div>
        </Card>

        <div className="space-y-6">
          <ScoreCard job={j} now={now} onChanged={job.reload} />

          <PrefCard job={j} />

          <JobFactsCard job={j} />

          <PeopleCard job={j} />

          <Card>
            <CardHeader title="Details" />
            <dl className="mt-3 divide-y divide-border border-t border-border text-[14px]">
              <Fact label="Posted">{formatDate(j.posted_at)}</Fact>
              <Fact label="First seen">
                <span title={formatDateTime(j.first_seen_at)}>{relativeTime(j.first_seen_at, now)}</span>
              </Fact>
              <Fact label="Last seen">
                <span title={formatDateTime(j.last_seen_at)}>{relativeTime(j.last_seen_at, now)}</span>
              </Fact>
              <Fact label="Application">{j.status ?? "Not started"}</Fact>
              <Fact label="Sources">
                <span className="flex flex-wrap justify-end gap-1.5">
                  {uniqueSources(j.sources).map((source) => (
                    <SourceBadge key={source} source={source} />
                  ))}
                </span>
              </Fact>
            </dl>
          </Card>
        </div>
      </div>
    </>
  );
}
