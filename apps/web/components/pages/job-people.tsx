"use client";

import { useState } from "react";
import Link from "next/link";
import { Globe, UsersThree } from "@phosphor-icons/react";
import { api, type Contact, type JobContact, type JobDetail, type ScanSiteOut } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { Card, CardHeader } from "@/components/ui/card";
import { InlineError, RowsSkeleton } from "@/components/ui/states";
import { ConnectionBadge, ContactName, EmailCell, RelationBadge, StatusSelect } from "@/components/contacts/contact-bits";

const SHOW = 6;

/** Reads up to 3 pages of the company website for HR emails (careers@, hr@ ...). */
function ScanSite({ company, guess, onDone }: { company: string; guess: string; onDone: () => void }) {
  const [url, setUrl] = useState(guess);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ScanSiteOut | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function scan(e: React.FormEvent) {
    e.preventDefault();
    const target = /^https?:\/\//i.test(url.trim()) ? url.trim() : `https://${url.trim()}`;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const r = await api.scanSite(target, company);
      setResult(r);
      if (r.saved) onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={scan} className="border-t border-border px-5 py-4">
      <label className="flex items-center gap-1.5 text-[13px] font-medium" htmlFor="scan-url">
        <Globe size={14} className="text-muted-foreground" />
        Find HR emails on the company website
      </label>
      <div className="mt-2 flex gap-2">
        <input
          id="scan-url"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="company.com"
          required
          maxLength={2000}
          className="field h-8 min-w-0 flex-1 rounded-full px-3 text-[13px]"
        />
        <button type="submit" className="btn btn-outline btn-sm" disabled={busy || !url.trim()}>
          {busy ? "Reading…" : "Scan"}
        </button>
      </div>
      <p className="mt-1 text-[12px] text-muted-foreground">Reads the home, /careers and /contact pages if robots.txt allows.</p>
      {result && (
        <p className="mt-1.5 text-[12.5px] text-body">
          {result.found.length
            ? `Found ${result.found.join(", ")}. ${result.saved} new HR contact${result.saved === 1 ? "" : "s"} saved.`
            : result.note}
        </p>
      )}
      {error && <p className="mt-1.5 text-[12.5px] text-loss-ink">{error}</p>}
    </form>
  );
}

function PersonRow({ c, onChange }: { c: JobContact; onChange: (next: Contact) => void }) {
  return (
    <li className="px-5 py-3.5">
      <div className="flex flex-wrap items-center gap-1.5">
        <ContactName contact={c} className="text-[14.5px]" />
        {c.link === "hiring_team" && (
          <span className="chip h-5 bg-muted px-2 text-[11.5px] text-body" title="Shown on this job's page">
            Hiring team
          </span>
        )}
        {c.is_connection && <ConnectionBadge />}
        <RelationBadge contact={c} />
      </div>
      {c.title && <p className="mt-0.5 line-clamp-2 text-[12.5px] text-muted-foreground">{c.title}</p>}
      <div className="mt-2 flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <EmailCell contact={c} onChange={onChange} />
        </div>
        <StatusSelect contact={c} onChange={onChange} className="w-32" />
      </div>
    </li>
  );
}

/** Who to ask at this company: hiring team first, then your connections, recruiters, founders. */
export function PeopleCard({ job }: { job: JobDetail }) {
  const people = useApi(`job-contacts:${job.id}`, (signal) => api.jobContacts(job.id, signal));
  const [edits, setEdits] = useState<Record<string, Contact>>({});
  const [all, setAll] = useState(false);

  const list = (people.data ?? []).map((c) => (edits[c.id] ? { ...edits[c.id], link: c.link } : c));
  const known = list.filter((c) => c.is_connection).length;
  const shown = all ? list : list.slice(0, SHOW);
  const domain = list.find((c) => c.email_domain)?.email_domain ?? "";

  return (
    <Card className="overflow-hidden">
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            <UsersThree size={18} className="text-muted-foreground" />
            People at {job.company_name}
          </span>
        }
        description={
          known
            ? `You know ${known} ${known === 1 ? "person" : "people"} here. A referral beats a cold application.`
            : "Hiring team, recruiters, founders and HR saved for this company."
        }
      />
      <div className="mt-3 border-t border-border">
        {!people.data ? (
          people.error ? (
            <div className="px-5 py-3">
              <InlineError error={people.error} onRetry={people.reload} />
            </div>
          ) : (
            <RowsSkeleton rows={2} />
          )
        ) : list.length === 0 ? (
          <p className="px-5 py-4 text-[13.5px] text-muted-foreground">
            Nobody saved yet. On the LinkedIn job page, open the extension to save the hiring team, or{" "}
            <Link href="/contacts" className="font-medium text-body underline-offset-4 hover:underline">
              import your connections
            </Link>
            .
          </p>
        ) : (
          <>
            <ul className="divide-y divide-border">
              {shown.map((c) => (
                <PersonRow key={c.id} c={c} onChange={(next) => setEdits((e) => ({ ...e, [c.id]: next }))} />
              ))}
            </ul>
            {list.length > SHOW && (
              <button
                type="button"
                onClick={() => setAll((v) => !v)}
                className="w-full border-t border-border bg-transparent px-5 py-2.5 text-left text-[13px] font-medium text-muted-foreground hover:text-foreground"
              >
                {all ? "Show fewer" : `Show all ${list.length}`}
              </button>
            )}
          </>
        )}
      </div>
      <ScanSite key={domain} company={job.company_name} guess={domain} onDone={people.reload} />
    </Card>
  );
}
