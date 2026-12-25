"use client";

import type { ReactNode } from "react";
import { ArrowClockwise, PlugsConnected, WarningCircle } from "@phosphor-icons/react";
import { ApiError } from "@/lib/api";
import { cn } from "@/lib/cn";

function describe(error: Error): { title: string; body: string } {
  if (error instanceof ApiError && error.unreachable) {
    return { title: "API is not reachable", body: error.message };
  }
  if (error instanceof ApiError && error.status === 404) {
    return { title: "Not available yet", body: `The API answered 404 (${error.message}). This endpoint may still be in progress.` };
  }
  return { title: "Something went wrong", body: error.message };
}

/** Full-width error with a retry button. Used when a page has nothing to show. */
export function ErrorState({ error, onRetry, className }: { error: Error; onRetry?: () => void; className?: string }) {
  const { title, body } = describe(error);
  const unreachable = error instanceof ApiError && error.unreachable;
  const Icon = unreachable ? PlugsConnected : WarningCircle;
  return (
    <div role="alert" className={cn("flex flex-col items-center px-6 py-12 text-center", className)}>
      <Icon size={28} className="text-muted-foreground" />
      <p className="mt-3 text-[15px] font-medium">{title}</p>
      <p className="mt-1 max-w-md text-[13.5px] text-muted-foreground">{body}</p>
      {onRetry && (
        <button type="button" onClick={onRetry} className="btn btn-outline btn-sm mt-4">
          <ArrowClockwise size={14} />
          Try again
        </button>
      )}
    </div>
  );
}

/** Slim error line shown above data that is still on screen from a previous load. */
export function InlineError({ error, onRetry }: { error: Error; onRetry?: () => void }) {
  const { title, body } = describe(error);
  return (
    <div role="alert" className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl bg-loss-soft px-4 py-2.5 text-[13.5px] text-loss-ink">
      <WarningCircle size={16} className="shrink-0" />
      <span className="font-medium">{title}.</span>
      <span className="min-w-0 flex-1">{body}</span>
      {onRetry && (
        <button type="button" onClick={onRetry} className="bg-transparent font-medium underline-offset-4 hover:underline">
          Try again
        </button>
      )}
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  children,
  className,
}: {
  icon?: ReactNode;
  title: string;
  children?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center px-6 py-12 text-center", className)}>
      {icon && <div className="text-muted-foreground">{icon}</div>}
      <p className="mt-3 text-[15px] font-medium">{title}</p>
      {children && <div className="mt-1 max-w-md text-[13.5px] text-muted-foreground">{children}</div>}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <span aria-hidden className={cn("block animate-pulse rounded-md bg-muted", className)} />;
}

/** A stack of placeholder rows for lists and tables. */
export function RowsSkeleton({ rows = 6 }: { rows?: number }) {
  return (
    <div className="divide-y divide-border" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex items-center gap-4 px-5 py-4">
          <div className="flex-1 space-y-2">
            <Skeleton className="h-4 w-1/2" />
            <Skeleton className="h-3 w-1/3" />
          </div>
          <Skeleton className="h-5 w-20 rounded-full" />
        </div>
      ))}
    </div>
  );
}
