import type { ReactNode } from "react";
import { ArrowUpRight } from "@phosphor-icons/react/dist/ssr";
import { safeHref } from "@/lib/format";
import { cn } from "@/lib/cn";

/**
 * Opens a job board link in a new tab. Renders nothing clickable unless the URL
 * is http(s), so a bad value from the API can never become a javascript: link.
 */
export function ExternalLink({
  href,
  children,
  className,
  label,
}: {
  href: string | null | undefined;
  children?: ReactNode;
  className?: string;
  /** Accessible name for icon-only links. */
  label?: string;
}) {
  const url = safeHref(href);
  if (!url) return null;
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={label}
      title={label}
      className={className}
    >
      {children ?? <ArrowUpRight size={16} />}
    </a>
  );
}

export function ExternalIconLink({ href, label, className }: { href: string | null | undefined; label: string; className?: string }) {
  return <ExternalLink href={href} label={label} className={cn("btn-icon", className)} />;
}
