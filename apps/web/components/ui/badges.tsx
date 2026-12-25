import type { MatchSummary, Verdict } from "@/lib/api";
import { sourceLabel } from "@/lib/format";
import { cn } from "@/lib/cn";

/** Where a job was seen (Greenhouse, Lever, ...). Neutral on purpose. */
export function SourceBadge({ source, className }: { source: string; className?: string }) {
  return <span className={cn("chip bg-muted text-muted-foreground", className)}>{sourceLabel(source)}</span>;
}

/** The ATS a company's board runs on. Outlined so it reads as metadata. */
export function AtsBadge({ ats }: { ats: string }) {
  return <span className="chip border border-border bg-card text-body">{sourceLabel(ats)}</span>;
}

/** First seen in the last 24h. The one accent chip on a row. */
export function NewBadge() {
  return (
    <span className="chip h-5 bg-accent px-2 text-[11.5px] text-accent-foreground">
      <span className="size-1.5 rounded-full bg-primary-ink" aria-hidden />
      New
    </span>
  );
}

export const VERDICT_LABELS: Record<Verdict, string> = {
  strong: "Strong fit",
  good: "Good fit",
  stretch: "Stretch",
  weak: "Weak fit",
};

/** Claude fit score, 0-100. Faded when it was made with an older resume or prompt. */
export function ScoreBadge({ match, className }: { match: MatchSummary; className?: string }) {
  const tone =
    match.verdict === "strong" || match.verdict === "good"
      ? "bg-accent text-accent-foreground"
      : match.verdict === "stretch"
        ? "bg-muted text-warning-ink"
        : "bg-loss-soft text-loss-ink";
  return (
    <span
      className={cn("chip h-5 px-2 text-[11.5px] tabular-nums", tone, !match.current && "opacity-60", className)}
      title={`${VERDICT_LABELS[match.verdict]}: ${Math.round(match.score)}/100${match.current ? "" : " (old: resume or prompt changed)"}`}
    >
      {Math.round(match.score)}
    </span>
  );
}
