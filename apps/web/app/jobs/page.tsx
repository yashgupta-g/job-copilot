import { Suspense } from "react";
import type { Metadata } from "next";
import { JobsBrowser } from "@/components/pages/jobs-browser";
import { Card } from "@/components/ui/card";
import { RowsSkeleton } from "@/components/ui/states";

export const metadata: Metadata = { title: "Jobs" };

function JobsFallback() {
  return (
    <>
      <div className="mb-8">
        <h1 className="page-title">Jobs</h1>
        <p className="mt-1.5 text-[15px] text-muted-foreground">Open jobs from the companies you watch.</p>
      </div>
      <Card>
        <RowsSkeleton rows={8} />
      </Card>
    </>
  );
}

export default function JobsPage() {
  // The browser reads filters from the URL (useSearchParams), so it renders on the client.
  return (
    <Suspense fallback={<JobsFallback />}>
      <JobsBrowser />
    </Suspense>
  );
}
