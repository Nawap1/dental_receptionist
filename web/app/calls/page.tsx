import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { api, clinic, type Call } from "@/lib/clinic";
import { dateTime, duration, cost } from "@/lib/format";
import { PageHeader, EmptyState, Outcome } from "@/components/page";
import { Refresh } from "@/components/refresh";
import { buttonVariants } from "@/components/ui/button";

export const metadata = { title: "Calls" };

export default async function Calls({ searchParams }: { searchParams: Promise<{ page?: string }> }) {
  const query = await searchParams;
  const page = /^\d{1,5}$/.test(query.page || "") ? Math.max(1, Number(query.page)) : 1;
  const calls = await api<Call[]>(`traces?limit=20&offset=${(page - 1) * 20}`);
  return <><Refresh /><PageHeader title="Calls" description="Every conversation, its next step, and the work behind it." />
    <section className="calls-sheet" aria-label="Call history">
      <div className="call-columns" aria-hidden="true"><span>Caller / started</span><span>Outcome</span><span>Duration</span><span>Est. cost</span><span /></div>
      {calls.length ? <ol className="call-list">{calls.map(call => <li key={call.id}><Link className="call-row" href={`/calls/${call.id}`} data-testid={`call-${call.id}`}>
        <div><h2>{call.caller_phone}</h2><p>{dateTime(call.started_at, clinic.timezone)} <span>· {call.source === "sip" ? "Phone" : "Browser"}</span></p></div>
        <div><Outcome value={call.outcome} /></div><span className="mono">{duration(call.duration_seconds)}</span><span className="call-cost mono">{cost(call.estimated_cost_usd)}</span><ArrowUpRight aria-hidden="true" />
      </Link></li>)}</ol> : <EmptyState title="No calls here yet">A finished test call will leave its transcript and activity here.</EmptyState>}
    </section>
    <div className="pagination"><span>Page {page} · Newest first</span><div>{page > 1 && <Link href={`/calls?page=${page - 1}`} className={buttonVariants({ variant: "outline" })}>Newer calls</Link>}{calls.length === 20 && <Link href={`/calls?page=${page + 1}`} className={buttonVariants({ variant: "outline" })}>Older calls</Link>}</div></div>
    <p className="page-note">Cost is an estimate from measured model and speech usage. A missing measurement is shown explicitly.</p>
  </>;
}
