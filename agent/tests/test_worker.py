"""The entrypoint must answer the caller and save a final trace even when things around it fail."""
import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from livekit import api, rtc
from livekit.agents.llm import ChatContext
from livekit.agents.metrics.usage import AgentSessionUsage


class FakeSession:
    def __init__(self, *, start_error=None, close_error=None):
        self.history, self.usage = ChatContext(), AgentSessionUsage(model_usage=[])
        self.start_error, self.close_error, self.started = start_error, close_error, False
        self.current_speech, self.handlers = None, {}
        self.output = SimpleNamespace(audio=SimpleNamespace(on=lambda *_: None))

    def on(self, name, handler=None):
        if handler:
            self.handlers[name] = handler
            return handler
        return lambda function: self.handlers.setdefault(name, function)

    async def start(self, agent, **_):
        self.state = agent.state
        if self.start_error:
            raise self.start_error
        self.started = True

    async def aclose(self):
        if self.close_error:
            raise self.close_error


def run_call(monkeypatch, tmp_path, session, *, api_down=0, kind="SIP", during=None):
    import worker
    saved, requests, removed, shutdowns, callbacks = [], [], [], [], []

    def respond(request):
        requests.append(json.loads(request.content))
        if len(requests) <= api_down:
            return httpx.Response(503)
        saved.append(requests[-1])
        return httpx.Response(200, json={})
    real_client = httpx.AsyncClient
    monkeypatch.setattr(worker.httpx, "AsyncClient", lambda **kw: real_client(transport=httpx.MockTransport(respond), base_url="http://test"))
    monkeypatch.setattr(worker.providers, "new_session", lambda proc: session)
    monkeypatch.setattr(worker, "UNSENT", tmp_path)
    monkeypatch.setattr(worker, "RETRY_SECONDS", 0)
    monkeypatch.setenv("API_TOKEN", "unit-test")

    async def remove(request):
        removed.append(request.identity)

    async def connect():
        pass

    async def participant():
        value = getattr(rtc.ParticipantKind, "PARTICIPANT_KIND_" + kind)
        return SimpleNamespace(kind=value, identity="caller", attributes={
            "sip.phoneNumber": "+15555550101", "clinicline.phone": "+15555550199"})
    ctx = SimpleNamespace(connect=connect, wait_for_participant=participant, shutdown=lambda reason="": shutdowns.append(reason),
                          room=SimpleNamespace(name="room"), proc=SimpleNamespace(userdata={}), add_shutdown_callback=callbacks.append,
                          api=SimpleNamespace(room=SimpleNamespace(remove_participant=remove)))

    async def run():
        await worker.entrypoint(ctx)
        if during:
            await during(session)
        for callback in callbacks:
            await callback()
    asyncio.run(run())
    return SimpleNamespace(saved=saved, removed=removed, shutdowns=shutdowns, unsent=list(tmp_path.iterdir()))


def test_trace_api_outage_at_pickup_still_answers_and_delivers_the_final_trace(monkeypatch, tmp_path):
    session = FakeSession()
    call = run_call(monkeypatch, tmp_path, session, api_down=3)
    assert session.started
    assert [t["revision"] for t in call.saved] == [2] and call.saved[0]["source"] == "sip"
    assert call.removed == ["caller"] and not call.unsent  # The stale recovery copy is gone once delivered.


def test_undeliverable_trace_is_kept_privately(monkeypatch, tmp_path):
    call = run_call(monkeypatch, tmp_path, FakeSession(), api_down=99)
    assert len(call.unsent) == 1 and call.unsent[0].stat().st_mode & 0o777 == 0o600
    assert json.loads(call.unsent[0].read_text())["ended_at"]


def test_session_start_failure_ends_the_call_as_failed(monkeypatch, tmp_path):
    call = run_call(monkeypatch, tmp_path, FakeSession(start_error=RuntimeError("speech provider rejected the key")))
    assert call.shutdowns and call.saved[-1]["outcome"] == "failed" and call.removed == ["caller"]


def test_teardown_errors_never_lose_a_booked_outcome(monkeypatch, tmp_path):
    async def during(session):
        session.state.outcome = "booked"

        async def explode():
            raise ValueError("unexpected REFER response")
        session.state.transfer_task = asyncio.create_task(explode())
    call = run_call(monkeypatch, tmp_path, FakeSession(close_error=RuntimeError("stream already closed")), during=during)
    assert call.saved[-1]["outcome"] == "booked" and call.saved[-1]["ended_at"]
    assert call.saved[-1]["estimated_cost_usd"] is None


def test_final_trace_bills_classifier_usage_and_is_marked_live(monkeypatch, tmp_path):
    from livekit.agents.metrics.usage import LLMModelUsage

    async def during(session):
        session.state.classifier_usage.append(LLMModelUsage(provider="openai", model="gpt-5.6-luna", input_tokens=1000, output_tokens=100))
    trace = run_call(monkeypatch, tmp_path, FakeSession(), during=during).saved[-1]
    assert trace["usage"]["llm_input_tokens"] == 1000 and round(trace["estimated_cost_usd"], 6) == 0.00032
    assert trace["origin"] == "live"


def test_tool_cut_off_by_hangup_is_recorded_as_cancelled():
    from call_trace import ToolRecorder
    from livekit.agents.llm import FunctionCall
    from livekit.agents.voice.events import ToolCallStarted, ToolExecutionUpdatedEvent
    recorder = ToolRecorder()
    recorder(ToolExecutionUpdatedEvent(created_at=101, update=ToolCallStarted(
        function_call=FunctionCall(call_id="call-1", name="book", arguments="{}"))))
    recorder.close(at=103)
    assert [(r["name"], r["status"], r["duration_ms"]) for r in recorder.records] == [("agent.book", "cancelled", 2000)]


@pytest.mark.parametrize("kind,source,phone", [("SIP", "sip", "+15555550101"), ("STANDARD", "browser", "+15555550199")])
def test_source_and_caller_reach_every_snapshot(monkeypatch, tmp_path, kind, source, phone):
    call = run_call(monkeypatch, tmp_path, FakeSession(), kind=kind)
    assert {(t["source"], t["caller_phone"]) for t in call.saved} == {(source, phone)} and len(call.saved) == 2
    assert call.removed == (["caller"] if source == "sip" else [])
