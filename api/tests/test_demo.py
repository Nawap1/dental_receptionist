"""Demo mode: seeded records, honest origin labels, isolation from real storage, and the SIP/RTP call simulator."""
import asyncio
from datetime import datetime, timezone
import math
import re
import struct
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
import pytest

from config import Settings
from demo.simulator import SCRIPT, Simulator, decode_ulaw, encode_ulaw, line_audio
from demo.store import DemoStore, seed
from main import create_app
from services.clinic import Clinic
from traces import TraceStore

AUTH = {"Authorization": "Bearer test"}


def settings(tmp_path, **values):
    return Settings(api_token="test", service_account_file="/does/not/exist.json", sheet_id="real", calendar_id="real",
                    traces_path=str(tmp_path / "real/traces.db"), **values)


@pytest.fixture
def api(tmp_path):
    with TestClient(create_app(settings(tmp_path, demo_mode=True)), headers=AUTH) as client:
        yield client


def test_seed_fills_every_dashboard_page(api):
    assert api.get("/api/status").json() == {"mode": "demo", "simulator": False}
    appointments = api.get("/api/appointments", params={"days": 15}).json()
    assert len(appointments) >= 20
    assert len(api.get("/api/callbacks").json()) == 3
    calls = api.get("/api/traces").json()
    assert {c["origin"] for c in calls} == {"sample"} and {c["outcome"] for c in calls} == {"faq-only", "booked", "callback"}


def test_sample_booking_trace_matches_a_calendar_appointment(api):
    call = next(c for c in api.get("/api/traces").json() if c["outcome"] == "booked")
    trace = api.get(f"/api/traces/{call['id']}").json()
    booked = next(t for t in trace["tool_calls"] if t["name"] == "book" and t["status"] == "ok")
    starts = {datetime.fromisoformat(a["start"]) for a in api.get("/api/appointments", params={"days": 15, "phone": call["caller_phone"]}).json()}
    assert datetime.fromisoformat(booked["args"]["start"]) in starts


def test_sample_faq_trace_contains_a_real_interruption(api):
    call = next(c for c in api.get("/api/traces").json() if c["outcome"] == "faq-only")
    trace = api.get(f"/api/traces/{call['id']}").json()
    assert any(turn["interrupted"] for turn in trace["turns"])


def test_no_placeholder_or_real_identity_survives_in_sample_traces(api):
    for call in api.get("/api/traces").json():
        text = api.get(f"/api/traces/{call['id']}").text
        assert not re.search(r"\{(name|first|phone|day|date|today|slot|request_id)\}", text)
        assert all(number.startswith("+1555555") for number in re.findall(r"\+\d{11,15}", text))


@pytest.mark.parametrize("day", range(1, 8))
def test_seed_works_on_every_weekday_and_keeps_two_afternoon_slots(tmp_path, day):
    config = Settings().clinic
    now = datetime(2026, 11, day, 16, 45, tzinfo=ZoneInfo(config["timezone"]))  # Week of the US clock change.
    store, traces = DemoStore(), TraceStore(str(tmp_path / "t.db"))
    seed(config, store, traces, now)
    clinic = Clinic(config, store, now=lambda: now)
    for event in store.events.values():
        start = datetime.fromisoformat(event["start"]["dateTime"])
        assert start.strftime("%A").lower() in config["hours"]
    offered = [clinic.availability(now.date().replace(day=day + n), "afternoon")["slots"] for n in range(1, 8)]
    assert sum(bool(slots) for slots in offered) == 5 and all(len(slots) >= 2 for slots in offered if slots)
    traces.close()


def test_demo_never_touches_google_or_the_configured_trace_file(tmp_path):
    with TestClient(create_app(settings(tmp_path, demo_mode=True)), headers=AUTH) as client:
        assert client.get("/api/appointments").status_code == 200
    assert not (tmp_path / "real").exists()


def test_demo_records_reset_on_restart(tmp_path):
    for _ in range(2):
        with TestClient(create_app(settings(tmp_path, demo_mode=True)), headers=AUTH) as client:
            open_requests = [c for c in client.get("/api/callbacks").json() if c["status"] == "open"]
            assert len(open_requests) == 3
            assert client.patch(f"/api/callbacks/{open_requests[0]['id']}", json={"status": "done"}).status_code == 200


def trace_body(origin):
    return {"id": "11111111-1111-4111-8111-111111111111", "revision": 1, "source": "sip", "origin": origin,
            "caller_phone": "+15555550121", "started_at": "2026-10-01T10:00:00+00:00", "ended_at": None, "outcome": None,
            "estimated_cost_usd": None, "usage": {}, "turns": [], "tool_calls": [], "handoffs": [], "metrics": []}


@pytest.mark.parametrize("demo_mode,origin,status", [(True, "live", 409), (True, "simulated", 200),
                                                     (False, "live", 200), (False, "simulated", 409), (False, "sample", 409)])
def test_demo_and_live_traces_cannot_mix(tmp_path, demo_mode, origin, status):
    clinic = None if demo_mode else Clinic(Settings().clinic, DemoStore())
    with TestClient(create_app(settings(tmp_path, demo_mode=demo_mode), clinic), headers=AUTH) as client:
        assert client.post("/api/traces", json=trace_body(origin)).status_code == status


