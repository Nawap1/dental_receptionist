"""Regressions found auditing the worker: state that outlived a request, silent handoffs, lost traces."""
import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
import yaml
from livekit.agents import StopResponse
from livekit.agents.llm import ChatMessage

from clinic_agents import BookingAgent, CallState, EscalationAgent, FrontDeskAgent
from fakes import Session, attach
from smoke_call import ROOT

CLINIC = yaml.safe_load((ROOT / "clinic.yaml").read_text())
ONE, TWO = "2030-01-03T13:00:00+05:45", "2030-01-03T13:30:00+05:45"


def scenario(respond, body):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond), base_url="http://test") as client:
            state = CallState(client, "+15555550101", CLINIC)
            state.name = "Demo Patient"
            state.slots = [{"start": ONE}, {"start": TWO}]
            await body(state, Session())
    asyncio.run(run())


def test_rejected_booking_does_not_block_the_next_slot():
    sent = []

    def respond(request):
        sent.append(json.loads(request.content))
        if sent[-1]["start"] == ONE:
            return httpx.Response(409, json={"detail": "That slot is no longer available"})
        return httpx.Response(200, json={"id": "event", **sent[-1]})

    async def body(state, session):
        agent = attach(BookingAgent, state, session)
        taken = await agent.book(ONE, "Cleaning")
        assert taken["ok"] is False and "identical" not in taken["instruction"]
        assert ONE not in [s["start"] for s in state.slots]  # Never re-offer the slot that was just refused.
        await agent.book(TWO, "Cleaning")
        assert state.outcome == "booked" and [b["start"] for b in sent] == [ONE, TWO]
        assert sent[0]["request_id"] != sent[1]["request_id"]
    scenario(respond, body)


def test_second_booking_in_one_call_gets_its_own_request():
    sent = []

    def respond(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "event", **sent[-1]})

    async def body(state, session):
        await attach(BookingAgent, state, session).book(ONE, "Cleaning")
        state.slots = [{"start": TWO}]
        await attach(BookingAgent, state, session).book(TWO, "Check-up for my son")
        assert [b["start"] for b in sent] == [ONE, TWO]
        assert sent[0]["request_id"] != sent[1]["request_id"]
    scenario(respond, body)


def test_retry_after_unknown_result_keeps_identity_even_if_the_wording_or_slots_change():
    sent = []

    def respond(request):
        sent.append(json.loads(request.content))
        if len(sent) == 1:
            raise httpx.ReadTimeout("no answer")
        return httpx.Response(200, json={"id": "event", **sent[-1]})

    async def body(state, session):
        agent = attach(BookingAgent, state, session)
        assert (await agent.book(ONE, "Cleaning"))["ok"] is False
        state.slots = []  # A committed slot disappears from a refreshed availability list.
        await agent.book(ONE, "a cleaning")
        assert sent[0] == sent[1] and state.outcome == "booked"
    scenario(respond, body)


@pytest.mark.parametrize("committed", [False, True])
def test_choosing_another_slot_after_an_unknown_result_checks_the_calendar_first(committed):
    booked, searched = [], []

    def respond(request):
        data = json.loads(request.content)
        if request.url.path.endswith("/search"):
            searched.append(data)
            from uuid import UUID
            return httpx.Response(200, json=[{"id": UUID(booked[0]["request_id"]).hex, "start": ONE}] if committed else [])
        booked.append(data)
        return httpx.Response(503, json={"detail": "Google request failed"}) if len(booked) == 1 else httpx.Response(200, json=data)

    async def body(state, session):
        agent = attach(BookingAgent, state, session)
        await agent.book(ONE, "Cleaning")
        result = await agent.book(TWO, "Cleaning")
        assert len(searched) == 1 and searched[0]["date"] == "2030-01-03"
        if committed:  # The first one exists, so a second would double-book this caller.
            assert len(booked) == 1 and result["ok"] is False and "reschedule" in result["instruction"]
            assert state.outcome == "booked" and state.appointments[-1]["start"] == ONE
        else:
            assert [b["start"] for b in booked] == [ONE, TWO] and state.outcome == "booked"
    scenario(respond, body)


