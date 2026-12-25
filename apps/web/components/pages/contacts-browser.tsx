"use client";

import { useDeferredValue, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { AddressBook, At, MagnifyingGlass, NotePencil, Plus, Trash, UploadSimple } from "@phosphor-icons/react";
import {
  CONTACT_SOURCE_LABELS,
  CONTACT_STATUS_LABELS,
  RELATION_LABELS,
  api,
  type Contact,
  type ContactRelation,
  type ContactStatus,
  type ImportOut,
} from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { formatCount, formatDate } from "@/lib/format";
import { cn } from "@/lib/cn";
import { PageHeader } from "@/components/page-header";
import { Card } from "@/components/ui/card";
import { EmptyState, ErrorState, InlineError, RowsSkeleton } from "@/components/ui/states";
import { ConnectionBadge, ContactName, EmailCell, RelationBadge, StatusSelect } from "@/components/contacts/contact-bits";

const PAGE = 50;
const GRID = "md:grid md:grid-cols-[minmax(0,1.6fr)_minmax(0,1.3fr)_9.5rem] md:items-start md:gap-5";

function Chip({ active, count, onClick, children }: { active: boolean; count?: number; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        "chip h-7 cursor-pointer gap-1.5 border px-2.5 text-[12.5px] transition-colors duration-150",
        active ? "border-ring bg-accent text-accent-foreground" : "border-input bg-card text-body hover:border-foreground/30",
        count === 0 && !active && "opacity-50"
      )}
    >
      {children}
      {count !== undefined && (
        <span className={cn("tabular-nums", active ? "text-accent-foreground/80" : "text-muted-foreground")}>{formatCount(count)}</span>
      )}
    </button>
  );
}

function toggle<T extends string>(list: T[], key: T): T[] {
  return list.includes(key) ? list.filter((k) => k !== key) : [...list, key];
}

/** Step-by-step import of the user's own LinkedIn connections export. */
function ImportCard({ onDone }: { onDone: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ImportOut | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function onFile(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const text = await file.text();
      setResult(await api.importLinkedin(text));
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }

  return (
    <Card className="mb-6 px-5 py-5">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <h2 className="text-[17px] font-medium tracking-[-0.01em]">Import your LinkedIn connections</h2>
          <p className="mt-0.5 text-[13px] text-muted-foreground">
            Your own data, through LinkedIn&apos;s official export. Then every job shows who you know there.
          </p>
          <ol className="mt-3 list-decimal space-y-1 pl-5 text-[13.5px] text-body">
            <li>LinkedIn: Me → Settings &amp; Privacy → Data privacy → Get a copy of your data.</li>
            <li>Pick only &quot;Connections&quot; and click Request archive. The email comes in about 10 minutes.</li>
            <li>Download, unzip, and choose Connections.csv here. Re-import any time: nothing is duplicated.</li>
          </ol>
          <p className="mt-3 text-[13px] text-muted-foreground">
            No export option? Open your Connections page (or a people search) on LinkedIn, scroll to load people,
            then click the Job Copilot extension: it saves the people already on screen.
          </p>
        </div>
        <div className="flex shrink-0 flex-col items-start gap-2 lg:items-end">
          <input ref={input} type="file" accept=".csv,text/csv" className="hidden" onChange={(e) => onFile(e.target.files?.[0])} />
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => input.current?.click()}>
            <UploadSimple size={15} weight="bold" />
            {busy ? "Importing…" : "Choose Connections.csv"}
          </button>
          {result && (
            <p className="text-[13px] text-body">
              {formatCount(result.rows)} rows: {formatCount(result.new)} new, {formatCount(result.updated)} updated
              {result.skipped ? `, ${formatCount(result.skipped)} skipped (hidden details)` : ""}.
            </p>
          )}
          {error && <p className="max-w-xs text-[13px] text-loss-ink">{error}</p>}
        </div>
      </div>
    </Card>
  );
}

function AddForm({ onSaved }: { onSaved: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    const val = (k: string) => String(f.get(k) ?? "").trim() || null;
    setBusy(true);
    setError(null);
    try {
      await api.createContact({
        name: val("name") ?? "",
        company: val("company"),
        title: val("title"),
        profile_url: val("profile_url"),
        email: val("email"),
        phone: val("phone"),
        relation: (val("relation") as ContactRelation | null) ?? null,
        source: "manual",
      });
      form.reset();
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="mb-6 px-5 py-5">
      <h2 className="text-[17px] font-medium tracking-[-0.01em]">Add a person</h2>
      <form onSubmit={submit} className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <input name="name" required maxLength={200} placeholder="Name" aria-label="Name" className="field" />
        <input name="company" maxLength={200} placeholder="Company" aria-label="Company" className="field" />
        <input name="title" maxLength={300} placeholder="Title" aria-label="Title" className="field" />
        <input name="profile_url" type="url" maxLength={2000} placeholder="https://www.linkedin.com/in/…" aria-label="Profile URL" className="field" />
        <input name="email" type="email" maxLength={320} placeholder="Email (if known)" aria-label="Email" className="field" />
        <input name="phone" type="tel" maxLength={40} placeholder="Phone (if shared)" aria-label="Phone" className="field" />
        <select name="relation" aria-label="Who is this" className="field cursor-pointer" defaultValue="">
          <option value="">Who is this? (guess from title)</option>
          {(Object.keys(RELATION_LABELS) as ContactRelation[]).map((k) => (
            <option key={k} value={k}>
              {RELATION_LABELS[k]}
            </option>
          ))}
        </select>
        <div className="flex items-center gap-3 sm:col-span-2 lg:col-span-3">
          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? "Saving…" : "Save person"}
          </button>
          {error && <p className="text-[13px] text-loss-ink">{error}</p>}
        </div>
      </form>
    </Card>
  );
}

