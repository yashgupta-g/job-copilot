"use client";

import { Funnel, Sparkle } from "@phosphor-icons/react";
import { LEVEL_LABELS, LOCATION_LABELS, ROLE_LABELS, type Facets } from "@/lib/api";
import { formatCount, sourceLabel } from "@/lib/format";
import { cn } from "@/lib/cn";
import { Card } from "@/components/ui/card";

export type ChipFilters = { source: string[]; role: string[]; level: string[]; loc: string[]; pref: string };

const NONE: ChipFilters = { source: [], role: [], level: [], loc: [], pref: "" };

/** "My fit" preset: engineering roles you target, early levels, India or remote anywhere. */
export const MY_FIT: ChipFilters = {
  source: [],
  role: ["ai_ml", "fullstack", "frontend", "backend", "software", "fde_solutions"],
  level: ["intern", "entry", "mid"],
  loc: ["india", "remote_india", "remote_global", "remote_abroad", "unknown"],
  pref: "",
};

function Chip({
  active,
  count,
  onClick,
  children,
}: {
  active: boolean;
  count?: number;
  onClick: () => void;
  children: React.ReactNode;
}) {
  const empty = count === 0 && !active;
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        "chip h-7 cursor-pointer gap-1.5 border px-2.5 text-[12.5px] transition-colors duration-150",
        active
          ? "border-ring bg-accent text-accent-foreground"
          : "border-input bg-card text-body hover:border-foreground/30",
        empty && "opacity-50"
      )}
    >
      {children}
      {count !== undefined && (
        <span className={cn("tabular-nums", active ? "text-accent-foreground/80" : "text-muted-foreground")}>
          {formatCount(count)}
        </span>
      )}
    </button>
  );
}

function Group<K extends string>({
  label,
  labels,
  selected,
  counts,
  onToggle,
}: {
  label: string;
  labels: Record<K, string>;
  selected: string[];
  counts?: Record<K, number>;
  onToggle: (key: K) => void;
}) {
  return (
    <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:gap-3">
      <span className="w-20 shrink-0 pt-1 text-[12.5px] font-medium text-muted-foreground">{label}</span>
      <div className="flex flex-wrap gap-1.5">
        {(Object.keys(labels) as K[]).map((key) => (
          <Chip key={key} active={selected.includes(key)} count={counts?.[key]} onClick={() => onToggle(key)}>
            {labels[key]}
          </Chip>
        ))}
      </div>
    </div>
  );
}

const toggle = (list: string[], key: string) => (list.includes(key) ? list.filter((k) => k !== key) : [...list, key]);

/**
 * Role / level / location / preference chips. Several chips in one group = any of them.
 * Counts come from /jobs/facets: what you'd get if you turned that chip on.
 */
export function JobFilters({
  value,
  facets,
  onChange,
}: {
  value: ChipFilters;
  facets?: Facets;
  onChange: (next: Partial<ChipFilters>) => void;
}) {
  const isMyFit =
    value.pref === MY_FIT.pref &&
    (["role", "level", "loc"] as const).every(
      (k) => value[k].length === MY_FIT[k].length && MY_FIT[k].every((x) => value[k].includes(x))
    );
  const active =
    value.source.length + value.role.length + value.level.length + value.loc.length + (value.pref ? 1 : 0);
  // Sources are open-ended: show every source that has jobs, plus any selected one.
  const sourceKeys = Array.from(new Set([...Object.keys(facets?.source ?? {}), ...value.source]));
  const sourceLabels = Object.fromEntries(sourceKeys.map((k) => [k, sourceLabel(k)]));

  return (
    <Card className="mb-4 space-y-3 px-5 py-4">
      <div className="flex flex-wrap items-center gap-2">
        <Funnel size={16} className="text-muted-foreground" />
        <span className="text-[13.5px] font-medium">Filters</span>
        <button
          type="button"
          onClick={() => onChange(isMyFit ? { role: [], level: [], loc: [], pref: "" } : { ...MY_FIT, source: value.source })}
          aria-pressed={isMyFit}
          className={cn(
            "chip ml-2 h-7 cursor-pointer gap-1.5 border px-2.5 text-[12.5px]",
            isMyFit ? "border-ring bg-accent text-accent-foreground" : "border-input bg-card text-body hover:border-foreground/30"
          )}
        >
          <Sparkle size={13} />
          My fit preset
        </button>
        {active > 0 && (
          <button
            type="button"
            onClick={() => onChange(NONE)}
            className="ml-auto bg-transparent text-[12.5px] text-muted-foreground hover:text-foreground"
          >
            Clear {active}
          </button>
        )}
      </div>

      <Group
        label="Source"
        labels={sourceLabels}
        selected={value.source}
        counts={facets?.source}
        onToggle={(k) => onChange({ source: toggle(value.source, k) })}
      />
      <Group label="Role" labels={ROLE_LABELS} selected={value.role} counts={facets?.role} onToggle={(k) => onChange({ role: toggle(value.role, k) })} />
      <Group label="Level" labels={LEVEL_LABELS} selected={value.level} counts={facets?.level} onToggle={(k) => onChange({ level: toggle(value.level, k) })} />
      <Group label="Location" labels={LOCATION_LABELS} selected={value.loc} counts={facets?.loc} onToggle={(k) => onChange({ loc: toggle(value.loc, k) })} />
      <Group
        label="Prefs"
        labels={{ pass: "Fits preferences.yaml", fail: "Filtered out by it" }}
        selected={value.pref ? [value.pref] : []}
        counts={facets?.pref}
        onToggle={(k) => onChange({ pref: value.pref === k ? "" : k })}
      />
    </Card>
  );
}