def test_finished_scheduling_returns_to_frontdesk_without_waiting_for_the_model():
    async def body(state, session):
        agent = attach(BookingAgent, state, session)
        assert await agent.book(ONE, "Cleaning") is None  # No tool reply, so no second spoken confirmation.
        assert session.current_agent.id == "FrontDeskAgent"
        desk = attach(FrontDeskAgent, state, session)
        state.greeted = True
        await desk.on_enter()
        assert session.spoken == ["Your appointment is booked for Thursday, January 03 at 01:00 PM, Nepal time. The reminder is on the clinic calendar. Is there anything else I can help with?"]
        state.appointments = [{"id": "owned"}]
        agent = attach(BookingAgent, state, session)
        await agent.modify("cancel", "owned")
        assert session.current_agent.id == "FrontDeskAgent" and "cancelled" in state.notice
    scenario(lambda request: httpx.Response(200, json={"id": "event"}), body)


def test_abandoned_scheduling_is_not_met_with_silence():
    async def body(state, session):
        state.greeted = True
        desk = await attach(BookingAgent, state, session).frontdesk()
        assert desk.id == "FrontDeskAgent"
        await attach(FrontDeskAgent, state, session).on_enter()
        assert len(session.spoken) == 1 and session.spoken[0].endswith("?")
    scenario(lambda request: httpx.Response(200, json=[]), body)


def test_slow_patient_lookup_never_talks_over_the_next_agent():
    async def body(state, session):
        desk = attach(FrontDeskAgent, state, session)
        calls = 0

        async def slow(*args):
            nonlocal calls
            calls += 1
            if calls == 1:
                await asyncio.sleep(5)  # Cancelled by the 600 ms greeting budget.
            session.current_agent = object()  # The caller was escalated while the lookup ran.
            return {"ok": True, "data": {"name": "Demo Patient"}}
        state.request = slow
        await desk.on_enter()
        assert len(session.spoken) == 1 and state.name == "Demo Patient"
    scenario(lambda request: httpx.Response(200), body)


def test_failed_appointment_lookup_is_not_reported_as_no_appointments():
    async def body(state, session):
        agent = attach(BookingAgent, state, session)
        seen = []

        async def update(text):
            seen.append(text)
        agent.update_instructions = update
        await agent.on_enter()
        assert "could not be loaded" in seen[0] and "[]" not in seen[0]
    scenario(lambda request: httpx.Response(503, json={"detail": "down"}), body)


def test_goodbye_ends_the_call_without_another_generated_line():
    async def body(state, session):
        assert await attach(FrontDeskAgent, state, session).finish_call() is None
        assert session.closed and session.spoken == ["Thank you for calling. Goodbye!"]
    scenario(lambda request: httpx.Response(200), body)


def test_each_clinical_request_records_its_own_callback():
    saved = []

    def respond(request):
        saved.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "callback"})

    async def body(state, session):
        async def callback(*_):
            return {"intent": "callback", "name": ""}
        state.extract = callback
        for reason in ("I have a toothache", "My gums are bleeding"):
            desk = attach(FrontDeskAgent, state, session)
            with pytest.raises(StopResponse):
                await desk.on_user_turn_completed(None, ChatMessage(role="user", content=[reason]))
            with pytest.raises(StopResponse):
                await attach(EscalationAgent, state, session).on_user_turn_completed(
                    None, ChatMessage(role="user", content=["Please call me back"]))
        assert [c["reason"] for c in saved] == ["I have a toothache", "My gums are bleeding"]
        assert saved[0]["request_id"] != saved[1]["request_id"]
    scenario(respond, body)


def test_sip_caller_id_without_a_plus_is_accepted_but_browser_input_is_not_guessed():
    from livekit import rtc
    from telephony import caller_identity
    sip = SimpleNamespace(kind=rtc.ParticipantKind.PARTICIPANT_KIND_SIP, attributes={"sip.phoneNumber": "15555550101"})
    assert caller_identity(sip) == ("sip", "+15555550101")
    for number in ("5555550101", "anonymous", ""):  # National numbers are ambiguous.
        sip.attributes["sip.phoneNumber"] = number
        with pytest.raises(ValueError):
            caller_identity(sip)
    browser = SimpleNamespace(kind=rtc.ParticipantKind.PARTICIPANT_KIND_STANDARD, attributes={"clinicline.phone": "15555550101"})
    with pytest.raises(ValueError):
        caller_identity(browser)
