import { ButtonLink, Link } from "@/components/link";
import { ArrowUpRight } from "lucide-react";
import { api, clinic, type Appointment, type Callback } from "@/lib/clinic";
import { dayKey, validDay, nextDay, dateLabel, time, weekday } from "@/lib/format";
import { PageHeader, EmptyState } from "@/components/page";
import { Refresh } from "@/components/refresh";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Field, FieldGroup, FieldLabel } from "@/components/ui/field";

export default async function Today({ searchParams }: { searchParams: Promise<{ date?: string }> }) {
  const query = await searchParams;
  const today = dayKey(new Date(), clinic.timezone);
  const day = validDay(query.date) ? query.date : today;
  const [appointments, callbacks] = await Promise.all([
    api<Appointment[]>(`appointments?date=${day}&days=15`),
    api<Callback[]>("callbacks").catch(() => null), // The appointment book must load even if callbacks cannot.
  ]);
  const days = [day, nextDay(day)];
  const onDay = (date: string) => appointments.filter(item => dayKey(item.start, clinic.timezone) === date);
  const next = appointments.find(item => dayKey(item.start, clinic.timezone) > days[1]);
  const nextDate = next && dayKey(next.start, clinic.timezone);
  return <>
    <Refresh />
    <PageHeader title="Today" description={!callbacks ? "The next two days of appointments. Callbacks could not be loaded." : callbacks.length
      ? <><Link href="/callbacks">{callbacks.length} callback{callbacks.length !== 1 ? "s" : ""} waiting</Link>, and the next two days of appointments.</>
      : "No callbacks waiting. Here are the next two days of appointments."}>
      <ButtonLink href="/test-call" variant="outline" size="lg">Test the receptionist <ArrowUpRight aria-hidden="true" data-icon="inline-end" /></ButtonLink>
    </PageHeader>
    <div className="schedule-toolbar">
      <h2>Appointment book</h2>
      <form className="date-form" method="get"><FieldGroup><Field orientation="horizontal"><FieldLabel htmlFor="schedule-date">Starting</FieldLabel><Input id="schedule-date" name="date" type="date" defaultValue={day} key={day} required /></Field></FieldGroup><Button type="submit" variant="outline">Show</Button></form>
    </div>
    <div className="schedule-grid">{days.map((date, index) => {
      const items = onDay(date);
      const open = weekday(date).toLowerCase() in clinic.hours;
      return <section className="day-sheet" key={date} aria-labelledby={`day-${index}`}>
        <header className="day-heading"><h3 id={`day-${index}`}>{dateLabel(date)}</h3><span>{date === today ? "Today, " : date === nextDay(today) ? "Tomorrow, " : ""}{items.length || open ? `${items.length} appointment${items.length !== 1 ? "s" : ""}` : "closed"}</span></header>
        {items.length ? <ol className="appointment-list">{items.map(item => <li key={item.id} id={`appointment-${item.id}`} data-testid={`appointment-${item.id}`}>
          <div className="appointment-time"><time dateTime={item.start}>{time(item.start, clinic.timezone)}</time><span>{time(item.end, clinic.timezone)}</span></div>
          <div className="appointment-person"><h4>{item.name || "Reserved appointment"}</h4><p>{item.reason || "No reason recorded"}</p><span>{item.phone}</span></div>
        </li>)}</ol> : <EmptyState title={open ? "No appointments yet" : `Closed on ${weekday(date)}s`} action={nextDate && <ButtonLink variant="outline" href={`/?date=${nextDate}`}>Go to {dateLabel(nextDate)}</ButtonLink>}>{open ? "A booking made by the receptionist appears here within seconds." : "The receptionist still answers calls and books the next open day."}</EmptyState>}
      </section>;
    })}</div>
    <p className="page-note">Appointments are read from {clinic.doctor ? `${clinic.doctor}’s` : "the clinic"} calendar. This view refreshes automatically.</p>
  </>;
}
