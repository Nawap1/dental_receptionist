"""Browser and SIP voice worker with guarded scheduling and deterministic escalation."""
import asyncio
import json
import logging
import os
from pathlib import Path
import time
from uuid import uuid4

import httpx
import yaml
from dotenv import load_dotenv
from livekit.agents import AgentServer, AgentSession, JobContext, cli, room_io
from livekit.agents.metrics.usage import AgentSessionUsage
from livekit.plugins import azure, openai, silero
from livekit.plugins.turn_detector.english import EnglishModel

from call_trace import ToolRecorder, build_trace, estimate_cost
from clinic_agents import CallState, FrontDeskAgent
from telephony import PHONE, caller_identity, hangup_call, transfer_call

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
CLINIC = yaml.safe_load(Path(os.getenv("CLINIC_CONFIG") or ROOT / "clinic.yaml").read_text())
log = logging.getLogger("clinicline")
SPEECH_COST_RATES = {
    "tts_per_million": float(os.getenv("AZURE_TTS_USD_PER_MILLION_CHARACTERS", "0")),
    "stt_per_hour": float(os.getenv("AZURE_STT_USD_PER_HOUR", "0")),
}
estimate_cost(AgentSessionUsage(model_usage=[]), **SPEECH_COST_RATES)  # Reject invalid rates before accepting calls.
ONCALL_NUMBER = os.getenv("ONCALL_NUMBER", "")
if ONCALL_NUMBER and not PHONE.fullmatch(ONCALL_NUMBER):
    raise ValueError("ONCALL_NUMBER must be an E.164 phone number or empty")


def prewarm(proc):
    proc.userdata["vad"] = silero.VAD.load(min_silence_duration=0.2)


server = AgentServer(setup_fnc=prewarm, num_idle_processes=1, initialize_process_timeout=60,
                     shutdown_process_timeout=120, log_level="INFO")


@server.rtc_session(agent_name="clinicline")
async def entrypoint(ctx: JobContext):
    started = time.time()
    await ctx.connect()
    participant = await ctx.wait_for_participant()
    try:
        source, phone = caller_identity(participant)
    except ValueError:
        if not await hangup_call(ctx, participant.identity):
            log.error("Could not disconnect rejected caller")
        ctx.shutdown(reason="Valid caller phone required")
        return
    call_id = str(uuid4())
    session = AgentSession(
        # Browser microphone clients must enable echo cancellation; accept immediate barge-in.
        aec_warmup_duration=0,
        vad=ctx.proc.userdata["vad"],
        stt=azure.STT(speech_key=os.environ["AZURE_SPEECH_KEY"], speech_region=os.environ["AZURE_SPEECH_REGION"],
                      language="en-US", segmentation_silence_timeout_ms=300),
        tts=azure.TTS(speech_key=os.environ["AZURE_SPEECH_KEY"], speech_region=os.environ["AZURE_SPEECH_REGION"],
                      voice=os.getenv("AZURE_SPEECH_VOICE", "en-US-JennyNeural")),
        llm=openai.LLM(model=os.getenv("OPENAI_MODEL", "gpt-5.6-luna"), api_key=os.environ["OPENAI_API_KEY"],
                       store=False, reasoning_effort="none", max_completion_tokens=300, parallel_tool_calls=False),
        turn_handling={"turn_detection": EnglishModel(), "endpointing": {"min_delay": 0.2, "max_delay": 2},
                       "interruption": {"mode": "vad", "enabled": True, "min_duration": 0.05,
                                        "resume_false_interruption": False}},
    )
    client = httpx.AsyncClient(base_url=os.getenv("API_URL", "http://127.0.0.1:8000"), timeout=20,
                               headers={"Authorization": "Bearer " + os.environ["API_TOKEN"]})
    state = CallState(client, phone, CLINIC, source=source)
    if source == "sip" and ONCALL_NUMBER:
        state.transfer = lambda: transfer_call(state, ctx, participant.identity, ONCALL_NUMBER)
    tool_recorder = ToolRecorder()
    session.on("tool_execution_updated", tool_recorder)
    failed = False
    playback_cuts = []
    playout_ends = {}

    def playback_progressed(event):
        if speech := session.current_speech:
            playout_ends[speech.id] = event.started_at + event.duration

    def playback_finished(event):
        if event.interrupted and (speech := session.current_speech):
            # Segment finalization can follow a pause much later. Use the sink's measured played run.
            if (ended_at := playout_ends.get(speech.id)) is not None:
                playback_cuts.append((ended_at, speech))

    @session.on("close")
    def on_close(event):
        nonlocal failed
        failed = event.error is not None
        ctx.shutdown(reason="Agent session closed")

    async def persist(data):
        for attempt in range(3):
            try:
                response = await client.post("/api/traces", json=data)
                response.raise_for_status()
                return
            except httpx.HTTPError:
                if attempt < 2:
                    await asyncio.sleep(0.5 * (attempt + 1))
        # Keep unsent caller data private; never turn a failed write into delivery proof.
        folder = ROOT / ".data" / "unsent-traces"
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        with os.fdopen(os.open(folder / f"{call_id}.json", os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600), "w") as f:
            json.dump(data, f)
        raise RuntimeError("Trace delivery failed; private recovery snapshot saved")

    async def finish():
        nonlocal failed
        try:
            await session.aclose()
            if state.transfer_task is not None:
                await state.transfer_task
            if source == "sip" and state.outcome != "transferred":
                if not await hangup_call(ctx, participant.identity):
                    failed = True
                    log.error("Could not confirm SIP caller disconnect")
            has_user = any(i.type == "message" and i.role == "user" for i in session.history.items)
            outcome = "failed" if failed else (state.outcome or ("faq-only" if has_user else "abandoned"))
            usage = AgentSessionUsage(model_usage=session.usage.model_usage + state.classifier_usage)
            trace = build_trace(call_id, phone, started, session.history, usage,
                                ended=time.time(), outcome=outcome, source=source,
                                playback_cuts=[(at, item.id) for at, speech in playback_cuts
                                               for item in speech.chat_items if item.type == "message" and item.role == "assistant"])
            trace["tool_calls"] = sorted(state.tool_calls + tool_recorder.records, key=lambda record: record["at"])
            trace["estimated_cost_usd"] = None if failed else estimate_cost(usage, **SPEECH_COST_RATES)
            await persist(trace)
        finally:
            if state.classifier:
                await state.classifier.close()
            await client.aclose()

    ctx.add_shutdown_callback(finish)
    await persist(build_trace(call_id, phone, started, session.history, session.usage, source=source))
    await session.start(FrontDeskAgent(state), room=ctx.room,
                        room_options=room_io.RoomOptions(participant_identity=participant.identity))
    session.output.audio.on("playback_finished", playback_finished)
    session.output.audio.on("playback_progressed", playback_progressed)


if __name__ == "__main__":
    import sys
    if "download-files" not in sys.argv:
        required = ("API_TOKEN", "AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION", "OPENAI_API_KEY",
                    "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")
        missing = [key for key in required if not os.getenv(key)]
        if missing:
            raise SystemExit("Missing required configuration: " + ", ".join(missing))
    cli.run_app(server)