function NotesEditor({ contact, onChange }: { contact: Contact; onChange: (c: Contact) => void }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState(contact.notes ?? "");
  const [busy, setBusy] = useState(false);
  if (!open) {
    return (
      <div className="mt-1.5">
        {contact.notes && <p className="line-clamp-2 text-[12.5px] whitespace-pre-wrap text-body">{contact.notes}</p>}
        <button
          type="button"
          onClick={() => {
            setText(contact.notes ?? "");
            setOpen(true);
          }}
          className="mt-0.5 inline-flex items-center gap-1 bg-transparent text-[12.5px] text-muted-foreground hover:text-foreground"
        >
          <NotePencil size={13} />
          {contact.notes ? "Edit notes" : "Add notes"}
        </button>
      </div>
    );
  }
  return (
    <div className="mt-2 space-y-2">
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={3}
        maxLength={5000}
        aria-label={`Notes for ${contact.name}`}
        className="field h-auto w-full py-2"
      />
      <div className="flex gap-2">
        <button
          type="button"
          className="btn btn-primary btn-sm"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            try {
              onChange(await api.updateContact(contact.id, { notes: text.trim() || null }));
              setOpen(false);
            } finally {
              setBusy(false);
            }
          }}
        >
          Save
        </button>
        <button type="button" className="btn btn-outline btn-sm" onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
    </div>
  );
}

function ContactRow({ contact, onChange, onDelete }: { contact: Contact; onChange: (c: Contact) => void; onDelete: () => void }) {
  const sub = [contact.title, contact.company_name].filter(Boolean).join(" · ");
  return (
    <li className={cn("px-5 py-4", GRID)}>
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-1.5">
          <ContactName contact={contact} className="text-[15px] tracking-[-0.01em]" />
          {contact.is_connection && <ConnectionBadge />}
          <RelationBadge contact={contact} />
        </div>
        {sub && <p className="mt-0.5 truncate text-[13px] text-muted-foreground" title={sub}>{sub}</p>}
        <p className="mt-0.5 text-[12px] text-muted-foreground">
          From {CONTACT_SOURCE_LABELS[contact.source]}
          {contact.connected_on ? ` · connected ${formatDate(contact.connected_on)}` : ""}
          {contact.last_contacted_at ? ` · messaged ${formatDate(contact.last_contacted_at)}` : ""}
        </p>
        <NotesEditor contact={contact} onChange={onChange} />
      </div>
      <div className="mt-3 md:mt-0">
        <EmailCell contact={contact} onChange={onChange} />
      </div>
      <div className="mt-3 flex items-start gap-1 md:mt-0">
        <StatusSelect contact={contact} onChange={onChange} className="flex-1" />
        <button
          type="button"
          className="btn-icon"
          aria-label={`Delete ${contact.name}`}
          title="Delete"
          onClick={async () => {
            if (!window.confirm(`Delete ${contact.name}?`)) return;
            await api.deleteContact(contact.id);
            onDelete();
          }}
        >
          <Trash size={15} />
        </button>
      </div>
    </li>
  );
}

