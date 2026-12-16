import type { Trace } from "@/lib/clinic";

type Step = { id: string; at: string; name: string; duration_ms: number; status: string; args: Record<string, unknown> };
export type TimelineEvent =
  | { kind: "tool"; id: string; at: string; title: string; step: Step; inner: Step[] }
  | { kind: "handoff"; id: string; at: string; title: string; detail: string }
  | { kind: "interruption"; id: string; at: string; title: string; stopMs: number | null };

// What a step did, and what to call it when it did not finish.
const titles: Record<string, [string, string]> = {
  lookup_patient: ["Looked up the caller", "Caller lookup"], save_patient: ["Saved the caller", "Saving the caller"],
  identify: ["Recorded the caller’s name", "Recording the name"], find_appointments: ["Checked existing appointments", "Appointment check"],
  availability: ["Checked open slots", "Slot check"], book: ["Booked the appointment", "Booking"], modify: ["Changed the appointment", "Appointment change"],
  reschedule: ["Moved the appointment", "Reschedule"], cancel: ["Cancelled the appointment", "Cancellation"], callback: ["Saved a callback request", "Callback request"],
  schedule_callback: ["Scheduled a doctor callback", "Callback scheduling"],
  transfer: ["Called the on-call doctor", "Call to the on-call doctor"], scheduling: ["Chose scheduling", "Move to scheduling"],
  frontdesk: ["Returned to reception", "Return to reception"], finish_call: ["Ended the call", "Ending the call"],
};
const agents: Record<string, string> = { FrontDeskAgent: "Front desk", BookingAgent: "Booking", EscalationAgent: "Escalation" };
export const agentName = (name: string | null) => name ? agents[name] || name.replace(/Agent$/, "") : "Receptionist";

function title(step: Step) {
  const known = titles[step.name.replace(/^agent\./, "")];
  if (step.status === "ok") return known ? known[0] : step.name;
  return `${known ? known[1] : step.name} ${step.status === "cancelled" ? "stopped early" : "failed"}`;
}

/** One list in time order. An API request made by an agent tool is shown inside that tool, not as a second event. */
export function timeline(call: Trace): TimelineEvent[] {
  const tools = call.tool_calls.filter(step => step.name.startsWith("agent.")).map(step => ({ step, inner: [] as Step[] }));
  const alone: Step[] = [];
  for (const step of call.tool_calls.filter(step => !step.name.startsWith("agent."))) {
    const at = Date.parse(step.at);
    const parent = tools.find(tool => {
      const start = Date.parse(tool.step.at);
      return at >= start - 5 && at + step.duration_ms <= start + tool.step.duration_ms + 50;
    });
    if (parent) parent.inner.push(step); else alone.push(step);
  }
  const events: TimelineEvent[] = [
    ...[...tools, ...alone.map(step => ({ step, inner: [] as Step[] }))].map(({ step, inner }) =>
      ({ kind: "tool" as const, id: step.id, at: step.at, title: title(step), step, inner })),
    ...call.handoffs.map(item => ({ kind: "handoff" as const, id: item.id, at: item.at, title: "Handed over", detail: `${agentName(item.from_agent)} to ${agentName(item.to_agent)}` })),
    ...call.metrics.filter(metric => metric.name === "interruption_stop_ms" && metric.method === "audio_sink_playout")
      .map(metric => ({ kind: "interruption" as const, id: metric.id, at: metric.at, title: "Caller interrupted", stopMs: metric.value })),
  ];
  return events.sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
}
