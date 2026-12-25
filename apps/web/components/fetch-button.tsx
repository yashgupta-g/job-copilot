"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowsClockwise, CheckCircle, CircleNotch } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";

type Phase = "idle" | "sending" | "queued" | "refreshed" | "error";

/** How long to wait after queuing before reloading data. Fetches usually take a few seconds. */
const REFRESH_AFTER_MS = 5_000;

/**
 * POST /fetch (optionally for one company), show "queued", then call
 * `onRefresh` after ~5s so the page picks up new jobs.
 */
export function FetchButton({
  companyId,
  onRefresh,
  label = "Fetch now",
  size = "md",
  variant = "primary",
  className,
}: {
  companyId?: string;
  onRefresh?: () => void;
  label?: string;
  size?: "sm" | "md";
  variant?: "primary" | "outline";
  className?: string;
}) {
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState<string | null>(null);
  const timers = useRef<ReturnType<typeof setTimeout>[]>([]);

  useEffect(() => {
    const pending = timers.current;
    return () => pending.forEach(clearTimeout);
  }, []);

  const later = (fn: () => void, ms: number) => {
    timers.current.push(setTimeout(fn, ms));
  };

  const onClick = async () => {
    setPhase("sending");
    setError(null);
    try {
      await api.fetchNow(companyId);
      setPhase("queued");
      later(() => {
        onRefresh?.();
        setPhase("refreshed");
        later(() => setPhase("idle"), 2_500);
      }, REFRESH_AFTER_MS);
    } catch (err) {
      setPhase("error");
      setError(err instanceof Error ? err.message : "Could not queue the fetch");
    }
  };

  const busy = phase === "sending" || phase === "queued";

  return (
    <div className={cn("flex flex-col items-end gap-1", className)}>
      <button
        type="button"
        onClick={onClick}
        disabled={busy}
        aria-busy={busy}
        className={cn("btn", variant === "primary" ? "btn-primary" : "btn-outline", size === "sm" && "btn-sm")}
      >
        {phase === "sending" ? (
          <CircleNotch size={size === "sm" ? 14 : 16} className="animate-spin" />
        ) : phase === "refreshed" ? (
          <CheckCircle size={size === "sm" ? 14 : 16} />
        ) : (
          <ArrowsClockwise size={size === "sm" ? 14 : 16} className={cn(phase === "queued" && "animate-spin [animation-duration:2s]")} />
        )}
        {phase === "sending" ? "Queuing" : phase === "queued" ? "Queued" : phase === "refreshed" ? "Updated" : label}
      </button>
      <span aria-live="polite" className="max-w-[280px] text-right text-[12.5px]">
        {phase === "queued" && <span className="text-muted-foreground">Fetch queued. Refreshing in a few seconds.</span>}
        {phase === "error" && error && (
          <span role="alert" className="text-loss-ink">
            {error}
          </span>
        )}
      </span>
    </div>
  );
}
