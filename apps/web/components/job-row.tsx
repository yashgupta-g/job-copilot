"use client";

import Link from "next/link";
import { MapPin } from "@phosphor-icons/react";
import { LEVEL_LABELS, LOCATION_LABELS, ROLE_LABELS, type JobListItem } from "@/lib/api";
import { isWithinHours, relativeTime, safeHref, sourceLabel, uniqueSources } from "@/lib/format";
import { NewBadge, ScoreBadge, SourceBadge } from "@/components/ui/badges";
import { ExternalIconLink } from "@/components/ui/external-link";
import { cn } from "@/lib/cn";

/** Column template shared by the header and the rows on wide screens. */
export const JOB_GRID = "md:grid md:grid-cols-[minmax(0,2.4fr)_minmax(0,1.3fr)_minmax(0,1.3fr)_7.5rem_2rem] md:items-center md:gap-4";

export function JobListHeader() {
  return (
    <div className={cn("hidden px-5 py-2.5 text-[13px] font-medium text-muted-foreground", JOB_GRID)}>
      <span>Role</span>
      <span>Location</span>
      <span>Sources</span>
      <span>First seen</span>
      <span className="sr-only">Open job page</span>
    </div>
  );
}

/**
 * One job. The title link is stretched over the whole row (no nested anchors),
 * and the external link sits above it so it stays independently clickable.
 */
export function JobRow({ job, now, compact = false }: { job: JobListItem; now: number; compact?: boolean }) {
  const primary = job.sources.find((s) => safeHref(s.url));
  const isNew = isWithinHours(job.first_seen_at, 24, now);

  return (
    <li className={cn("group relative py-3.5 pr-14 pl-5 transition-colors duration-200 hover:bg-muted/60", !compact && JOB_GRID, !compact && "md:pr-5")}>
      <div className="min-w-0">
        <div className="flex min-w-0 items-center gap-2">
          <Link
            href={`/jobs/${encodeURIComponent(job.id)}`}
            className="truncate text-[15px] font-medium tracking-[-0.01em] text-foreground after:absolute after:inset-0 after:content-[''] focus-visible:outline-none focus-visible:after:rounded-xl focus-visible:after:ring-2 focus-visible:after:ring-ring"
          >
            {job.title}
          </Link>
          {job.match && <ScoreBadge match={job.match} />}
          {isNew && <NewBadge />}
          {!job.is_open && <span className="chip h-5 bg-muted px-2 text-[11.5px] text-muted-foreground">Closed</span>}
        </div>
        <p className="mt-0.5 truncate text-[13.5px] text-muted-foreground">
          {job.company_name}
          {(compact || job.location) && (
            <span className={cn(!compact && "md:hidden")}>
              {job.location ? ` · ${job.location}` : ""}
              {compact ? ` · ${relativeTime(job.first_seen_at, now)}` : ""}
            </span>
          )}
        </p>
        {!compact && (job.role_category || (job.pref && !job.pref.passed)) && (
          <p
            className="mt-1 truncate text-[12.5px] text-muted-foreground"
            title={job.pref && !job.pref.passed ? job.pref.reasons.join("\n") : undefined}
          >
            {[
              job.role_category && ROLE_LABELS[job.role_category],
              job.seniority && LEVEL_LABELS[job.seniority],
              job.location_kind && LOCATION_LABELS[job.location_kind],
            ]
              .filter(Boolean)
              .join(" · ")}
            {job.pref && !job.pref.passed && job.pref.reasons.length > 0 && (
              <span className="text-placeholder"> · Not a pref fit: {job.pref.reasons.join(" · ")}</span>
            )}
          </p>
        )}
      </div>

      {!compact && (
        <>
          <p className="hidden min-w-0 items-center gap-1.5 truncate text-[13.5px] text-body md:flex">
            {job.location ? (
              <>
                <MapPin size={15} className="shrink-0 text-muted-foreground" />
                <span className="truncate">{job.location}</span>
              </>
            ) : (
              <span className="text-placeholder">—</span>
            )}
          </p>
          <div className="mt-2 flex flex-wrap gap-1.5 md:mt-0">
            {uniqueSources(job.sources).map((source) => (
              <SourceBadge key={source} source={source} />
            ))}
            <span className="ml-1 self-center text-[12.5px] text-muted-foreground md:hidden">
              {relativeTime(job.first_seen_at, now)}
            </span>
          </div>
          <span className="hidden text-[13.5px] text-muted-foreground md:block" title={job.first_seen_at}>
            {relativeTime(job.first_seen_at, now)}
          </span>
        </>
      )}

      <div className={cn("absolute top-3 right-3 z-10", !compact && "md:relative md:top-auto md:right-auto md:justify-self-end")}>
        {primary && (
          <ExternalIconLink href={primary.url} label={`Open ${job.title} on ${sourceLabel(primary.source)}`} />
        )}
      </div>
    </li>
  );
}
