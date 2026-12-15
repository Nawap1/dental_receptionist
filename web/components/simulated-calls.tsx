"use client";

import { useEffect, useState } from "react";
import { ButtonLink } from "@/components/link";
import { PhoneCall } from "lucide-react";
import { readSimulatedCall, startSimulatedCall } from "@/app/actions";
import { EmptyState } from "@/components/page";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import type { Scenario, SimulatedCall } from "@/lib/clinic";

const states = { dialing: "Dialing", ringing: "Ringing", "in-call": "In call", saving: "Saving the trace", completed: "Call completed", failed: "Call failed" };
const finished = (call: SimulatedCall | null) => !call || call.state === "completed" || call.state === "failed";

export function SimulatedCalls({ scenarios, available }: { scenarios: Scenario[]; available: boolean }) {
  const [chosen, setChosen] = useState(scenarios[0].id);
  const [call, setCall] = useState<SimulatedCall | null>(null);
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);
  const running = starting || !finished(call);
  const scenario = scenarios.find(item => item.id === (running && call ? call.scenario : chosen))!;
  const id = call?.id;

  useEffect(() => {
    if (!id || !running) return;
    let stopped = false;
    let misses = 0;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      const update = await readSimulatedCall(id!).catch(() => ({ error: "Connection lost" }) as { call?: SimulatedCall });
      if (stopped) return;
      if (update.call) { misses = 0; setCall(update.call); }
      else if (++misses >= 5) { setError("The call status could not be read. The finished call will still appear in Calls."); setCall(null); return; }
      timer = setTimeout(poll, 500);
    }
    timer = setTimeout(poll, 300);
    return () => { stopped = true; clearTimeout(timer); };
  }, [id, running]);

  async function start() {
    setError(""); setCall(null); setStarting(true);
    const result = await startSimulatedCall(chosen).catch(() => ({ error: "The clinic API is not responding. Please retry." }) as { call?: SimulatedCall; error?: string });
    if (result.call) setCall(result.call); else setError(result.error || "The call could not start.");
    setStarting(false);
  }

  return <div className="test-call-grid"><section className="panel call-setup" aria-labelledby="scenario-heading">
    <div className="panel-heading"><h2 id="scenario-heading">Choose a caller</h2></div>
    <fieldset disabled={running}><legend className="sr-only">Call scenario</legend>{scenarios.map(item =>
      <label key={item.id} className="scenario"><input type="radio" name="scenario" value={item.id} checked={chosen === item.id} onChange={() => setChosen(item.id)} />
        <span><strong>{item.title}</strong><span>{item.summary}</span><span className="num">{item.caller.name}, {item.caller.phone}</span></span></label>)}</fieldset>
    <div className="call-setup-action">
      <Button size="lg" onClick={start} disabled={running || !available}><PhoneCall data-icon="inline-start" aria-hidden="true" />{running ? "Call in progress" : "Place simulated call"}</Button>
      {!available && <p className="page-note">Simulated calls need the local phone service. Start every service with <code>docker compose up</code>.</p>}
      {error && <Alert variant="destructive"><AlertTitle>Call needs attention</AlertTitle><AlertDescription>{error}</AlertDescription></Alert>}
    </div>
    <div className="panel-foot"><p><strong>Real:</strong> a phone call over SIP to the local LiveKit server, the agents, their tools, booking rules and the saved trace.</p>
      <p><strong>Stand-ins:</strong> the caller sends tones that map to written lines, replies follow fixed rules, and the voice is a hum. Talking by microphone needs the real providers.</p></div>
  </section>
  <section className="panel" aria-labelledby="live-heading">
    <div className="panel-heading"><h2 id="live-heading">{call ? scenario.title : "This call"}</h2><span role="status" aria-live="polite" className="call-state" data-state={call?.state}>{call ? states[call.state] : starting ? "Starting" : "Not started"}</span></div>
    {call ? <><ol className="call-events" aria-live="polite" aria-relevant="additions">{call.events.map((event, index) =>
        <li key={index} data-speaker={event.speaker.toLowerCase()}><time className="num">{event.at.toFixed(1)} s</time><p><strong>{event.speaker}</strong>{event.text}</p></li>)}
        {!finished(call) && call.events.length === 0 && <li><time className="num">0.0 s</time><p>Calling the clinic number.</p></li>}</ol>
      {call.state === "completed" && call.trace_id && <div className="call-done"><p>The receptionist’s replies, response times and tool activity are in the trace.</p><ButtonLink size="lg" href={`/calls/${call.trace_id}`}>Open the call trace</ButtonLink></div>}
      {call.state === "failed" && <div className="call-done"><Alert variant="destructive"><AlertTitle>The call did not finish</AlertTitle><AlertDescription>{call.error}</AlertDescription></Alert></div>}</>
    : <EmptyState title="The caller’s lines appear here">They will say: {scenario.lines.map(line => `“${line}”`).join(" ")}</EmptyState>}
  </section></div>;
}
