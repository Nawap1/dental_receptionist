import "./globals.css";
import type { Metadata } from "next";
import { AudioLines } from "lucide-react";
import { Navigation } from "@/components/navigation";
import { clinic } from "@/lib/clinic";

export const metadata: Metadata = { title: { default: "Today · ClinicLine", template: "%s · ClinicLine" }, description: "The after-hours reception desk for Bright Smile Dental. Local portfolio demonstration.", robots: { index: false, follow: false } };
export const dynamic = "force-dynamic";

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body>
    <a className="skip-link" href="#main">Skip to content</a>
    <aside className="sidebar">
      <div className="brand"><AudioLines aria-hidden="true" /><span>ClinicLine<span className="brand-caption">AFTER-HOURS RECEPTION</span></span></div>
      <Navigation />
      <div className="sidebar-foot"><span className="status-dot" />Local demo<span>One clinic. A clear next step.</span></div>
    </aside>
    <div className="workspace">
      <div className="workspace-bar"><span>{clinic.name}</span><span>{clinic.timezone.replaceAll("_", " ")}</span></div>
      <main id="main" tabIndex={-1}>{children}</main>
      <footer className="workspace-foot">ClinicLine <span>Demo records only · Times shown in the clinic’s timezone</span></footer>
    </div>
  </body></html>;
}
