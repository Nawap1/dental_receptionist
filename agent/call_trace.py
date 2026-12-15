"""Map measured LiveKit history to the backend's call snapshot contract."""
import ast
from datetime import datetime, timezone
import json
import math


def estimate_cost(usage, *, tts_per_million=0.0, stt_per_hour=0.0):
    """USD estimate, not a bill. Luna rates checked 2026-09-19; speech defaults to Azure F0."""
    if any(not math.isfinite(rate) or rate < 0 for rate in (tts_per_million, stt_per_hour)):
        raise ValueError("Speech estimate rates must be finite and nonnegative")
    total = 0.0
    for model in usage.model_usage:
        if model.type == "llm_usage":
            if model.model != "gpt-5.6-luna":
                return None  # Do not guess rates when OPENAI_MODEL changes.
            cached, writes = model.input_cached_tokens, model.input_cache_creation_tokens
            total += (max(0, model.input_tokens - cached - writes) * 0.20 + cached * 0.02
                      + writes * 0.25 + model.output_tokens * 1.20) / 1_000_000
        elif model.type == "tts_usage":
            total += model.characters_count * tts_per_million / 1_000_000
        elif model.type == "stt_usage":
            total += model.audio_duration * stt_per_hour / 3600
    return total


class ToolRecorder:
    """Measure SDK tool dispatch to completion; HTTP calls are recorded separately."""
    def __init__(self):
        self.pending, self.records = {}, []

    def __call__(self, event):
        update = event.update
        if update.type == "tool_call_started":
            call = update.function_call
            try:
                args = json.loads(call.arguments)
            except (ValueError, TypeError):
                args = {}
            self.pending[call.call_id] = (event.created_at, {"id": call.call_id, "at": timestamp(event.created_at),
                "name": "agent." + call.name, "args": args if isinstance(args, dict) else {}})
        elif update.type == "tool_call_ended" and update.call_id in self.pending:
            started, record = self.pending.pop(update.call_id)
            status = "ok" if update.status == "done" else update.status
            try:
                # The SDK hands over str(result), which for a dict is Python syntax rather than JSON.
                result = ast.literal_eval(update.message or "None")
                if isinstance(result, dict) and result.get("ok") is False:
                    status = "error"
            except (ValueError, SyntaxError):
                pass  # Plain text results carry no success flag.
            self.records.append({**record, "duration_ms": max(0, (event.created_at - started) * 1000), "status": status})

    def close(self, at):
        """Record tools the hangup cut off, so an unfinished write is visible in the trace."""
        for started, record in self.pending.values():
            self.records.append({**record, "duration_ms": max(0, (at - started) * 1000), "status": "cancelled"})
        self.pending.clear()


def timestamp(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def build_trace(call_id, phone, started, history, usage, *, ended=None, outcome="faq-only", playback_cuts=(), source="browser"):
    if source not in ("browser", "sip"):
        raise ValueError("Unsupported call source")
    turns, handoffs = [], []
    current_agent = "FrontDeskAgent"
    for item in history.items:
        if item.type == "agent_handoff":
            if item.old_agent_id:
                handoffs.append({"id": item.id, "at": timestamp(item.created_at),
                                 "from_agent": item.old_agent_id, "to_agent": item.new_agent_id})
            current_agent = item.new_agent_id
        if item.type != "message" or item.role not in ("user", "assistant"):
            continue
        turn = {"id": item.id, "at": timestamp(item.created_at), "speaker": item.role,
                "text": item.text_content or "", "agent": current_agent, "interrupted": item.interrupted}
        for metric_key, target in (("transcription_delay", "stt_latency_ms"), ("llm_node_ttft", "llm_ttft_ms"),
                                   ("tts_node_ttfb", "tts_first_audio_ms")):
            value = item.metrics.get(metric_key)
            turn[target] = value * 1000 if value is not None and value >= 0 else None
        turns.append(turn)
    counts = {"llm_input_tokens": 0, "llm_output_tokens": 0, "tts_characters": 0, "stt_audio_seconds": 0.0}
    for model in usage.model_usage:
        if model.type == "llm_usage":
            counts["llm_input_tokens"] += model.input_tokens
            counts["llm_output_tokens"] += model.output_tokens
        elif model.type == "tts_usage":
            counts["tts_characters"] += model.characters_count
        elif model.type == "stt_usage":
            counts["stt_audio_seconds"] += model.audio_duration
    metrics = []
    messages = [i for i in history.items if i.type == "message"]
    first_audio = next((i for i in messages if i.role == "assistant" and i.metrics.get("started_speaking_at") is not None), None)
    if first_audio and first_audio.metrics["started_speaking_at"] >= started:
        at = first_audio.metrics["started_speaking_at"]
        metrics.append({"id": "greeting", "at": timestamp(at), "name": "greeting_latency_ms",
                        "value": (at - started) * 1000, "turn_id": first_audio.id})
    for cut_at, turn_id in playback_cuts:
        assistant = next((i for i in messages if i.id == turn_id and i.role == "assistant" and i.interrupted), None)
        if assistant is None or "started_speaking_at" not in assistant.metrics:
            continue
        # A hangup/programmatic stop has no overlapping measured caller onset; never label it barge-in.
        onsets = [i.metrics["started_speaking_at"] for i in messages if i.role == "user"
                  and i.metrics.get("started_speaking_at") is not None
                  and assistant.metrics["started_speaking_at"] <= i.metrics["started_speaking_at"] <= cut_at]
        if onsets:
            metrics.append({"id": "cut-" + turn_id, "at": timestamp(cut_at), "name": "interruption_stop_ms",
                            "value": (cut_at - max(onsets)) * 1000, "turn_id": turn_id, "method": "audio_sink_playout"})
    return {"id": call_id, "revision": 2 if ended else 1, "source": source, "caller_phone": phone,
            "started_at": timestamp(started), "ended_at": timestamp(ended) if ended else None,
            "outcome": outcome if ended else None, "turns": turns, "tool_calls": [], "handoffs": handoffs,
            "metrics": metrics, "usage": counts, "estimated_cost_usd": None}
