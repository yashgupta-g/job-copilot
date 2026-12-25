"use client";

import { createContext, useContext, useEffect, type ReactNode } from "react";
import { api, type Health } from "@/lib/api";
import { useApi, type ApiResult } from "@/lib/use-api";
import { cn } from "@/lib/cn";

const POLL_MS = 30_000;

const HealthContext = createContext<ApiResult<Health> | null>(null);

/** One shared /health poll (every 30s) for the top bar and the pages. */
export function HealthProvider({ children }: { children: ReactNode }) {
  const result = useApi("health", api.health);
  const { reload } = result;
  useEffect(() => {
    const id = setInterval(reload, POLL_MS);
    return () => clearInterval(id);
  }, [reload]);
  return <HealthContext.Provider value={result}>{children}</HealthContext.Provider>;
}

export function useHealth(): ApiResult<Health> {
  const value = useContext(HealthContext);
  if (!value) throw new Error("useHealth must be used inside <HealthProvider>");
  return value;
}

type Tone = "ok" | "down" | "checking";

export function healthSummary(h: ApiResult<Health>): { tone: Tone; label: string; detail: string } {
  if (h.data === undefined && h.loading) return { tone: "checking", label: "Checking API", detail: "Contacting the API" };
  if (h.error || !h.data) return { tone: "down", label: "API offline", detail: h.error?.message ?? "No response" };
  if (h.data.ok) return { tone: "ok", label: "API online", detail: "Database and Redis are up" };
  const down = [h.data.db !== "ok" && "database", h.data.redis !== "ok" && "Redis"].filter(Boolean).join(" and ");
  return { tone: "down", label: "API degraded", detail: `${down || "A dependency"} is down` };
}

export function HealthPill({ health, className }: { health: ApiResult<Health>; className?: string }) {
  const { tone, label, detail } = healthSummary(health);
  return (
    <span
      role="status"
      title={detail}
      className={cn(
        "chip h-7 border bg-card",
        tone === "down" ? "border-loss/30 text-loss-ink" : "border-border text-muted-foreground",
        className
      )}
    >
      <span
        aria-hidden
        className={cn(
          "size-1.5 rounded-full",
          tone === "ok" && "bg-primary-ink",
          tone === "down" && "bg-loss",
          tone === "checking" && "animate-pulse bg-placeholder"
        )}
      />
      {label}
    </span>
  );
}
