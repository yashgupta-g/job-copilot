"use client";

import Link from "next/link";
import { ArrowRight, Briefcase } from "@phosphor-icons/react";
import { api, type Stats } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { useNow } from "@/lib/use-now";
import { formatCount, formatDateTime, relativeTime, sourceLabel } from "@/lib/format";
import { Card, CardHeader } from "@/components/ui/card";
import { EmptyState, ErrorState, InlineError, RowsSkeleton, Skeleton } from "@/components/ui/states";
import { FetchButton } from "@/components/fetch-button";
import { HealthPill, healthSummary, useHealth } from "@/components/health-pill";
import { JobRow } from "@/components/job-row";
import { PageHeader } from "@/components/page-header";
import { ScoringCard } from "@/components/pages/scoring-card";

const LATEST = { sort: "first_seen_desc", pref: "pass", limit: 8 } as const;

function StatCard({
  label,
  value,
  hint,
  loading,
}: {
  label: string;
  value: string;
  hint?: string;
  loading: boolean;
}) {
  return (
    <Card className="px-5 py-4">
      <p className="text-[13px] font-medium text-muted-foreground">{label}</p>
      {loading ? (
        <Skeleton className="mt-2 h-8 w-16" />
      ) : (
        <p className="mt-1 text-[30px] leading-tight font-medium tracking-[-0.03em]">{value}</p>
      )}
      {hint && <p className="mt-0.5 truncate text-[12.5px] text-muted-foreground">{hint}</p>}
    </Card>
  );
}

function SourceBreakdown({ stats }: { stats: Stats | undefined }) {
  const entries = Object.entries(stats?.jobs_by_source ?? {}).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...entries.map(([, n]) => n));

  if (!stats?.jobs_by_source) {
    return <p className="px-5 pb-5 text-[13.5px] text-muted-foreground">No source breakdown yet.</p>;
  }
  if (entries.length === 0) {
    return <p className="px-5 pb-5 text-[13.5px] text-muted-foreground">No jobs fetched yet.</p>;
  }
  return (
    <ul className="space-y-3.5 px-5 pb-5">
      {entries.map(([source, n]) => (
        <li key={source}>
          <div className="flex items-baseline justify-between text-[14px]">
            <Link href={`/jobs?source=${encodeURIComponent(source)}`} className="text-body hover:text-foreground">
              {sourceLabel(source)}
            </Link>
            <span className="font-medium">{formatCount(n)}</span>
          </div>
          <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-muted">
            <div className="h-full rounded-full bg-primary-ink" style={{ width: `${(n / max) * 100}%` }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

export function Overview() {
  const now = useNow();
  const stats = useApi("stats", api.stats);
  const latest = useApi("latest", (signal) => api.jobs(LATEST, signal));
  const health = useHealth();
  const h = healthSummary(health);

  const refreshAll = () => {
    stats.reload();
    latest.reload();
    health.reload();
  };

  const s = stats.data;
  const statsLoading = stats.loading && !s;

  return (
    <>
      <PageHeader
        eyebrow={<HealthPill health={health} />}
        title="Overview"
        description="What came in from the boards you watch."
        actions={<FetchButton onRefresh={refreshAll} />}
      />

      {stats.error && !s && (
        <Card className="mb-6">
          <ErrorState error={stats.error} onRetry={stats.reload} />
        </Card>
      )}
      {stats.error && s && (
        <div className="mb-6">
          <InlineError error={stats.error} onRetry={stats.reload} />
        </div>
      )}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
        <StatCard
          label="Fit your preferences"
          value={formatCount(s?.open_jobs_pref_pass)}
          hint={s?.open_jobs !== undefined ? `of ${formatCount(s.open_jobs)} open jobs` : undefined}
          loading={statsLoading}
        />
        <StatCard label="New in last 24h" value={formatCount(s?.jobs_last_24h)} hint="By first seen" loading={statsLoading} />
        <StatCard
          label="Watched companies"
          value={formatCount(s?.watched_companies)}
          hint={s?.companies !== undefined ? `of ${formatCount(s.companies)} companies` : undefined}
          loading={statsLoading}
        />
        <StatCard
          label="Resume facts"
          value={formatCount(s?.active_resume_facts)}
          hint={s?.resume_versions !== undefined ? `${formatCount(s.resume_versions)} resume versions` : undefined}
          loading={statsLoading}
        />
        <div className="col-span-2 lg:col-span-1">
          <StatCard
            label="Last fetch"
            value={s?.last_fetch_at ? relativeTime(s.last_fetch_at, now) : s?.last_fetch_at === null ? "Never" : "—"}
            hint={s?.last_fetch_at ? formatDateTime(s.last_fetch_at) : undefined}
            loading={statsLoading}
          />
        </div>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader
            title="Newest jobs"
            description="Most recently first seen, fitting your preferences"
            action={
              <Link
                href="/jobs"
                className="inline-flex items-center gap-1 text-[13.5px] font-medium text-primary-ink hover:underline underline-offset-4"
              >
                All jobs
                <ArrowRight size={14} />
              </Link>
            }
          />
          <div className="mt-3 border-t border-border">
            {latest.data ? (
              latest.data.items.length > 0 ? (
                <>
                  {latest.error && (
                    <div className="px-5 pt-3">
                      <InlineError error={latest.error} onRetry={latest.reload} />
                    </div>
                  )}
                  <ul className="divide-y divide-border">
                    {latest.data.items.map((job) => (
                      <JobRow key={job.id} job={job} now={now} compact />
                    ))}
                  </ul>
                </>
              ) : (
                <EmptyState icon={<Briefcase size={28} />} title="No jobs yet">
                  Press <span className="font-medium text-foreground">Fetch now</span> to pull jobs from your watched
                  companies.
                </EmptyState>
              )
            ) : latest.error ? (
              <ErrorState error={latest.error} onRetry={latest.reload} />
            ) : (
              <RowsSkeleton rows={5} />
            )}
          </div>
        </Card>

        <div className="space-y-6">
          <ScoringCard />

          <Card>
            <CardHeader title="Jobs by source" description="Where open jobs were seen" />
            <div className="mt-4">
              {statsLoading ? (
                <div className="space-y-3 px-5 pb-5">
                  <Skeleton className="h-4 w-full" />
                  <Skeleton className="h-4 w-4/5" />
                  <Skeleton className="h-4 w-3/5" />
                </div>
              ) : (
                <SourceBreakdown stats={s} />
              )}
            </div>
          </Card>

          <Card>
            <CardHeader title="System" description={h.detail} />
            <dl className="mt-4 divide-y divide-border border-t border-border text-[14px]">
              {(
                [
                  ["API", health.error ? "Down" : health.data ? "Up" : "Checking"],
                  ["Database", health.data ? (health.data.db === "ok" ? "Up" : "Down") : "—"],
                  ["Redis", health.data ? (health.data.redis === "ok" ? "Up" : "Down") : "—"],
                ] as const
              ).map(([k, v]) => (
                <div key={k} className="flex items-center justify-between px-5 py-3">
                  <dt className="text-muted-foreground">{k}</dt>
                  <dd className={v === "Down" ? "font-medium text-loss-ink" : "font-medium"}>{v}</dd>
                </div>
              ))}
            </dl>
          </Card>
        </div>
      </div>
    </>
  );
}
