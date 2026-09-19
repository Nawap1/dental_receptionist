from uuid import uuid4

from fastapi.testclient import TestClient

from config import Settings
from main import create_app


def test_trace_survives_restart_with_transcript_tools_metrics_and_retry(tmp_path):
    settings = Settings(api_token="trace-test")
    settings.traces_path = str(tmp_path / "traces.db")
    call_id = str(uuid4())
    trace = {"id": call_id, "revision": 1, "source": "browser", "caller_phone": "+15555550101",
             "started_at": "2026-09-17T12:00:00Z", "ended_at": "2026-09-17T12:00:05Z",
             "outcome": "faq-only", "estimated_cost_usd": 0.001,
             "usage": {"llm_input_tokens": 100, "llm_output_tokens": 20, "tts_characters": 42},
             "turns": [{"id": "turn-1", "speaker": "user", "text": "What are your hours?",
                        "at": "2026-09-17T12:00:01Z", "stt_latency_ms": 240},
                       {"id": "turn-2", "speaker": "assistant", "text": "We open at nine.",
                        "at": "2026-09-17T12:00:02Z", "llm_ttft_ms": 150, "tts_first_audio_ms": 90}],
             "tool_calls": [{"id": "tool-1", "name": "lookup_patient", "args": {"phone": "+15555550101"},
                             "at": "2026-09-17T12:00:00Z", "duration_ms": 30, "status": "ok"}],
             "handoffs": [{"id": "handoff-1", "from_agent": "FrontDeskAgent", "to_agent": "BookingAgent",
                           "at": "2026-09-17T12:00:03Z"}],
             "metrics": [{"id": "metric-1", "name": "interruption_stop_ms", "value": 120,
                          "at": "2026-09-17T12:00:02Z", "turn_id": "turn-2"}]}
    headers = {"Authorization": "Bearer trace-test"}
    with TestClient(create_app(settings, object()), headers=headers) as client:
        saved = client.post("/api/traces", json=trace)
        assert saved.status_code == 200, saved.text
        assert client.post("/api/traces", json=trace).status_code == 200
        conflicting = dict(trace, outcome="callback")
        assert client.post("/api/traces", json=conflicting).status_code == 409
    with TestClient(create_app(settings, object()), headers=headers) as client:
        detail = client.get(f"/api/traces/{call_id}").json()
        assert detail["turns"][0]["text"] == "What are your hours?"
        assert detail["turns"][1]["stt_latency_ms"] is None
        assert detail["tool_calls"][0]["duration_ms"] == 30
        assert detail["handoffs"][0]["to_agent"] == "BookingAgent"
        assert detail["metrics"][0]["value"] == 120
        assert detail["usage"]["llm_output_tokens"] == 20
        rows = client.get("/api/traces").json()
        assert len(rows) == 1 and rows[0]["duration_seconds"] == 5
        assert client.get("/api/traces", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert client.get(f"/api/traces/{uuid4()}").status_code == 404
        assert client.post("/api/traces", json=dict(trace, ended_at="2026-09-16T12:00:00Z")).status_code == 422
        assert client.post("/api/traces", json=dict(trace, turns=[trace["turns"][0]] * 2)).status_code == 422


def test_trace_active_revision_can_finish_but_not_regress(tmp_path):
    settings = Settings(api_token="trace-test")
    settings.traces_path = str(tmp_path / "traces.db")
    trace = {"id": str(uuid4()), "revision": 1, "source": "sip", "caller_phone": "+15555550101",
             "started_at": "2026-09-17T12:00:00Z"}
    with TestClient(create_app(settings, object()), headers={"Authorization": "Bearer trace-test"}) as client:
        assert client.post("/api/traces", json=trace).status_code == 200
        completed = dict(trace, revision=2, ended_at="2026-09-17T12:00:05Z", outcome="callback")
        assert client.post("/api/traces", json=completed).status_code == 200
        assert client.post("/api/traces", json=trace).status_code == 409
        assert client.post("/api/traces", json=dict(completed, revision=3, outcome="booked")).status_code == 409
