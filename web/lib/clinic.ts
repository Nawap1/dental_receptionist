import "server-only";
import { readFileSync } from "node:fs";
import path from "node:path";
import { parse } from "yaml";
import { notFound } from "next/navigation";
import { cache } from "react";

const config = parse(readFileSync(process.env.CLINIC_CONFIG || path.resolve(process.cwd(), "../clinic.yaml"), "utf8"));
if (typeof config.name !== "string" || typeof config.timezone !== "string") throw new Error("Clinic configuration is incomplete");
export const clinic: { name: string; doctor?: string; timezone: string; hours: Record<string, unknown> } = config;

export async function api<T>(resource: string, init?: RequestInit): Promise<T> {
  if (!process.env.API_TOKEN) throw new Error("Clinic connection is not configured");
  let response: Response;
  try {
    response = await fetch(`${process.env.API_URL || "http://127.0.0.1:8000"}/api/${resource}`, {
      ...init, cache: "no-store", signal: AbortSignal.timeout(25_000),
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${process.env.API_TOKEN}` },
    });
  } catch {
    throw new Error("Clinic connection is unavailable. Please retry.");
  }
  if (response.status === 404) notFound();
  if (!response.ok) throw new Error("Clinic data could not be saved or loaded. Please retry.");
  return response.json();
}

export type Mode = { mode: "demo" | "live"; simulator: boolean };
/** Null means the API could not be reached, so no label may claim either mode. */
export const clinicMode = cache(async (): Promise<Mode | null> => {
  try { return await api<Mode>("status"); } catch { return null; }
});

export type Scenario = { id: string; title: string; summary: string; caller: { name: string; phone: string }; lines: string[] };
export type SimulatedCall = {
  id: string; scenario: string; state: "dialing" | "ringing" | "in-call" | "saving" | "completed" | "failed";
  error: string | null; events: { at: number; speaker: string; text: string }[]; trace_id: string | null;
};
export type Appointment = { id: string; phone: string; name: string; reason: string; start: string; end: string; status: string };
export type Callback = {
  id: string; name: string; phone: string; reason: string; transcript: string; created_at: string;
  scheduled: Appointment | null; calendar_checked: boolean;
};
export type Call = {
  id: string; source: "sip" | "browser"; origin: "live" | "sample" | "simulated"; caller_phone: string; started_at: string; ended_at: string | null;
  outcome: string | null; estimated_cost_usd: number | null; duration_seconds: number | null;
  usage: { llm_input_tokens: number; llm_output_tokens: number; tts_characters: number; stt_audio_seconds: number };
};
export type Trace = Call & {
  turns: { id: string; at: string; speaker: string; text: string; agent: string | null; interrupted: boolean;
    stt_latency_ms: number | null; llm_ttft_ms: number | null; tts_first_audio_ms: number | null }[];
  tool_calls: { id: string; at: string; name: string; args: Record<string, unknown>; duration_ms: number; status: string }[];
  handoffs: { id: string; at: string; from_agent: string; to_agent: string }[];
  metrics: { id: string; at: string; name: string; value: number; method: string | null }[];
};
