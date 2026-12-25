import type { Metadata, Viewport } from "next";
import { Sidebar } from "@/components/shell/sidebar";
import { Topbar } from "@/components/shell/topbar";
import { HealthProvider } from "@/components/health-pill";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Job Copilot", template: "%s · Job Copilot" },
  description: "Personal job search copilot: fetched jobs from the boards you watch.",
  robots: { index: false, follow: false },
};

export const viewport: Viewport = {
  themeColor: "#f7f7f9",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <HealthProvider>
          <Sidebar />
          <div className="min-h-screen md:pl-[240px]">
            <Topbar />
            <main className="mx-auto w-full max-w-[1440px] px-4 py-8 sm:px-6 lg:px-8">{children}</main>
          </div>
        </HealthProvider>
      </body>
    </html>
  );
}
