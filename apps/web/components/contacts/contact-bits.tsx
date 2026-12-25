"use client";

import { useState } from "react";
import { Check, Copy, EnvelopeSimple, LinkedinLogo, MagnifyingGlass, Phone, UserCircle } from "@phosphor-icons/react";
import {
  CONTACT_STATUS_LABELS,
  RELATION_LABELS,
  api,
  type Contact,
  type ContactStatus,
  type EmailStatus,
} from "@/lib/api";
import { safeHref } from "@/lib/format";
import { cn } from "@/lib/cn";

const EMAIL_RX = /^[^\s@]+@[^\s@]+\.[a-z]{2,}$/i;

const EMAIL_STATUS: Record<EmailStatus, { label: string; hint: string; className: string }> = {
  known: { label: "Known", hint: "Real address (your export, a page, or typed by you).", className: "bg-accent text-accent-foreground" },
  pattern: {
    label: "Likely",
    hint: "Built with the pattern of a known email at this company. Not verified.",
    className: "bg-muted text-body",
  },
  guess: {
    label: "Guess",
    hint: "Most common email pattern. The domain takes mail, the address is not verified.",
    className: "bg-muted text-muted-foreground",
  },
  no_mx: { label: "No mail server", hint: "This domain does not accept email. Fix the domain.", className: "bg-loss-soft text-loss-ink" },
};

export function RelationBadge({ contact }: { contact: Contact }) {
  return (
    <span className="chip h-5 border border-border bg-card px-2 text-[11.5px] text-body">{RELATION_LABELS[contact.relation]}</span>
  );
}

export function ConnectionBadge() {
  return (
    <span className="chip h-5 bg-accent px-2 text-[11.5px] text-accent-foreground" title="In your LinkedIn connections">
      <span className="size-1.5 rounded-full bg-primary-ink" aria-hidden />
      You know them
    </span>
  );
}

/** Name, linked to the profile when we have one. */
export function ContactName({ contact, className }: { contact: Contact; className?: string }) {
  const href = safeHref(contact.profile_url);
  const isLinkedIn = href?.includes("linkedin.com/");
  const Icon = isLinkedIn ? LinkedinLogo : UserCircle;
  if (!href) return <span className={cn("font-medium", className)}>{contact.name}</span>;
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className={cn("inline-flex items-center gap-1 font-medium hover:underline underline-offset-4", className)}
      title={isLinkedIn ? "Open LinkedIn profile" : "Open profile"}
    >
      {contact.name}
      <Icon size={14} className="shrink-0 text-muted-foreground" />
    </a>
  );
}

export function StatusSelect({
  contact,
  onChange,
  className,
}: {
  contact: Contact;
  onChange: (c: Contact) => void;
  className?: string;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <div className={className}>
      <select
        aria-label={`Outreach status for ${contact.name}`}
        value={contact.status}
        disabled={busy}
        onChange={async (e) => {
          setBusy(true);
          setError(null);
          try {
            onChange(await api.updateContact(contact.id, { status: e.target.value as ContactStatus }));
          } catch (err) {
            setError(err instanceof Error ? err.message : String(err));
          } finally {
            setBusy(false);
          }
        }}
        className="field h-8 w-full cursor-pointer rounded-full px-3 text-[13px]"
      >
        {(Object.keys(CONTACT_STATUS_LABELS) as ContactStatus[]).map((k) => (
          <option key={k} value={k}>
            {CONTACT_STATUS_LABELS[k]}
          </option>
        ))}
      </select>
      {error && <p className="mt-1 text-[12px] text-loss-ink">{error}</p>}
    </div>
  );
}

function CopyButton({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      className="btn-icon size-7"
      aria-label={`Copy ${text}`}
      title="Copy"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setDone(true);
          setTimeout(() => setDone(false), 1500);
        } catch {
          // Clipboard blocked (http page or permissions): nothing to do.
        }
      }}
    >
      {done ? <Check size={14} /> : <Copy size={14} />}
    </button>
  );
}

/** Email + how sure we are, copy / mail buttons, and "Find email" when we have no known address. */
export function EmailCell({ contact, onChange }: { contact: Contact; onChange: (c: Contact) => void }) {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [domain, setDomain] = useState("");
  const status = contact.email_status ? EMAIL_STATUS[contact.email_status] : null;
  const email = contact.email && EMAIL_RX.test(contact.email) ? contact.email : null;
  const others = contact.email_candidates.filter((e) => e !== contact.email).slice(0, 4);
  const canFind = !email;
  const needsDomain = contact.email_status === "no_mx" || Boolean(note?.startsWith("No company email domain"));

  async function find() {
    setBusy(true);
    setNote(null);
    try {
      if (domain.trim()) {
        onChange(await api.updateContact(contact.id, { email_domain: domain.trim() }));
      }
      const r = await api.findEmail(contact.id);
      onChange(r.contact);
      setNote(r.note);
    } catch (err) {
      setNote(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-w-0 text-[13px]">
      {email ? (
        <div className="flex min-w-0 items-center gap-1">
          <span className="truncate font-mono text-[12.5px]" title={email}>
            {email}
          </span>
          {status && (
            <span className={cn("chip h-5 px-2 text-[11px]", status.className)} title={status.hint}>
              {status.label}
            </span>
          )}
          <CopyButton text={email} />
          <a href={`mailto:${email}`} className="btn-icon size-7" aria-label={`Write to ${email}`} title="Write email (you send it)">
            <EnvelopeSimple size={14} />
          </a>
        </div>
      ) : contact.email_status === "no_mx" && status ? (
        <span className={cn("chip h-5 px-2 text-[11px]", status.className)} title={status.hint}>
          {status.label}
          {contact.email_domain ? `: ${contact.email_domain}` : ""}
        </span>
      ) : (
        <span className="text-muted-foreground">No email</span>
      )}
      {contact.phone && (
        <div className="mt-0.5 flex min-w-0 items-center gap-1">
          <span className="truncate font-mono text-[12.5px]" title="Shared by them on LinkedIn, or typed by you">
            {contact.phone}
          </span>
          <CopyButton text={contact.phone} />
          <a href={`tel:${contact.phone.replace(/[^\d+]/g, "")}`} className="btn-icon size-7" aria-label={`Call ${contact.phone}`} title="Call">
            <Phone size={14} />
          </a>
        </div>
      )}
      {others.length > 0 && (
        <p className="mt-0.5 truncate text-[12px] text-muted-foreground" title={others.join(", ")}>
          Other guesses: {others.join(", ")}
        </p>
      )}
      {canFind && (
        <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
          {needsDomain && (
            <input
              value={domain}
              onChange={(e) => setDomain(e.target.value)}
              placeholder="company.com"
              aria-label="Company email domain"
              className="field h-8 w-36 rounded-full px-3 text-[13px]"
            />
          )}
          <button type="button" onClick={find} disabled={busy || (needsDomain && !domain.trim())} className="btn btn-outline btn-sm h-7 px-2.5 text-[12.5px]">
            <MagnifyingGlass size={13} />
            {busy ? "Finding…" : "Find email"}
          </button>
        </div>
      )}
      {note && <p className="mt-1 text-[12px] text-muted-foreground">{note}</p>}
    </div>
  );
}
