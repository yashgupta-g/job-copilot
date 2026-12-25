"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowRight, Sparkle } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { formatCount } from "@/lib/format";
import { Card, CardHeader } from "@/components/ui/card";
import { ErrorState, Skeleton } from "@/components/ui/states";

const RUN_SIZE = 10;

/** Claude scoring status: key, waiting jobs, spend, and how often Claude agrees with your labels. */
export function ScoringCard() {
  const status = useApi("scoring", api.scoring);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const s = status.data;

  async function runNow() {
    setBusy(true);
    setNote(null);
    try {
      await api.runScoring(RUN_SIZE);
      setNote(`Queued up to ${RUN_SIZE} jobs. Scores appear in a minute or two.`);
    } catch (e) {
      setNote(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const a = s?.agreement;
  return (
    <Card>
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            <Sparkle size={17} className={s?.configured ? "text-primary-ink" : "text-muted-foreground"} />
            Claude scoring
          </span>
        }
        description={s ? `${s.model} · effort ${s.effort} · prompt ${s.prompt_version}` : "Fit scores for jobs that pass your filter"}
        action={
          <Link
            href="/jobs?pref=pass&sort=score_desc"
            className="inline-flex items-center gap-1 text-[13.5px] font-medium text-primary-ink hover:underline underline-offset-4"
          >
            Best fits
            <ArrowRight size={14} />
          </Link>
        }
      />
      {!s ? (
        status.error ? (
          <ErrorState error={status.error} onRetry={status.reload} />
        ) : (
          <div className="space-y-3 px-5 py-5">
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-3/5" />
          </div>
        )
      ) : (
        <div className="px-5 pt-3 pb-5 text-[13.5px]">
          {!s.configured && (
            <p className="mb-3 rounded-lg bg-muted px-3 py-2 text-body">
              Off: add <code className="text-[12.5px]">ANTHROPIC_API_KEY</code> to <code className="text-[12.5px]">.env</code>{" "}
              and restart the containers.
            </p>
          )}
          <dl className="divide-y divide-border border-y border-border">
            {(
              [
                ["Waiting to be scored", formatCount(s.waiting)],
                ["Scored in last 24 h", `${formatCount(s.scored_24h)} of ${formatCount(s.daily_limit)} a day`],
                ["Cost in last 24 h", `about $${s.cost_24h_usd.toFixed(2)}`],
                ["Auto scoring", s.auto ? "On, every 2 h" : "Off (SCORE_AUTO)"],
                [
                  "Agrees with your labels",
                  a && a.rate !== null
                    ? `${Math.round(a.rate * 100)}% of ${a.scored} (target ${Math.round(a.target * 100)}%)`
                    : `${a?.labeled ?? 0} labelled, need ${a?.min_labels ?? 20}`,
                ],
              ] as const
            ).map(([k, v]) => (
              <div key={k} className="flex  items-center justify-between gap-4 py-2.5">
                <dt className="text-muted-foreground">{k}</dt>
                <dd className="text-right font-medium">{v}</dd>
              </div>
            ))}
          </dl>
          {a?.ready && <p className="mt-3 text-[12.5px] text-primary-ink">Agreement target met: alerts can use the score.</p>}
          <button
            type="button"
            className="btn btn-outline btn-sm mt-4"
            disabled={busy || !s.configured || s.waiting === 0}
            onClick={runNow}
          >
            {busy ? "Queuing..." : `Score ${Math.min(RUN_SIZE, s.waiting)} waiting jobs`}
          </button>
          {note && <p className="mt-2 text-[12.5px] text-muted-foreground">{note}</p>}
        </div>
      )}
    </Card>
  );
}
