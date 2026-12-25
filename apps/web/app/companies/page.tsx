import type { Metadata } from "next";
import { CompaniesTable } from "@/components/pages/companies-table";

export const metadata: Metadata = { title: "Companies" };

export default function CompaniesPage() {
  return <CompaniesTable />;
}
