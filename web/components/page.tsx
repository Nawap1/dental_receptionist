import { Badge } from "@/components/ui/badge";
import { Empty, EmptyHeader, EmptyTitle, EmptyDescription, EmptyContent } from "@/components/ui/empty";
import { milliseconds } from "@/lib/format";

export function PageHeader({ title, description, children }: { title: string; description: React.ReactNode; children?: React.ReactNode }) {
  return <header className="page-header"><div><h1>{title}</h1><p className="lead">{description}</p></div>{children}</header>;
}

export function EmptyState({ title, children, action }: { title: string; children: React.ReactNode; action?: React.ReactNode }) {
  return <Empty className="py-12"><EmptyHeader><EmptyTitle>{title}</EmptyTitle><EmptyDescription>{children}</EmptyDescription></EmptyHeader>{action && <EmptyContent>{action}</EmptyContent>}</Empty>;
}

const outcomes: Record<string, string> = { "faq-only": "FAQ answered", booked: "Booked", callback: "Callback requested", transferred: "Transferred", rescheduled: "Rescheduled", cancelled: "Cancelled", failed: "Failed", abandoned: "Ended early" };
export function outcomeLabel(value: string | null) { return value ? outcomes[value] || value : "In progress"; }
export function Outcome({ value }: { value: string | null }) {
  return <Badge variant={value === "failed" ? "destructive" : value ? "secondary" : "outline"}>{outcomeLabel(value)}</Badge>;
}

const sources = { sip: "Phone", browser: "Browser" };
/** Where a call came from. Sample and simulated calls are never shown as plain calls. */
export function callSource(call: { source: "sip" | "browser"; origin: "live" | "sample" | "simulated" }) {
  return call.origin === "simulated" ? "Simulated phone call" : call.origin === "sample" ? "Sample call" : `${sources[call.source]} call`;
}

export function Latency({ label, title, value, target }: { label: string; title: string; value: number; target?: number }) {
  const over = target !== undefined && value > target;
  return <span className="latency" data-over={over || undefined} title={target === undefined ? title : `${title}. Target under ${milliseconds(target)}.`}>
    <span>{label}</span><b>{milliseconds(value)}</b>{over && <span className="sr-only">, over the {milliseconds(target)} target</span>}
  </span>;
}