export function ContactsBrowser() {
  const params = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const query = useDeferredValue(q.trim());
  const [status, setStatus] = useState<ContactStatus[]>([]);
  const [relation, setRelation] = useState<ContactRelation[]>([]);
  const [connections, setConnections] = useState(params.get("connection") === "true");
  const [offset, setOffset] = useState(0);
  const [adding, setAdding] = useState(false);
  const [edits, setEdits] = useState<Record<string, Contact | null>>({});

  const filters = { q: query || undefined, status: status.join(","), relation: relation.join(","), connection: connections || undefined };
  const key = JSON.stringify({ ...filters, offset });
  const list = useApi(`contacts:${key}`, (signal) => api.contacts({ ...filters, limit: PAGE, offset }, signal));

  const reset = () => {
    setOffset(0);
    setEdits({});
  };
  const reload = () => {
    setEdits({});
    list.reload();
  };
  const items = (list.data?.items ?? []).map((c) => (c.id in edits ? edits[c.id] : c)).filter((c): c is Contact => c !== null);
  const counts = list.data?.counts;
  const total = list.data?.total ?? 0;
  const noEmail = items.filter((c) => !c.email && c.email_status !== "no_mx");
  const [guessing, setGuessing] = useState(false);
  const [guessNote, setGuessNote] = useState<string | null>(null);

  async function guessEmails() {
    setGuessing(true);
    setGuessNote(null);
    try {
      const r = await api.findEmails(noEmail.map((c) => c.id));
      const parts = [`Guessed ${formatCount(r.found)} of ${formatCount(r.checked)} (not verified)`];
      if (r.no_domain) parts.push(`${formatCount(r.no_domain)} with no company domain: set it on the person`);
      if (r.no_mx) parts.push(`${formatCount(r.no_mx)} where the domain has no mail server`);
      setGuessNote(parts.join(". ") + ".");
      reload();
    } catch (err) {
      setGuessNote(err instanceof Error ? err.message : String(err));
    } finally {
      setGuessing(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Contacts"
        description="People who can refer you or read your application: your connections, hiring teams, founders and HR inboxes. You send every message yourself."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="btn btn-outline"
              disabled={guessing || noEmail.length === 0}
              onClick={guessEmails}
              title="Work-email guess from name pattern + company mail server (DNS only, nothing is sent)"
            >
              <At size={15} weight="bold" />
              {guessing ? "Guessing…" : `Guess emails (${formatCount(noEmail.length)} on this page)`}
            </button>
            <button type="button" className="btn btn-outline" onClick={() => setAdding((v) => !v)}>
              <Plus size={15} weight="bold" />
              Add person
            </button>
          </div>
        }
      />
      {guessNote && <p className="-mt-3 mb-4 text-[13px] text-body">{guessNote}</p>}

      {adding && <AddForm onSaved={reload} />}
      <ImportCard onDone={reload} />

      <div className="mb-4 space-y-3">
        <div className="relative max-w-md">
          <MagnifyingGlass size={16} className="pointer-events-none absolute top-1/2 left-4 -translate-y-1/2 text-muted-foreground" />
          <input
            type="search"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              reset();
            }}
            placeholder="Search name, title, company, email"
            aria-label="Search contacts"
            className="field w-full rounded-full pl-10"
          />
        </div>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:gap-3">
          <span className="w-20 shrink-0 pt-1 text-[12.5px] font-medium text-muted-foreground">Who</span>
          <div className="flex flex-wrap gap-1.5">
            <Chip active={connections} count={counts?.connections} onClick={() => { setConnections((v) => !v); reset(); }}>
              You know them
            </Chip>
            {(Object.keys(RELATION_LABELS) as ContactRelation[]).map((k) => (
              <Chip key={k} active={relation.includes(k)} count={counts?.relation[k]} onClick={() => { setRelation((r) => toggle(r, k)); reset(); }}>
                {RELATION_LABELS[k]}
              </Chip>
            ))}
          </div>
        </div>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:gap-3">
          <span className="w-20 shrink-0 pt-1 text-[12.5px] font-medium text-muted-foreground">Status</span>
          <div className="flex flex-wrap gap-1.5">
            {(Object.keys(CONTACT_STATUS_LABELS) as ContactStatus[]).map((k) => (
              <Chip key={k} active={status.includes(k)} count={counts?.status[k]} onClick={() => { setStatus((s) => toggle(s, k)); reset(); }}>
                {CONTACT_STATUS_LABELS[k]}
              </Chip>
            ))}
          </div>
        </div>
      </div>

      {list.error && list.data && (
        <div className="mb-3">
          <InlineError error={list.error} onRetry={list.reload} />
        </div>
      )}

      <Card className="overflow-hidden">
        <div className={cn("hidden border-b border-border px-5 py-2.5 text-[13px] font-medium text-muted-foreground md:grid", GRID)}>
          <span>{list.data ? `${formatCount(total)} ${total === 1 ? "person" : "people"}` : "People"}</span>
          <span>Email</span>
          <span>Status</span>
        </div>
        {!list.data ? (
          list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : <RowsSkeleton rows={6} />
        ) : items.length === 0 ? (
          <EmptyState icon={<AddressBook size={28} />} title="No contacts here yet">
            Import your LinkedIn connections above, save a hiring team with the browser extension, or add a person.
            Founders of YC companies and HR emails in job posts are added on each fetch.
          </EmptyState>
        ) : (
          <ul className={cn("divide-y divide-border", list.loading && "opacity-60")}>
            {items.map((c) => (
              <ContactRow
                key={c.id}
                contact={c}
                onChange={(next) => setEdits((e) => ({ ...e, [c.id]: next }))}
                onDelete={() => setEdits((e) => ({ ...e, [c.id]: null }))}
              />
            ))}
          </ul>
        )}
      </Card>

      {total > PAGE && (
        <div className="mt-4 flex items-center justify-between text-[13.5px] text-muted-foreground">
          <span>
            {formatCount(offset + 1)} to {formatCount(Math.min(offset + PAGE, total))} of {formatCount(total)}
          </span>
          <div className="flex gap-2">
            <button type="button" className="btn btn-outline btn-sm" disabled={offset === 0} onClick={() => { setOffset((o) => Math.max(0, o - PAGE)); setEdits({}); }}>
              Previous
            </button>
            <button type="button" className="btn btn-outline btn-sm" disabled={offset + PAGE >= total} onClick={() => { setOffset((o) => o + PAGE); setEdits({}); }}>
              Next
            </button>
          </div>
        </div>
      )}
    </>
  );
}
