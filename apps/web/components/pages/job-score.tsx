"use client";

import { useState } from "react";
import { Sparkle, ThumbsDown, ThumbsUp, Warning } from "@phosphor-icons/react";
import { api, type JobDetail, type Label } from "@/lib/api";
import { formatDateTime, relativeTime } from "@/lib/format";
import { cn } from "@/lib/cn";
import { Card, CardHeader } from "@/components/ui/card";
import { ScoreBadge, VERDICT_LABELS } from "@/components/ui/badges";

const PARTS: { key: string; label: string; max: number }[] = [
  { key: "skills", label: "Skills", max: 40 },
  { key: "level", label: "Level", max: 25 },
  { key: "role", label: "Role", max: 15 },
  { key: "place", label: "Work mode / place", max: 10 },
  { key: "terms", label: "Pay / terms", max: 10 },
];

const LABELS: { value: Label; text: string }[] = [
  { value: "good", text: "Good" },
  { value: "maybe", text: "Maybe" },
  { value: "bad", text: "Bad" },
];

function errorText(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

/** Claude fit score + your own label. `onChanged` reloads the job after an action. */
export function ScoreCard({ job, now, onChanged }: { job: JobDetail; now: number; onChanged: () => void }) {
  const [busy, setBusy] = useState<"score" | "label" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const m = job.match;

  async function run(kind: "score" | "label", action: () => Promise<unknown>) {
    setBusy(kind);
    setError(null);
    try {
      await action();
      onChanged();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  }

  const setLabel = (l: Label) =>
    run("label", () => (job.label === l ? api.unlabelJob(job.id) : api.labelJob(job.id, l)));

  return (
    <Card>
      <div className="px-5 py-5">
        <div className="flex items-center gap-2">
          <Sparkle size={18} className={m ? "text-primary-ink" : "text-muted-foreground"} />
          <h2 className="text-[17px] font-medium tracking-[-0.01em]">Fit score</h2>
          {m && (
            <span className="ml-auto flex items-center gap-2">
              <span className="text-[13px] text-muted-foreground">{VERDICT_LABELS[m.verdict]}</span>
              <ScoreBadge match={m} className="h-6 px-2.5 text-[13px]" />
            </span>
          )}
        </div>

        {!m ? (
          <p className="mt-2 text-[13.5px] text-muted-foreground">
            Not scored yet. Claude reads the job and scores it 0-100 against your resume facts: skills, level, role,
            work mode and pay.
          </p>
        ) : (
          <>
            {!m.current && (
              <p className="mt-2 flex items-center gap-1.5 text-[12.5px] text-warning-ink">
                <Warning size={14} />
                Made with an older resume or prompt. Score again for a current one.
              </p>
            )}
            <dl className="mt-4 space-y-2 text-[13px]">
              {PARTS.map((p) => {
                const v = m.parts[p.key] ?? 0;
                return (
                  <div key={p.key} className="grid grid-cols-[7.5rem_1fr_2.5rem] items-center gap-2">
                    <dt className="text-muted-foreground">{p.label}</dt>
                    <dd className="h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden>
                      <div className="h-full rounded-full bg-primary" style={{ width: `${(100 * v) / p.max}%` }} />
                    </dd>
                    <dd className="text-right tabular-nums text-body">
                      {v}/{p.max}
                    </dd>
                  </div>
                );
              })}
            </dl>

            {m.reasons.length > 0 && (
              <ul className="mt-4 space-y-2 text-[13.5px] text-body">
                {m.reasons.map((r) => (
                  <li key={r.text} className="flex gap-2">
                    <span aria-hidden className="text-muted-foreground">•</span>
                    <span>
                      {r.text}
                      {r.fact_keys.length > 0 && (
                        <span className="ml-1.5 inline-flex flex-wrap gap-1 align-middle">
                          {r.fact_keys.map((k) => (
                            <code key={k} className="rounded bg-muted px-1 py-px text-[11px] text-muted-foreground">
                              {k}
                            </code>
                          ))}
                        </span>
                      )}
                    </span>
                  </li>
                ))}
              </ul>
            )}

            {m.missing_skills.length > 0 && (
              <div className="mt-4">
                <p className="text-[12.5px] font-medium text-muted-foreground">Missing skills</p>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {m.missing_skills.map((s) => (
                    <span key={s} className="chip h-5 bg-muted px-2 text-[11.5px] text-body">
                      {s}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {m.red_flags.length > 0 && (
              <ul className="mt-4 space-y-1.5 text-[13px] text-loss-ink">
                {m.red_flags.map((f) => (
                  <li key={f} className="flex gap-1.5">
                    <Warning size={14} className="mt-0.5 shrink-0" />
                    {f}
                  </li>
                ))}
              </ul>
            )}

            <p className="mt-4 text-[12px] text-muted-foreground" title={formatDateTime(m.scored_at)}>
              {m.model} · {relativeTime(m.scored_at, now)}
              {m.cost_usd !== null && ` · about $${m.cost_usd.toFixed(3)}`}
            </p>
          </>
        )}

        <button
          type="button"
          className="btn btn-outline btn-sm mt-4"
          disabled={busy !== null}
          onClick={() => run("score", () => api.scoreJob(job.id))}
        >
          {busy === "score" ? "Scoring (up to 40 s)..." : m ? "Score again" : "Score now"}
        </button>

        <div className="mt-5 border-t border-border pt-4">
          <p className="text-[13px] font-medium">Your verdict</p>
          <p className="mt-0.5 text-[12.5px] text-muted-foreground">
            Label about 20 jobs. Alerts are built only if Claude agrees with you 80% of the time.
          </p>
          <div className="mt-2.5 flex gap-2" role="group" aria-label="Your verdict">
            {LABELS.map((l) => (
              <button
                key={l.value}
                type="button"
                aria-pressed={job.label === l.value}
                disabled={busy !== null}
                onClick={() => setLabel(l.value)}
                className={cn("btn btn-sm", job.label === l.value ? "btn-primary" : "btn-outline")}
              >
                {l.value === "good" && <ThumbsUp size={14} />}
                {l.value === "bad" && <ThumbsDown size={14} />}
                {l.text}
              </button>
            ))}
          </div>
        </div>

        {error && <p className="mt-3 text-[13px] text-loss-ink">{error}</p>}
      </div>
    </Card>
  );
}

/** What Claude read from the job text (shown once the job is scored). */
export function JobFactsCard({ job }: { job: JobDetail }) {
  const f = job.job_facts;
  if (!f) return null;
  const rows: [string, string | null][] = [
    ["Role", f.role_summary],
    ["Work mode", f.work_mode === "unclear" ? "Not clear" : f.work_mode[0]!.toUpperCase() + f.work_mode.slice(1)],
    ["Remote for", f.remote_scope],
    ["Min experience", f.min_years === null ? "Not stated" : `${f.min_years} years`],
    ["Pay", f.salary ?? "Not stated"],
    ["Must have", f.must_have_skills.join(", ") || null],
    ["Nice to have", f.nice_to_have_skills.join(", ") || null],
    ["Limits", f.limits.join("; ") || null],
  ];
  return (
    <Card>
      <CardHeader title="Job at a glance" description="Read from the job text by Claude" />
      <dl className="mt-3 divide-y divide-border border-t border-border text-[13.5px]">
        {rows
          .filter((r): r is [string, string] => Boolean(r[1]))
          .map(([k, v]) => (
            <div key={k} className="flex items-start justify-between gap-4 px-5 py-2.5">
              <dt className="shrink-0 text-muted-foreground">{k}</dt>
              <dd className="text-right font-medium">{v}</dd>
            </div>
          ))}
      </dl>
    </Card>
  );
}
