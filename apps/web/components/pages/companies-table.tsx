"use client";

import Link from "next/link";
import { Buildings, WarningCircle } from "@phosphor-icons/react";
import { api, type Company } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { useNow } from "@/lib/use-now";
import { formatCount, formatDateTime, relativeTime } from "@/lib/format";
import { cn } from "@/lib/cn";
import { Card } from "@/components/ui/card";
import { AtsBadge } from "@/components/ui/badges";
import { ExternalIconLink } from "@/components/ui/external-link";
import { EmptyState, ErrorState, InlineError, RowsSkeleton } from "@/components/ui/states";
import { FetchButton } from "@/components/fetch-button";
import { PageHeader } from "@/components/page-header";
import { BoardsCard } from "@/components/pages/boards-card";

const GRID =
  "md:grid md:grid-cols-[minmax(0,2fr)_7rem_minmax(0,1.2fr)_6.5rem_5.5rem_8rem_7.5rem] md:items-center md:gap-4";

function WatchChip({ watch }: { watch: boolean }) {
  return watch ? (
    <span className="chip bg-accent text-accent-foreground">
      <span aria-hidden className="size-1.5 rounded-full bg-primary-ink" />
      Watching
    </span>
  ) : (
    <span className="chip bg-muted text-muted-foreground">Off</span>
  );
}

function CompanyRow({ company: c, now, onRefresh }: { company: Company; now: number; onRefresh: () => void }) {
  return (
    <li className={cn("px-5 py-4", GRID)}>
      <div className="min-w-0">
        <div className="flex items-center gap-1">
          <Link
            href={`/jobs?company_id=${encodeURIComponent(c.id)}`}
            className="truncate text-[15px] font-medium tracking-[-0.01em] hover:underline underline-offset-4"
          >
            {c.name}
          </Link>
          <ExternalIconLink href={c.careers_url} label={`${c.name} careers page`} className="size-7" />
        </div>
        {c.last_error && (
          <p className="mt-1 flex items-start gap-1.5 text-[12.5px] text-loss-ink/85" title={c.last_error}>
            <WarningCircle size={14} className="mt-px shrink-0" />
            <span className="line-clamp-2 break-words">{c.last_error}</span>
          </p>
        )}
        {/* Small screens: the columns collapse into one meta line. */}
        <p className="mt-1.5 flex flex-wrap items-center gap-2 text-[13px] text-muted-foreground md:hidden">
          <AtsBadge ats={c.ats} />
          <WatchChip watch={c.watch} />
          <span>{formatCount(c.open_jobs)} open</span>
          <span>· fetched {relativeTime(c.last_fetched_at, now)}</span>
        </p>
      </div>
      <div className="hidden md:block">
        <AtsBadge ats={c.ats} />
      </div>
      <span className="hidden truncate font-mono text-[12.5px] text-muted-foreground md:block" title={c.ats_slug ?? undefined}>
        {c.ats_slug ?? "—"}
      </span>
      <div className="hidden md:block">
        <WatchChip watch={c.watch} />
      </div>
      <Link
        href={`/jobs?company_id=${encodeURIComponent(c.id)}`}
        className="hidden text-[14px] font-medium hover:underline underline-offset-4 md:block"
      >
        {formatCount(c.open_jobs)}
      </Link>
      <span
        className="hidden text-[13.5px] text-muted-foreground md:block"
        title={c.last_fetched_at ? formatDateTime(c.last_fetched_at) : undefined}
      >
        {c.last_fetched_at ? relativeTime(c.last_fetched_at, now) : "Never"}
      </span>
      <FetchButton
        companyId={c.id}
        onRefresh={onRefresh}
        label="Fetch"
        size="sm"
        variant="outline"
        className="mt-3 items-start md:mt-0 md:items-end"
      />
    </li>
  );
}

export function CompaniesTable() {
  const now = useNow();
  const companies = useApi("companies", api.companies);
  const list = companies.data ?? [];
  const watched = list.filter((c) => c.watch).length;
  const failing = list.filter((c) => c.last_error).length;

  return (
    <>
      <PageHeader
        title="Companies"
        description={
          companies.data
            ? `${formatCount(list.length)} companies, ${formatCount(watched)} watched${failing ? `, ${failing} with fetch errors` : ""}. Edit data/companies.yaml to change the list.`
            : "The job boards you watch. Edit data/companies.yaml to change the list."
        }
        actions={<FetchButton label="Fetch all" onRefresh={companies.reload} />}
      />

      <BoardsCard now={now} />

      <h2 className="mb-2 text-[15px] font-medium">Company job boards</h2>

      <Card className="overflow-hidden">
        <div className={cn("hidden border-b border-border px-5 py-2.5 text-[13px] font-medium text-muted-foreground md:grid", GRID)}>
          <span>Company</span>
          <span>ATS</span>
          <span>Slug</span>
          <span>Watch</span>
          <span>Open jobs</span>
          <span>Last fetched</span>
          <span className="text-right">Fetch</span>
        </div>

        {companies.data ? (
          <>
            {companies.error && (
              <div className="px-5 pt-3">
                <InlineError error={companies.error} onRetry={companies.reload} />
              </div>
            )}
            {list.length > 0 ? (
              <ul className="divide-y divide-border">
                {list.map((c) => (
                  <CompanyRow key={c.id} company={c} now={now} onRefresh={companies.reload} />
                ))}
              </ul>
            ) : (
              <EmptyState icon={<Buildings size={28} />} title="No companies yet">
                Add companies to <span className="font-mono text-[12.5px]">data/companies.yaml</span>, then run{" "}
                <span className="font-mono text-[12.5px]">load-data</span>.
              </EmptyState>
            )}
          </>
        ) : companies.error ? (
          <ErrorState error={companies.error} onRetry={companies.reload} />
        ) : (
          <RowsSkeleton rows={5} />
        )}
      </Card>
    </>
  );
}
