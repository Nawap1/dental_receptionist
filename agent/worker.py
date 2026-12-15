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
from livekit.agents import AgentServer, JobContext, cli, room_io
from livekit.agents.metrics.usage import AgentSessionUsage

from call_trace import ToolRecorder, build_trace, estimate_cost
from clinic_agents import CallState, FrontDeskAgent
from telephony import PHONE, caller_identity, hangup_call, transfer_call

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
DEMO_MODE = os.getenv("DEMO_MODE", "").lower() in ("1", "true", "yes", "on")
if DEMO_MODE:
    import demo as providers
else:
    import providers
CLINIC = yaml.safe_load(Path(os.getenv("CLINIC_CONFIG") or ROOT / "clinic.yaml").read_text())
UNSENT = ROOT / ".data" / "unsent-traces"
RETRY_SECONDS = 0.5
log = logging.getLogger("clinicline")
SPEECH_COST_RATES = {
    "tts_per_million": float(os.getenv("AZURE_TTS_USD_PER_MILLION_CHARACTERS", "0")),
    "stt_per_hour": float(os.getenv("AZURE_STT_USD_PER_HOUR", "0")),
}
estimate_cost(AgentSessionUsage(model_usage=[]), **SPEECH_COST_RATES)  # Reject invalid rates before accepting calls.
ONCALL_NUMBER = "" if DEMO_MODE else os.getenv("ONCALL_NUMBER", "")
if ONCALL_NUMBER and not PHONE.fullmatch(ONCALL_NUMBER):
    raise ValueError("ONCALL_NUMBER must be an E.164 phone number or empty")

server = AgentServer(setup_fnc=providers.prewarm, num_idle_processes=1, initialize_process_timeout=60,
                     shutdown_process_timeout=120, log_level="INFO")


async def deliver(client, trace):
    """Save a trace, or keep it privately on disk. Never raises: a storage outage must not cost the caller the call."""
    path = UNSENT / f"{trace['id']}.json"
    for attempt in range(3):
        try:
            (await client.post("/api/traces", json=trace)).raise_for_status()
            path.unlink(missing_ok=True)
            return True
        except httpx.HTTPError:
            if attempt < 2:
                await asyncio.sleep(RETRY_SECONDS * (attempt + 1))
    # Keep unsent caller data private; never turn a failed write into delivery proof.
    UNSENT.mkdir(parents=True, exist_ok=True, mode=0o700)
    with os.fdopen(os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600), "w") as f:
        json.dump(trace, f)
    log.error("Trace delivery failed; private recovery snapshot saved")
    return False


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
    session = providers.new_session(ctx.proc)
    client = httpx.AsyncClient(base_url=os.getenv("API_URL", "http://127.0.0.1:8000"), timeout=20,
                               headers={"Authorization": "Bearer " + os.environ["API_TOKEN"]})
    state = CallState(client, phone, CLINIC, source=source)
    if DEMO_MODE:
        state.extract = providers.extract  # Keyword routing instead of a paid classifier.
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
        failed = failed or event.error is not None
        ctx.shutdown(reason="Agent session closed")

    def snapshot(**final):
        usage = AgentSessionUsage(model_usage=session.usage.model_usage + state.classifier_usage)
        trace = build_trace(call_id, phone, started, session.history, usage, source=source, **final)
        if final and not failed:
            trace["estimated_cost_usd"] = 0.0 if DEMO_MODE else estimate_cost(usage, **SPEECH_COST_RATES)
        return {**trace, "origin": "simulated" if DEMO_MODE else "live"}

    async def finish():
        nonlocal failed
        try:
            await first_save  # Keep revisions in order.
            try:
                await session.aclose()
            except Exception:
                failed = True
                log.exception("Session did not close cleanly")
            if state.transfer_task is not None:
                await asyncio.gather(state.transfer_task, return_exceptions=True)
            if source == "sip" and state.outcome != "transferred":
                if not await hangup_call(ctx, participant.identity):
                    failed = True
                    log.error("Could not confirm SIP caller disconnect")
            has_user = any(i.type == "message" and i.role == "user" for i in session.history.items)
            tool_recorder.close(time.time())
            # A saved booking or callback stays the outcome even if the line later fails.
            trace = snapshot(ended=time.time(), outcome=state.outcome or ("failed" if failed else "faq-only" if has_user else "abandoned"),
                             playback_cuts=[(at, item.id) for at, speech in playback_cuts
                                            for item in speech.chat_items if item.type == "message" and item.role == "assistant"])
            trace["tool_calls"] = sorted(state.tool_calls + tool_recorder.records, key=lambda record: record["at"])
            await deliver(client, trace)
        finally:
            if state.classifier:
                await state.classifier.close()
            await client.aclose()

    # Saved in the background so a slow trace store never delays the greeting.
    first_save = asyncio.create_task(deliver(client, snapshot()))
    ctx.add_shutdown_callback(finish)
    try:
        await session.start(FrontDeskAgent(state), room=ctx.room,
                            room_options=room_io.RoomOptions(participant_identity=participant.identity))
    except Exception:
        failed = True
        log.exception("Session could not start")
        ctx.shutdown(reason="Agent session could not start")  # Hang up instead of leaving the caller in silence.
        return
    session.output.audio.on("playback_finished", playback_finished)
    session.output.audio.on("playback_progressed", playback_progressed)


if __name__ == "__main__":
    import sys
    if "download-files" not in sys.argv:
        missing = [key for key in ("API_TOKEN", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET", *providers.REQUIRED) if not os.getenv(key)]
        if missing:
            raise SystemExit("Missing required configuration: " + ", ".join(missing))
        if DEMO_MODE:
            asyncio.run(providers.prepare())
    cli.run_app(server)
