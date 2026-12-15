"""Whole conversations through a real LiveKit AgentSession in text mode, with the scripted $0 model."""
import asyncio
from datetime import date
import json
from uuid import UUID

import httpx
from livekit.agents import AgentSession, StopResponse
from livekit.agents.llm import ChatContext, ChatMessage
import numpy as np
import pytest
import yaml

import demo
from clinic_agents import CallState, FrontDeskAgent
from smoke_call import ROOT

CLINIC = yaml.safe_load((ROOT / "clinic.yaml").read_text())
SLOTS = [f"2030-01-03T{t}:00+05:45" for t in ("13:00", "13:30", "14:00", "14:30")]


class Backend:
    """The API contract, reduced to what the agent depends on."""
    def __init__(self, refuse=(), fail=()):
        self.booked, self.callbacks, self.refuse, self.fail = {}, [], set(refuse), list(fail)

    def __call__(self, request):
        body, path = json.loads(request.content), request.url.path
        if path == "/api/patients/lookup":
            return httpx.Response(200, json={"name": "Maya Thornton", "phone": body["phone"]})
        if path == "/api/appointments/search":
            return httpx.Response(200, json=list(self.booked.values()))
        if path == "/api/availability":
            free = [s for s in SLOTS if s not in self.booked] if body["date"] == "2030-01-03" else []
            return httpx.Response(200, json={"slots": [{"start": s, "end": s} for s in free]})
        if path == "/api/appointments":
            if self.fail:
                return httpx.Response(self.fail.pop(0), json={"detail": "down"})
            if body["start"] in self.refuse or body["start"] in self.booked:
                self.refuse.discard(body["start"])
                return httpx.Response(409, json={"detail": "That slot is no longer available"})
            self.booked[body["start"]] = {"id": UUID(body["request_id"]).hex, **body}
            return httpx.Response(200, json=self.booked[body["start"]])
        if path == "/api/callbacks":
            self.callbacks.append(body)
            return httpx.Response(200, json={"id": "callback"})
        return httpx.Response(404, json={})


def talk(backend, *lines):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(backend), base_url="http://test") as client:
            state = CallState(client, "+15555550121", CLINIC, source="sip")
            state.extract = demo.extract
            async with AgentSession(llm=demo.DemoLLM(CLINIC, today=lambda: date(2030, 1, 1))) as session:
                await session.start(FrontDeskAgent(state))
                for line in lines:
                    await asyncio.sleep(0.05)
                    # generate_reply bypasses on_user_turn_completed, so drive the same gate the audio path uses.
                    agent = session.current_agent
                    try:
                        await agent.on_user_turn_completed(ChatContext(), ChatMessage(role="user", content=[line]))
                    except StopResponse:
                        pass
                    else:
                        await asyncio.wait_for(session.run(user_input=line), 5)
                    await asyncio.sleep(0.1)
                heard = [(i.role, i.text_content) for i in session.history.items if i.type == "message"]
                return state, session.current_agent.id, heard, [i.new_agent_id for i in session.history.items if i.type == "agent_handoff"]
    return asyncio.run(run())


def test_booking_confirms_once_and_returns_to_frontdesk():
    backend = Backend()
    state, agent, heard, handoffs = talk(backend, "I'd like to book a cleaning on your next open afternoon.", "The first one, please.")
    assert list(backend.booked) == [SLOTS[0]] and state.outcome == "booked" and agent == "FrontDeskAgent"
    assert handoffs == ["FrontDeskAgent", "BookingAgent", "FrontDeskAgent"]
    assert sum("your appointment is booked" in text.lower() for role, text in heard if role == "assistant") == 1
    assert heard[-1][1].startswith("Your appointment is booked for Thursday, January 03 at 01:00 PM")


def test_refused_slot_then_another_then_a_second_booking_in_the_same_call():
    backend = Backend(refuse=[SLOTS[0]])
    state, agent, heard, _ = talk(
        backend, "I'd like to book a cleaning.", "The first one, please.", "Yes, look for another time.", "The second one.",
        "I also need to book an appointment for my son.", "The first one.")
    assert list(backend.booked) == [SLOTS[1], SLOTS[0]], heard
    assert agent == "FrontDeskAgent" and state.booking_body is None
    assert any("nothing is booked yet" in text for _, text in heard)


def test_dropped_booking_returns_with_a_question_not_silence():
    _, agent, heard, _ = talk(Backend(), "I'd like to book a cleaning.", "Never mind.")
    assert agent == "FrontDeskAgent" and heard[-1] == ("assistant", "You're back with reception. What else can I help with?")


def test_clinical_request_inside_booking_escalates_and_comes_back():
    backend = Backend()
    state, agent, heard, handoffs = talk(
        backend, "I'd like to book a cleaning.", "Actually my tooth has been hurting since yesterday.",
        "Yes, please ask the doctor to call me back.", "What are your hours?")
    assert handoffs == ["FrontDeskAgent", "BookingAgent", "EscalationAgent", "FrontDeskAgent"]
    assert backend.callbacks[0]["reason"].startswith("Actually my tooth") and not backend.booked
    assert state.outcome == "callback" and heard[-1][1] == CLINIC["faq"]["hours"] and agent == "FrontDeskAgent"


def tones(code, rate):
    """The same signal as api/demo/simulator.py, without importing the API package."""
    parts = []
    for key in code * 2:
        row = next(i for i, keys in enumerate(demo.KEYS) if key in keys)
        t = np.arange(int(rate * 0.1)) / rate
        parts += [7000 * (np.sin(2 * np.pi * demo.LOW[row] * t) + np.sin(2 * np.pi * demo.HIGH[demo.KEYS[row].index(key)] * t)),
                  np.zeros(int(rate * 0.05))]
    return np.concatenate(parts).astype(np.int16)


@pytest.mark.parametrize("rate", [8000, 16000, 48000])
def test_every_scripted_line_decodes_and_noise_does_not(rate):
    for code in demo.LINES:
        assert demo.decode_tones(tones(code, rate), rate) == code
    assert demo.decode_tones((np.random.default_rng(1).normal(0, 4000, rate)).astype(np.int16), rate) is None
    assert demo.decode_tones(tones("11", rate)[: rate // 4], rate) is None  # A cut-off line is unclear, never guessed.


def test_goodbye_says_farewell_once_and_closes_the_session():
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(Backend()), base_url="http://test") as client:
            state = CallState(client, "+15555550121", CLINIC, source="sip")
            session, closed = AgentSession(llm=demo.DemoLLM(CLINIC)), asyncio.Event()
            session.on("close", lambda event: closed.set())
            await session.start(FrontDeskAgent(state))
            await asyncio.sleep(0.1)
            session.generate_reply(user_input="That's all, thank you. Goodbye.")
            await asyncio.wait_for(closed.wait(), 5)
            return [i.text_content for i in session.history.items if i.type == "message" and i.role == "assistant"]
    heard = asyncio.run(run())
    assert heard[-1] == "Thank you for calling. Goodbye!" and sum("Goodbye" in text for text in heard) == 1
