import type { Metadata } from "next";
import { JobDetailView } from "@/components/pages/job-detail";

export const metadata: Metadata = { title: "Job" };

export default async function JobDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <JobDetailView key={id} id={id} />;
}
