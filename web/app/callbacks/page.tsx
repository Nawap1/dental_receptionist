import { api, clinic, type Callback } from "@/lib/clinic";
import { dateTime } from "@/lib/format";
import { PageHeader, EmptyState } from "@/components/page";
import { Refresh } from "@/components/refresh";
import { CompleteCallback } from "@/components/complete-callback";
import { Badge } from "@/components/ui/badge";

export const metadata = { title: "Callbacks" };

export default async function Callbacks() {
  const callbacks = await api<Callback[]>("callbacks");
  callbacks.sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at));
  return <><Refresh /><PageHeader title="Callbacks" description="People waiting to hear from the clinic, oldest first."><Badge variant="secondary">{callbacks.length} open</Badge></PageHeader>
    {callbacks.length ? <ol className="callback-list">{callbacks.map(item => <li key={item.id} data-testid={`callback-${item.id}`}>
      <div className="callback-main"><p className="eyebrow">Requested {dateTime(item.created_at, clinic.timezone)}</p><h2>{item.name}</h2><p className="callback-phone">{item.phone}</p><p>{item.reason}</p><details><summary>Conversation so far</summary><p className="callback-transcript">{item.transcript || "No transcript recorded."}</p></details></div>
      <CompleteCallback id={item.id} />
    </li>)}</ol> : <section className="day-sheet"><EmptyState title="The queue is clear">New callback requests will appear here. Completed requests stay saved in the clinic’s Sheet.</EmptyState></section>}
    <p className="page-note">Mark done after following up. This updates the clinic’s Sheet and removes the request from the open queue.</p>
  </>;
}
