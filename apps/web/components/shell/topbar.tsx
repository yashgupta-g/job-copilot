"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/cn";
import { HealthPill, useHealth } from "@/components/health-pill";
import { NAV_ITEMS, isActive } from "./nav";

export function Topbar() {
  const pathname = usePathname();
  const health = useHealth();

  return (
    <header className="sticky top-0 z-30 border-b border-border bg-background/80 backdrop-blur-xl backdrop-saturate-150">
      <div className="flex h-16 items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        <Link href="/" className="flex items-center gap-2 text-[16px] font-medium tracking-[-0.02em] md:hidden">
          <span aria-hidden className="size-2 rounded-full bg-primary-ink" />
          Job Copilot
        </Link>
        <p className="hidden text-[13.5px] text-muted-foreground md:block">
          Jobs from the boards you watch, scored by Claude against your resume.
        </p>
        <HealthPill health={health} />
      </div>

      {/* Small screens: the sidebar is hidden, so the nav sits here as a segmented control. */}
      <nav aria-label="Main" className="px-4 pb-3 md:hidden">
        <div className="flex w-full rounded-full bg-muted p-1">
          {NAV_ITEMS.map((item) => {
            const active = isActive(pathname, item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex h-8 flex-1 items-center justify-center rounded-full text-[13.5px] transition-colors",
                  active ? "bg-card font-medium text-foreground shadow-card" : "text-muted-foreground"
                )}
              >
                {item.label}
              </Link>
            );
          })}
        </div>
      </nav>
    </header>
  );
}
