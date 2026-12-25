/** Only http(s) links are rendered as hrefs. Anything else (javascript:, data:, ...) is dropped. */
export function safeHref(url: string | null | undefined): string | undefined {
  if (!url) return undefined;
  const trimmed = url.trim();
  return /^https?:\/\//i.test(trimmed) ? trimmed : undefined;
}

const SOURCE_LABELS: Record<string, string> = {
  greenhouse: "Greenhouse",
  lever: "Lever",
  ashby: "Ashby",
  yc: "YC",
  keka: "Keka",
  workday: "Workday",
  zoho_recruit: "Zoho Recruit",
  freshteam: "Freshteam",
  himalayas: "Himalayas",
  jobicy: "Jobicy",
  remoteok: "Remote OK",
  remotive: "Remotive",
  weworkremotely: "We Work Remotely",
  workingnomads: "Working Nomads",
  hn: "HN Hiring",
  linkedin: "LinkedIn",
  naukri: "Naukri",
  web: "Saved page",
};

export function sourceLabel(source: string): string {
  return (
    SOURCE_LABELS[source] ??
    source
      .split(/[_-]+/)
      .filter(Boolean)
      .map((w, i) => (i === 0 ? w[0]!.toUpperCase() + w.slice(1) : w))
      .join(" ")
  );
}


function parse(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const t = Date.parse(iso);
  return Number.isNaN(t) ? null : t;
}

/** "just now", "12 min ago", "3 h ago", "yesterday", "5 days ago", then a date. */
export function relativeTime(iso: string | null | undefined, now: number): string {
  const t = parse(iso);
  if (t === null) return "—";
  const diff = Math.max(0, now - t);
  const min = Math.floor(diff / 60_000);
  if (min < 1) return "just now";
  if (min < 60) return `${min} min ago`;
  const h = Math.floor(min / 60);
  if (h < 24) return `${h} h ago`;
  const d = Math.floor(h / 24);
  if (d === 1) return "yesterday";
  if (d < 30) return `${d} days ago`;
  return formatDate(iso);
}

export function formatDate(iso: string | null | undefined): string {
  const t = parse(iso);
  if (t === null) return "—";
  return new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" }).format(t);
}

export function formatDateTime(iso: string | null | undefined): string {
  const t = parse(iso);
  if (t === null) return "—";
  return new Intl.DateTimeFormat("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(t);
}

export function isWithinHours(iso: string | null | undefined, hours: number, now: number): boolean {
  const t = parse(iso);
  return t !== null && now - t < hours * 3_600_000;
}

export function formatCount(n: number | null | undefined): string {
  return typeof n === "number" ? new Intl.NumberFormat("en-IN").format(n) : "—";
}

/** Distinct source names, first-seen order. A job merged from two postings on the same
 *  board has two source refs but should show one badge. */
export function uniqueSources(sources: ReadonlyArray<{ source: string }>): string[] {
  return Array.from(new Set(sources.map((s) => s.source)));
}
