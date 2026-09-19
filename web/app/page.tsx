import Link from "next/link";
import { CalendarDays, ArrowUpRight } from "lucide-react";
import { api, clinic, type Appointment } from "@/lib/clinic";
import { dayKey, validDay, nextDay, dateLabel, time } from "@/lib/format";
import { PageHeader, EmptyState } from "@/components/page";
import { Refresh } from "@/components/refresh";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Field, FieldGroup, FieldLabel } from "@/components/ui/field";

export default async function Today({ searchParams }: { searchParams: Promise<{ date?: string }> }) {
  const query = await searchParams;
  const today = dayKey(new Date(), clinic.timezone);
  const day = validDay(query.date) ? query.date : today;
  const appointments = await api<Appointment[]>(`appointments?date=${day}&days=2`);
  return <>
    <Refresh />
    <PageHeader title="Today" description="The next two days, ready for the morning handover.">
      <Link href="/test-call" className={buttonVariants({ variant: "outline", size: "lg" })}>Test the receptionist <ArrowUpRight aria-hidden="true" data-icon="inline-end" /></Link>
    </PageHeader>
    <div className="schedule-toolbar">
      <div className="section-caption"><CalendarDays aria-hidden="true" /><span>Appointment book</span><Badge variant="secondary">{appointments.length} scheduled</Badge></div>
      <form className="date-form" method="get"><FieldGroup><Field orientation="horizontal"><FieldLabel htmlFor="schedule-date">Starting</FieldLabel><Input id="schedule-date" name="date" type="date" defaultValue={day} required /></Field></FieldGroup><Button type="submit" variant="outline">Show</Button></form>
    </div>
    <div className="schedule-grid">{[day, nextDay(day)].map((date, index) => {
      const items = appointments.filter(item => dayKey(item.start, clinic.timezone) === date);
      return <section className="day-sheet" key={date} aria-labelledby={`day-${index}`}>
        <header className="day-heading"><p className="eyebrow">{day === today ? index === 0 ? "Today" : "Tomorrow" : index === 0 ? "Selected day" : "Next day"}</p><h2 id={`day-${index}`}>{dateLabel(date)}</h2><span>{items.length} appointment{items.length !== 1 ? "s" : ""}</span></header>
        {items.length ? <ol className="appointment-list">{items.map(item => <li key={item.id} data-testid={`appointment-${item.id}`}>
          <div className="appointment-time"><time dateTime={item.start}>{time(item.start, clinic.timezone)}</time><span>{time(item.end, clinic.timezone)}</span></div>
          <div className="appointment-person"><h3>{item.name || "Reserved appointment"}</h3><p>{item.reason || "No reason recorded"}</p><span>{item.phone}</span></div>
        </li>)}</ol> : <EmptyState title="Nothing scheduled">Appointments will appear here when they are booked.</EmptyState>}
      </section>;
    })}</div>
    <p className="page-note">Appointments are read from the clinic calendar. This view refreshes automatically.</p>
  </>;
}
