import Link from "next/link";
import { notFound } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { api, clinic, type Trace } from "@/lib/clinic";
import { dateTime, duration, cost, milliseconds } from "@/lib/format";
import { Outcome, EmptyState } from "@/components/page";
import { Refresh } from "@/components/refresh";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";

export const metadata = { title: "Call detail" };

export default async function CallDetail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(id)) notFound();
  const call = await api<Trace>(`traces/${id}`);
  const seconds = call.ended_at ? (Date.parse(call.ended_at) - Date.parse(call.started_at)) / 1000 : null;
  const elapsed = (at: string) => duration((Date.parse(at) - Date.parse(call.started_at)) / 1000);
  const activity = [
    ...call.tool_calls.map(tool => ({ ...tool, kind: "tool" as const })),
    ...call.handoffs.map(handoff => ({ ...handoff, kind: "handoff" as const })),
  ].sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  const cuts = call.metrics.filter(metric => metric.name === "interruption_stop_ms" && metric.method === "audio_sink_playout");
  return <>
    {!call.ended_at && <Refresh />}
    <Link className={buttonVariants({ variant: "ghost" })} href="/calls"><ArrowLeft data-icon="inline-start" aria-hidden="true" />All calls</Link>
    <header className="call-detail-heading"><p className="eyebrow">{call.source === "sip" ? "Phone call" : "Browser call"} · {dateTime(call.started_at, clinic.timezone)}</p><h1>{call.caller_phone}</h1><Outcome value={call.outcome} /><p className="call-id">{call.id}</p></header>
    <dl className="call-facts"><div><dt>Duration</dt><dd>{duration(seconds)}</dd></div><div><dt>Estimated cost</dt><dd>{cost(call.estimated_cost_usd)}</dd></div><div><dt>Model tokens</dt><dd>{call.usage.llm_input_tokens + call.usage.llm_output_tokens}<small>{call.usage.llm_input_tokens} in · {call.usage.llm_output_tokens} out</small></dd></div><div><dt>Speech usage</dt><dd>{call.usage.tts_characters} chars<small>{call.usage.stt_audio_seconds.toFixed(1)} sec recognized</small></dd></div></dl>
    <div className="trace-grid"><section className="transcript" aria-labelledby="transcript-heading"><div className="section-heading"><h2 id="transcript-heading">Transcript</h2><span>{call.turns.length} turns</span></div>
      {call.turns.length ? <ol>{call.turns.map(turn => <li key={turn.id} className="transcript-turn" data-speaker={turn.speaker}>
        <header><strong>{turn.speaker === "user" ? "Caller" : turn.agent || "Assistant"}</strong><span className="mono">{elapsed(turn.at)}</span>{turn.interrupted && <Badge variant="outline">Interrupted</Badge>}</header>
        <p>{turn.text}</p><div className="turn-metrics">{([ ["STT", turn.stt_latency_ms], ["LLM TTFT", turn.llm_ttft_ms], ["TTS first audio", turn.tts_first_audio_ms] ] as const).map(([name, value]) => value !== null && <Badge key={name} variant="secondary">{name} {milliseconds(value)}</Badge>)}</div>
      </li>)}</ol> : <EmptyState title="Waiting for the transcript">The full conversation is saved when the call ends.</EmptyState>}
      <p className="page-note">Latency badges appear only where measured. Interrupted speech shows the words retained by the agent.</p>
    </section>
    <aside className="activity" aria-labelledby="activity-heading"><div className="section-heading"><h2 id="activity-heading">Activity</h2><span>{activity.length} events</span></div>
      {activity.length ? <ol className="activity-list">{activity.map(item => <li key={`${item.kind}-${item.id}`}><span className="activity-time mono">{elapsed(item.at)}</span>
        {item.kind === "handoff" ? <><Badge variant="outline">Handoff</Badge><p>{item.from_agent}<span className="handoff-arrow">→</span>{item.to_agent}</p></> : <><div className="tool-title"><strong>{item.name}</strong><Badge variant={item.status === "error" ? "destructive" : "outline"}>{item.status}</Badge></div><span className="muted mono">{milliseconds(item.duration_ms)}</span><details><summary>Arguments</summary><pre>{JSON.stringify(item.args, null, 2)}</pre></details></>}
      </li>)}</ol> : <p className="muted">No tools or handoffs recorded.</p>}
      {cuts.length > 0 && <div className="cut-note"><h3>Interruption stop</h3>{cuts.map(metric => <p key={metric.id}>{milliseconds(metric.value)} <span>at {elapsed(metric.at)}</span></p>)}<p className="muted">Measured at the agent audio output.</p></div>}
      <p className="page-note">Agent tool time includes its HTTP work; these durations overlap and should not be added.</p>
    </aside></div>
  </>;
}
