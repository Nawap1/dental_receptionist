import "./globals.css";
import type { Metadata } from "next";
import { AudioLines } from "lucide-react";
import { Navigation } from "@/components/navigation";
import { PageSkeleton } from "@/components/skeleton";
import { clinic, clinicMode } from "@/lib/clinic";

export const metadata: Metadata = { title: { default: "Today · ClinicLine", template: "%s · ClinicLine" }, description: "The after-hours reception desk for Bright Smile Dental. Local portfolio demonstration.", robots: { index: false, follow: false } };
export const dynamic = "force-dynamic";

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const mode = (await clinicMode())?.mode;
  return <html lang="en"><body>
    <a className="skip-link" href="#main">Skip to content</a>
    <aside className="sidebar">
      <div className="brand"><AudioLines aria-hidden="true" /><span>ClinicLine<span className="brand-caption">After-hours reception</span></span></div>
      <Navigation />
      <div className="sidebar-foot"><span className="status-dot" data-mode={mode || "offline"} />{mode === "demo" ? "Demo mode" : mode === "live" ? "Live providers" : "Clinic offline"}<span>{mode === "demo" ? "Synthetic records on this machine" : mode === "live" ? "Connected to the clinic calendar" : "The clinic API is not responding"}</span></div>
    </aside>
    <div className="workspace">
      <div className="workspace-bar"><span>{clinic.name}</span><span>{clinic.timezone.replaceAll("_", " ")}</span></div>
      {mode === "demo" && <p className="demo-banner" role="note"><strong>Demo mode</strong> Every name, number and appointment is synthetic. Simulated calls use local stand-ins for speech and language. Records reset on restart.</p>}
      <main id="main" tabIndex={-1}><PageSkeleton /><div className="page">{children}</div></main>
      <footer className="workspace-foot">ClinicLine <span>Portfolio project, not a real clinic · Times shown in the clinic’s timezone</span></footer>
    </div>
  </body></html>;
}
