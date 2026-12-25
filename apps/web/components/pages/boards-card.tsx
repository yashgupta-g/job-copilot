"use client";

import Link from "next/link";
import { Globe, WarningCircle } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { formatCount, formatDateTime, relativeTime } from "@/lib/format";
import { cn } from "@/lib/cn";
import { Card } from "@/components/ui/card";
import { ExternalIconLink } from "@/components/ui/external-link";
import { InlineError, RowsSkeleton } from "@/components/ui/states";

const GRID = "md:grid md:grid-cols-[minmax(0,2fr)_7rem_7rem_8rem] md:items-center md:gap-4";

/** Remote job boards (Himalayas, Jobicy, Remote OK, Remotive, We Work Remotely, Working Nomads,
 *  HN Who is hiring). Fetched every 6 hours. */
export function BoardsCard({ now }: { now: number }) {
  const boards = useApi("boards", api.boards);

  return (
    <section className="mb-6">
      <div className="mb-2 flex items-baseline gap-2">
        <Globe size={16} className="self-center text-muted-foreground" />
        <h2 className="text-[15px] font-medium">Remote job boards</h2>
        <span className="text-[12.5px] text-muted-foreground">
          Free public feeds and APIs, fetched every 6 hours. Run <span className="font-mono">python -m app.cli boards</span> to fetch now.
        </span>
      </div>
      <Card className="overflow-hidden">
        <div className={cn("hidden border-b border-border px-5 py-2.5 text-[13px] font-medium text-muted-foreground md:grid", GRID)}>
          <span>Board</span>
          <span>Open jobs</span>
          <span>Last run</span>
          <span>Last fetched</span>
        </div>
        {boards.data ? (
          <ul className="divide-y divide-border">
            {boards.data.map((b) => (
              <li key={b.key} className={cn("px-5 py-3.5", GRID)}>
                <div className="min-w-0">
                  <div className="flex items-center gap-1">
                    <Link
                      href={`/jobs?source=${encodeURIComponent(b.key)}`}
                      className="truncate text-[15px] font-medium tracking-[-0.01em] hover:underline underline-offset-4"
                    >
                      {b.name}
                    </Link>
                    <ExternalIconLink href={b.site} label={`${b.name} website`} className="size-7" />
                    {!b.enabled && <span className="chip bg-muted text-muted-foreground">Off</span>}
                  </div>
                  {b.last_error && (
                    <p className="mt-1 flex items-start gap-1.5 text-[12.5px] text-loss-ink/85" title={b.last_error}>
                      <WarningCircle size={14} className="mt-px shrink-0" />
                      <span className="line-clamp-2 break-words">{b.last_error}</span>
                    </p>
                  )}
                  <p className="mt-1 text-[13px] text-muted-foreground md:hidden">
                    {formatCount(b.open_jobs)} open · fetched {b.last_fetched_at ? relativeTime(b.last_fetched_at, now) : "never"}
                  </p>
                </div>
                <Link
                  href={`/jobs?source=${encodeURIComponent(b.key)}`}
                  className="hidden text-[14px] font-medium hover:underline underline-offset-4 md:block"
                >
                  {formatCount(b.open_jobs)}
                </Link>
                <span className="hidden text-[13.5px] text-muted-foreground md:block">
                  {b.last_count === null ? "—" : `${formatCount(b.last_count)} postings`}
                </span>
                <span
                  className="hidden text-[13.5px] text-muted-foreground md:block"
                  title={b.last_fetched_at ? formatDateTime(b.last_fetched_at) : undefined}
                >
                  {b.last_fetched_at ? relativeTime(b.last_fetched_at, now) : "Never"}
                </span>
              </li>
            ))}
          </ul>
        ) : boards.error ? (
          <div className="px-5 py-3">
            <InlineError error={boards.error} onRetry={boards.reload} />
          </div>
        ) : (
          <RowsSkeleton rows={4} />
        )}
      </Card>
    </section>
  );
}
