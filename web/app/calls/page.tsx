import { ButtonLink, Link } from "@/components/link";
import { ChevronRight } from "lucide-react";
import { api, clinic, type Call } from "@/lib/clinic";
import { dateTime, duration, cost } from "@/lib/format";
import { PageHeader, EmptyState, Outcome, callSource } from "@/components/page";
import { Refresh } from "@/components/refresh";

export const metadata = { title: "Calls" };

export default async function Calls({ searchParams }: { searchParams: Promise<{ page?: string }> }) {
  const query = await searchParams;
  const page = /^\d{1,5}$/.test(query.page || "") ? Math.max(1, Number(query.page)) : 1;
  const calls = await api<Call[]>(`traces?limit=20&offset=${(page - 1) * 20}`);
  return <><Refresh /><PageHeader title="Calls" description="Each call with its outcome. Open one for the transcript, response times and tool activity." />
    <section className="calls-sheet" aria-label="Call history">
      <div className="call-columns" aria-hidden="true"><span>Caller</span><span>Started</span><span>Outcome</span><span className="num">Duration</span><span className="num">Est. cost</span><span /></div>
      {calls.length ? <ol className="call-list">{calls.map(call => <li key={call.id}><Link className="call-row" href={`/calls/${call.id}`} data-testid={`call-${call.id}`}>
        <div className="call-who"><h2>{call.caller_phone}</h2><p>{callSource(call)}</p></div>
        <time className="call-when" dateTime={call.started_at}>{dateTime(call.started_at, clinic.timezone)}</time><div className="call-outcome"><Outcome value={call.outcome} /></div><span className="call-duration num">{duration(call.duration_seconds)}</span><span className="call-cost num">{cost(call.estimated_cost_usd)}</span><ChevronRight aria-hidden="true" />
      </Link></li>)}</ol> : <EmptyState title={page > 1 ? "No older calls" : "No calls yet"} action={<ButtonLink variant="outline" href={page > 1 ? "/calls" : "/test-call"}>{page > 1 ? "Back to the newest" : "Make a test call"}</ButtonLink>}>{page > 1 ? "You have reached the end of the history." : "A finished call leaves its transcript, response times and activity here."}</EmptyState>}
    </section>
    <div className="pagination"><span>{calls.length ? `${(page - 1) * 20 + 1} to ${(page - 1) * 20 + calls.length}, newest first` : `Page ${page}`}</span><div>{page > 1 && <ButtonLink variant="outline" href={`/calls?page=${page - 1}`}>Newer calls</ButtonLink>}{calls.length === 20 && <ButtonLink variant="outline" href={`/calls?page=${page + 1}`}>Older calls</ButtonLink>}</div></div>
    <p className="page-note">Cost is estimated from measured model and speech usage.</p>
  </>;
}
