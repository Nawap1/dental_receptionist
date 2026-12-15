import { ButtonLink } from "@/components/link";
import { notFound } from "next/navigation";
import { ArrowLeft, ArrowRightLeft, Hand, PhoneIncoming, PhoneOff, Wrench } from "lucide-react";
import { api, clinic, type Trace } from "@/lib/clinic";
import { dateTime, duration, cost, median, milliseconds, TARGETS } from "@/lib/format";
import { agentName, timeline } from "@/lib/timeline";
import { EmptyState, Latency, Outcome, callSource, outcomeLabel } from "@/components/page";
import { Refresh } from "@/components/refresh";
import { Badge } from "@/components/ui/badge";

export const metadata = { title: "Call detail" };

export default async function CallDetail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(id)) notFound();
  const call = await api<Trace>(`traces/${id}`);
  const seconds = call.ended_at ? (Date.parse(call.ended_at) - Date.parse(call.started_at)) / 1000 : null;
  const elapsed = (at: string) => duration(Math.max(0, (Date.parse(at) - Date.parse(call.started_at)) / 1000));
  const events = timeline(call);
  const measured = (values: (number | null)[]) => values.filter(value => value !== null);
  const stops = events.flatMap(event => event.kind === "interruption" && event.stopMs !== null ? [event.stopMs] : []);
  const simulated = call.origin === "simulated";
  const targets = simulated ? { stt: undefined, llm: undefined, tts: undefined } : TARGETS; // A stand-in cannot meet or miss a provider target.
  const stages: { name: string; values: number[]; target?: number }[] = [
    { name: "Speech recognized", values: measured(call.turns.map(turn => turn.stt_latency_ms)), target: targets.stt },
    { name: "Model’s first word", values: measured(call.turns.map(turn => turn.llm_ttft_ms)), target: targets.llm },
    { name: "First audio", values: measured(call.turns.map(turn => turn.tts_first_audio_ms)), target: targets.tts },
    { name: "Stops when interrupted", values: stops, target: TARGETS.stop },
  ];
  const tokens = call.usage.llm_input_tokens + call.usage.llm_output_tokens;
  return <>
    {!call.ended_at && <Refresh />}
    <ButtonLink variant="ghost" className="back-link" href="/calls"><ArrowLeft data-icon="inline-start" aria-hidden="true" />All calls</ButtonLink>
    <header className="call-detail-heading"><div><h1>{call.caller_phone}</h1><Outcome value={call.outcome} /></div><p className="lead">{callSource(call)}, {dateTime(call.started_at, clinic.timezone)}</p></header>
    {call.origin === "sample" && <p className="origin-note" role="note"><strong>Sample call.</strong> Adapted from a measured call on 19 September 2026. Timings, usage and cost are as recorded. Names, numbers and dates are replaced.</p>}
    {call.origin === "simulated" && <p className="origin-note" role="note"><strong>Simulated call.</strong> A real SIP call to the local server, handled by the same agents and tools as a live call. Speech and language are scripted stand-ins, so these timings say nothing about the real providers.</p>}

    <section className="panel" aria-labelledby="timing-heading">
      <div className="panel-heading"><h2 id="timing-heading">{simulated ? "Stand-in timings" : "Response times"}</h2><span>{simulated ? "Not provider measurements" : "Median for this call"}</span></div>
      <dl className="stage-grid">{stages.map(({ name, values, target }) => {
        const value = median(values);
        const over = value !== null && target !== undefined && value > target;
        return <div key={name} data-over={over || undefined}><dt>{name}</dt><dd>{value === null ? <span className="missing">Not measured</span> : milliseconds(value)}</dd>
          <span className="stage-note">{target === undefined ? "Local stand-in" : over ? `${milliseconds(Math.round(value) - target)} over the ${milliseconds(target)} target` : `Target under ${milliseconds(target)}`}</span></div>;
      })}</dl>
      <dl className="fact-row"><div><dt>Duration</dt><dd>{duration(seconds)}</dd></div><div><dt>Estimated cost</dt><dd>{cost(call.estimated_cost_usd)}</dd></div><div><dt>Model tokens</dt><dd>{tokens.toLocaleString("en-US")}</dd></div><div><dt>Speech</dt><dd>{call.usage.tts_characters.toLocaleString("en-US")} characters spoken, {call.usage.stt_audio_seconds.toFixed(1)} s heard</dd></div></dl>
    </section>

    <div className="trace-grid"><section className="transcript" aria-labelledby="transcript-heading"><div className="section-heading"><h2 id="transcript-heading">Transcript</h2><span>{call.turns.length} turns</span></div>
      {call.turns.length ? <ol>{call.turns.map(turn => <li key={turn.id} className="transcript-turn" data-speaker={turn.speaker}>
        <time className="turn-time num">{elapsed(turn.at)}</time>
        <div><header><strong>{turn.speaker === "user" ? "Caller" : agentName(turn.agent)}</strong>{turn.interrupted && <Badge variant="outline">Interrupted</Badge>}</header>
        <p>{turn.text}</p><div className="turn-metrics">
          {turn.stt_latency_ms !== null && <Latency label="STT" title="Speech to final transcript" value={turn.stt_latency_ms} target={targets.stt} />}
          {turn.llm_ttft_ms !== null && <Latency label="LLM TTFT" title="Language model, time to first token" value={turn.llm_ttft_ms} target={targets.llm} />}
          {turn.tts_first_audio_ms !== null && <Latency label="TTS" title="Speech synthesis, time to first audio" value={turn.tts_first_audio_ms} target={targets.tts} />}
        </div></div>
      </li>)}</ol> : <EmptyState title="Waiting for the transcript">The full conversation is saved when the call ends.</EmptyState>}
      <p className="page-note">A badge appears only where the stage was measured. Interrupted speech shows the words the agent kept.</p>
    </section>
    <aside className="activity" aria-labelledby="activity-heading"><div className="section-heading"><h2 id="activity-heading">Activity</h2><span>{events.length} event{events.length !== 1 ? "s" : ""}</span></div>
      <ol className="activity-list">
        <li data-kind="edge"><time className="num">0:00</time><PhoneIncoming aria-hidden="true" /><div><p className="event-title">Call started</p></div></li>
        {events.map(event => <li key={`${event.kind}-${event.id}`} data-kind={event.kind} data-status={event.kind === "tool" ? event.step.status : undefined}>
          <time className="num">{elapsed(event.at)}</time>
          {event.kind === "tool" ? <Wrench aria-hidden="true" /> : event.kind === "handoff" ? <ArrowRightLeft aria-hidden="true" /> : <Hand aria-hidden="true" />}
          <div>
            <div className="event-line"><p className="event-title">{event.title}</p>
              {event.kind === "tool" && <span className="num">{milliseconds(event.step.duration_ms)}</span>}
              {event.kind === "interruption" && event.stopMs !== null && <span className="num">{milliseconds(event.stopMs)}</span>}</div>
            {event.kind === "handoff" && <p className="event-detail">{event.detail}</p>}
            {event.kind === "interruption" && <p className="event-detail">Until the agent’s audio stopped</p>}
            {event.kind === "tool" && <details><summary><code>{event.step.name}</code></summary>
              {event.inner.map(step => <p className="event-detail" key={step.id}>API request <code>{step.name}</code>, {milliseconds(step.duration_ms)}{step.status !== "ok" && `, ${step.status}`}</p>)}
              <pre>{JSON.stringify(event.step.args, null, 2)}</pre></details>}
          </div>
        </li>)}
        <li data-kind="edge"><time className="num">{duration(seconds) === "In progress" ? "" : duration(seconds)}</time><PhoneOff aria-hidden="true" /><div><p className="event-title">{call.ended_at ? "Call ended" : "Call in progress"}</p>{call.ended_at && <p className="event-detail">{outcomeLabel(call.outcome)}</p>}</div></li>
      </ol>
      <p className="call-id">Call ID <code>{call.id}</code></p>
    </aside></div>
  </>;
}
