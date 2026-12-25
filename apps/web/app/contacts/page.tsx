import { Suspense } from "react";
import type { Metadata } from "next";
import { ContactsBrowser } from "@/components/pages/contacts-browser";
import { Card } from "@/components/ui/card";
import { RowsSkeleton } from "@/components/ui/states";

export const metadata: Metadata = { title: "Contacts" };

function ContactsFallback() {
  return (
    <>
      <div className="mb-8">
        <h1 className="page-title">Contacts</h1>
        <p className="mt-1.5 text-[15px] text-muted-foreground">People who can refer you or read your application.</p>
      </div>
      <Card>
        <RowsSkeleton rows={6} />
      </Card>
    </>
  );
}

export default function ContactsPage() {
  // Reads ?q= (links from the browser extension), so it renders on the client.
  return (
    <Suspense fallback={<ContactsFallback />}>
      <ContactsBrowser />
    </Suspense>
  );
}
