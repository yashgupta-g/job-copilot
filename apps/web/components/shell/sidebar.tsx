"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/cn";
import { API_URL } from "@/lib/api";
import { NAV_ITEMS, SOON_ITEMS, isActive, type NavItem } from "./nav";

function NavRow({ item, active }: { item: NavItem; active: boolean }) {
  const Icon = item.icon;
  return (
    <Link
      href={item.href}
      aria-current={active ? "page" : undefined}
      className={cn(
        "group flex h-10 items-center gap-3 rounded-xl px-3 text-[14.5px] transition-colors duration-200",
        active ? "bg-muted font-medium text-foreground" : "text-body hover:bg-muted/60 hover:text-foreground"
      )}
    >
      <Icon
        size={19}
        weight={active ? "fill" : "regular"}
        className={cn("shrink-0", active ? "text-primary-ink" : "text-muted-foreground group-hover:text-foreground")}
      />
      {item.label}
    </Link>
  );
}

function SoonRow({ item }: { item: NavItem }) {
  const Icon = item.icon;
  return (
    <div
      aria-disabled="true"
      className="flex h-10 cursor-default items-center gap-3 rounded-xl px-3 text-[14.5px] text-placeholder"
    >
      <Icon size={19} className="shrink-0" />
      <span className="flex-1">{item.label}</span>
      <span className="chip h-5 bg-muted px-2 text-[11px] text-muted-foreground">Soon</span>
    </div>
  );
}

export function Sidebar() {
  const pathname = usePathname();
  return (
    <aside className="fixed inset-y-0 left-0 z-40 hidden w-[240px] flex-col border-r border-border bg-card md:flex">
      <div className="flex h-16 items-center px-5">
        <Link href="/" className="flex items-center gap-2 text-[17px] font-medium tracking-[-0.02em] text-foreground">
          <span aria-hidden className="size-2 rounded-full bg-primary-ink" />
          Job Copilot
        </Link>
      </div>

      <nav aria-label="Main" className="flex-1 overflow-y-auto px-3 py-3">
        <p className="mb-1.5 px-3 text-[13px] font-medium text-muted-foreground">Workspace</p>
        <div className="space-y-0.5">
          {NAV_ITEMS.map((item) => (
            <NavRow key={item.href} item={item} active={isActive(pathname, item.href)} />
          ))}
        </div>

        <p className="mt-6 mb-1.5 px-3 text-[13px] font-medium text-muted-foreground">Coming next</p>
        <div className="space-y-0.5">
          {SOON_ITEMS.map((item) => (
            <SoonRow key={item.label} item={item} />
          ))}
        </div>
      </nav>

      <div className="border-t border-border px-5 py-4 text-[12px] leading-relaxed text-muted-foreground">
        <p>You always click Submit.</p>
        <p className="truncate font-mono text-[11px] text-placeholder" title={API_URL}>
          {API_URL}
        </p>
      </div>
    </aside>
  );
}