def test_demo_routes_do_not_exist_in_live_mode(tmp_path):
    with TestClient(create_app(settings(tmp_path, demo_mode=False), Clinic(Settings().clinic, DemoStore())), headers=AUTH) as client:
        assert client.get("/api/status").json() == {"mode": "live", "simulator": False}
        assert client.get("/api/demo/scenarios").status_code == 404
        assert client.post("/api/demo/calls", json={"scenario": "faq"}).status_code == 404


def test_simulated_call_explains_a_missing_sip_service(api):
    assert [s["id"] for s in api.get("/api/demo/scenarios").json()] == ["faq", "booking", "escalation"]
    response = api.post("/api/demo/calls", json={"scenario": "faq"})
    assert response.status_code == 503 and "docker compose up" in response.json()["detail"]
    assert api.post("/api/demo/calls", json={"scenario": "other"}).status_code == 422
    assert api.get("/api/demo/scenarios", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_ulaw_round_trip_is_close():
    for sample in (-30000, -4000, -120, 0, 120, 4000, 30000):
        assert math.isclose(decode_ulaw(encode_ulaw(sample)), sample, abs_tol=max(8, abs(sample) * 0.04))


class FakePhoneService(asyncio.DatagramProtocol):
    """Just enough SIP and RTP: answers, speaks a reply after each caller line, then hangs up."""
    def __init__(self, replies, refuse=False):
        self.replies, self.refuse, self.requests, self.heard = replies, refuse, [], 0

    def connection_made(self, transport):
        self.transport = transport

    def reply(self, status, request, address, body=""):
        lines = request.split("\r\n")
        kept = [line for line in lines if line.split(":")[0] in ("Via", "From", "Call-ID", "CSeq")]
        to = next(line for line in lines if line.startswith("To:")) + ";tag=fake"
        port = self.transport.get_extra_info("sockname")[1]
        self.transport.sendto("\r\n".join([f"SIP/2.0 {status}", *kept, to, f"Contact: <sip:agent@127.0.0.1:{port}>",
                                           f"Content-Length: {len(body)}", "", body]).encode(), address)

    def datagram_received(self, data, address):
        request = data.decode()
        self.requests.append(request)
        if request.startswith("INVITE") and len(self.requests) == 1:
            self.reply("100 Trying", request, address)
            if self.refuse:
                return self.reply("486 Busy Here", request, address)
            self.caller, self.invite = address, request
            self.task = asyncio.get_running_loop().create_task(self.answer())

    async def answer(self):
        loop, service = asyncio.get_running_loop(), self

        class Media(asyncio.DatagramProtocol):
            def datagram_received(self, data, address):
                service.heard += any(b != 0xFF for b in data[12:])
        media, _ = await loop.create_datagram_endpoint(Media, local_addr=("127.0.0.1", 0))
        caller_media = ("127.0.0.1", int(re.search(r"m=audio (\d+)", self.invite)[1]))
        self.reply("200 OK", self.invite, self.caller, f"v=0\r\nm=audio {media.get_extra_info('sockname')[1]} RTP/AVP 0\r\n")
        voice = line_audio("11")[0]
        for turn in range(self.replies):
            for n in range(80):  # 1.6 seconds of audio.
                media.sendto(struct.pack("!BBHII", 0x80, 0, n, n * 160, 1) + voice, caller_media)
                await asyncio.sleep(0.02)
            while self.heard < 20 * (turn + 1):  # Each caller line is four 100 ms tones.
                await asyncio.sleep(0.02)
            await asyncio.sleep(0.6)
        head = [line for line in self.invite.split("\r\n") if line.split(":")[0] == "Call-ID"][0]
        self.transport.sendto(f"BYE sip:caller SIP/2.0\r\n{head}\r\nCSeq: 1 BYE\r\nContent-Length: 0\r\n\r\n".encode(), self.caller)
        media.close()


def run_call(tmp_path, service, trace=True):
    async def run():
        loop = asyncio.get_running_loop()
        transport, _ = await loop.create_datagram_endpoint(lambda: service, local_addr=("127.0.0.1", 0))
        traces = TraceStore(str(tmp_path / "t.db"))
        simulator = Simulator(traces, "127.0.0.1", transport.get_extra_info("sockname")[1])
        call = simulator.start("faq")
        assert simulator.busy()
        if trace:
            from traces import Trace
            now = datetime.now(timezone.utc).isoformat()
            traces.save(Trace(**{**trace_body("simulated"), "caller_phone": call.script["caller"]["phone"], "started_at": now, "ended_at": now, "outcome": "faq-only"}))
        await simulator.task
        transport.close()
        traces.close()
        return call
    return asyncio.run(run())


def test_simulator_places_a_sip_call_speaks_every_line_and_finds_the_trace(tmp_path):
    lines = SCRIPT["scenarios"]["faq"]["lines"]
    service = FakePhoneService(replies=len(lines))
    call = run_call(tmp_path, service)
    assert call.error is None and call.state == "completed"
    assert call.trace_id == trace_body("simulated")["id"]
    assert [e["text"] for e in call.events if e["speaker"] == "Caller"] == [line["text"] for line in lines]
    assert service.requests[0].startswith(f"INVITE sip:{SCRIPT['called_number']}@") and "sip:+15555550122@" in service.requests[0]
    assert service.requests[1].startswith("ACK ")


def test_simulator_reports_a_refused_call(tmp_path):
    call = run_call(tmp_path, FakePhoneService(0, refuse=True), trace=False)
    assert call.state == "failed" and "Busy Here" in call.error
