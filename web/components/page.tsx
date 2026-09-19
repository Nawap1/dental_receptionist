import { Badge } from "@/components/ui/badge";
import { Empty, EmptyHeader, EmptyTitle, EmptyDescription } from "@/components/ui/empty";

export function PageHeader({ title, description, children }: { title: string; description: string; children?: React.ReactNode }) {
  return <header className="page-header"><div><p className="eyebrow">Reception desk</p><h1>{title}</h1><p className="lead">{description}</p></div>{children}</header>;
}

export function EmptyState({ title, children }: { title: string; children: React.ReactNode }) {
  return <Empty className="py-14"><EmptyHeader><EmptyTitle>{title}</EmptyTitle><EmptyDescription>{children}</EmptyDescription></EmptyHeader></Empty>;
}

export function Outcome({ value }: { value: string | null }) {
  const labels: Record<string, string> = { "faq-only": "FAQ answered", booked: "Booked", callback: "Callback requested", transferred: "Transferred", rescheduled: "Rescheduled", cancelled: "Cancelled", failed: "Failed", abandoned: "Ended early" };
  return <Badge variant={value === "failed" ? "destructive" : value === "booked" || value === "rescheduled" ? "default" : "secondary"}>{value ? labels[value] || value : "In progress"}</Badge>;
}
