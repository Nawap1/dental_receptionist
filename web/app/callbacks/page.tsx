import { ButtonLink, Link } from "@/components/link";
import { CalendarDays } from "lucide-react";
import { api, clinic, clinicMode, type Callback } from "@/lib/clinic";
import { dateLabel, dateTime, dayKey, time } from "@/lib/format";
import { PageHeader, EmptyState } from "@/components/page";
import { Refresh } from "@/components/refresh";
import { CompleteCallback } from "@/components/complete-callback";

export const metadata = { title: "Callbacks" };

function Summary({ item }: { item: Callback }) {
  const slot = item.scheduled;
  const day = slot && dayKey(slot.start, clinic.timezone);
  // Keep clinical concerns in the caller's own words, with the full exchange below.
  const reason = item.reason.replace(/\s+/g, " ").trim();
  return <div className="callback-summary">
    <h3>Summary</h3>
    <p>{item.name.split(" ")[0]} asked for a call from {clinic.doctor || "the doctor"}. “{reason.length > 180 ? reason.slice(0, 179) + "…" : reason}”</p>
    {day && slot ? <Link href={`/?date=${day}#appointment-${slot.id}`}>
      <CalendarDays aria-hidden="true" size={16} />
      <span>{clinic.doctor || "Doctor"} · {dateLabel(day)} · {time(slot.start, clinic.timezone)} – {time(slot.end, clinic.timezone)}</span>
    </Link> : <p className="callback-status">{item.calendar_checked ? "Callback requested · Time pending" : "Callback requested · Calendar unavailable"}</p>}
  </div>;
}

export default async function Callbacks() {
  const [callbacks, status] = await Promise.all([api<Callback[]>("callbacks"), clinicMode()]);
  const saved = status?.mode === "demo" ? "demo records" : "clinic’s Sheet";
  callbacks.sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at));
  return <><Refresh /><PageHeader title="Callbacks" description={callbacks.length ? `${callbacks.length} ${callbacks.length === 1 ? "person is" : "people are"} waiting to hear from the clinic, oldest first.` : "Nobody is waiting to hear from the clinic."} />
    {callbacks.length ? <ol className="callback-list">{callbacks.map(item => <li key={item.id} data-testid={`callback-${item.id}`}>
      <div className="callback-main">
        <h2>{item.name}</h2>
        <p className="callback-phone"><a href={`tel:${item.phone}`}>{item.phone}</a><span>Requested {dateTime(item.created_at, clinic.timezone)}</span></p>
        <Summary item={item} />
        <details><summary>Conversation before the request</summary><p className="callback-transcript">{item.transcript || "No transcript recorded."}</p></details>
      </div>
      <CompleteCallback id={item.id} />
    </li>)}</ol> : <section className="day-sheet"><EmptyState title="The queue is clear" action={<ButtonLink variant="outline" href="/calls">Review calls</ButtonLink>}>New requests appear here as soon as a caller asks. Completed ones stay in the {saved}.</EmptyState></section>}
    {callbacks.length > 0 && <p className="page-note">Mark done after following up. The request leaves this queue and stays in the {saved}.</p>}
  </>;
}
