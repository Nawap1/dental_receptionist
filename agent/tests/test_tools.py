import asyncio
import json

import httpx
import pytest
import yaml


def test_returning_patient_name_is_in_the_first_greeting():
    from clinic_agents import CallState, FrontDeskAgent
    from smoke_call import ROOT

    async def run():
        spoken = []
        class Session:
            def say(self, text):
                spoken.append(text)
                done = asyncio.get_running_loop().create_future()
                done.set_result(None)
                done.interrupted = False
                return done
        class AttachedFrontDesk(FrontDeskAgent):
            @property
            def session(self):
                return Session()
        async with httpx.AsyncClient(base_url="http://test", transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={"name": "Demo Patient"}))) as client:
            state = CallState(client, "+15555550101", yaml.safe_load((ROOT / "clinic.yaml").read_text()))
            await AttachedFrontDesk(state).on_enter()
            assert spoken[0].startswith("Welcome back, Demo.")
            assert len(spoken) == 1 and len(state.tool_calls) == 1
    asyncio.run(run())


def test_booking_retries_same_identity_and_never_claims_partial_success():
    from clinic_agents import CallState, BookingAgent, FrontDeskAgent, EscalationAgent
    from smoke_call import ROOT

    async def run():
        sent = []
        def respond(request):
            sent.append(json.loads(request.content))
            if len(sent) == 1:
                return httpx.Response(503, json={"detail": {"calendar_committed": True}})
            return httpx.Response(200, json={"id": "demo-event", "start": sent[-1]["start"]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond), base_url="http://test") as client:
            state = CallState(client, "+15555550101", yaml.safe_load((ROOT / "clinic.yaml").read_text()))
            state.name = "Demo Patient"
            slot = "2030-01-03T13:00:00+05:45"
            state.slots = [{"start": slot}]
            agent = BookingAgent(state)
            first = await agent.book(slot, "Cleaning")
            assert first["ok"] is False and first["calendar_committed"] is True
            assert state.outcome is None
            second = await agent.book(slot, "Cleaning")
            assert second["ok"] is True and state.outcome == "booked"
            assert sent[0] == sent[1]
            assert [t["status"] for t in state.tool_calls] == ["error", "ok"]
            rejected = await agent.book("2030-01-03T14:00:00+05:45", "Cleaning")
            assert rejected["ok"] is False and len(sent) == 2
            assert all(len(a.tools) <= 4 for a in (agent, FrontDeskAgent(state), EscalationAgent(state)))
    asyncio.run(run())


def test_clinical_keyword_and_classifier_route_fail_closed():
    from clinic_agents import CallState
    from smoke_call import ROOT

    async def run():
        state = CallState(None, "+15555550101", yaml.safe_load((ROOT / "clinic.yaml").read_text()))
        assert await state.needs_escalation("My tooth hurts") is True
        assert await state.needs_escalation("Let me talk to a person") is True
        async def classify(text):
            assert text == "What are your hours?"
            return {"escalate": False}
        state.classify = classify
        assert await state.needs_escalation("What are your hours?") is False
        async def unavailable(text):
            raise httpx.ConnectError("Unavailable")
        state.classify = unavailable
        assert await state.needs_escalation("Is this normal?") is True
    asyncio.run(run())


def test_escalation_requires_consent_preserves_transcript_and_uses_fixed_speech():
    from clinic_agents import CallState, EscalationAgent
    from livekit.agents import StopResponse
    from livekit.agents.llm import ChatContext, ChatMessage
    from smoke_call import ROOT

    async def run():
        saved = []
        def respond(request):
            saved.append(json.loads(request.content))
            return httpx.Response(200, json={"id": "callback-demo"})
        class Session:
            history = ChatContext()
            changed = None
            def say(self, text):
                self.history.add_message(role="assistant", content=text)
            def update_agent(self, agent):
                self.changed = agent
        session = Session()
        class AttachedEscalation(EscalationAgent):
            @property
            def session(self):
                return session
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond), base_url="http://test") as client:
            state = CallState(client, "+15555550112", yaml.safe_load((ROOT / "clinic.yaml").read_text()))
            state.reason = "I have a toothache"
            choices = iter([{"intent": "unclear", "name": ""}, {"intent": "callback", "name": ""},
                            {"intent": "unclear", "name": "Demo Patient"}])
            async def extract(*args):
                return next(choices)
            state.extract = extract
            agent = AttachedEscalation(state)
            assert agent.llm is None
            await agent.on_enter()
            for text in ("Tell me what medicine to take", "Yes, call me back"):
                with pytest.raises(StopResponse):
                    await agent.on_user_turn_completed(None, ChatMessage(role="user", content=[text]))
                assert not saved
            with pytest.raises(StopResponse):
                await agent.on_user_turn_completed(None, ChatMessage(role="user", content=["My name is Demo Patient"]))
            assert len(saved) == 1 and saved[0]["name"] == "Demo Patient"
            assert "medicine to take" in saved[0]["transcript"] and "cannot give medical advice" in saved[0]["transcript"]
            assert state.outcome == "callback" and session.changed is not None
    asyncio.run(run())


def test_changes_reject_unknown_events_and_keep_trusted_caller_phone():
    from clinic_agents import CallState, BookingAgent
    from smoke_call import ROOT

    async def run():
        requests = []
        def respond(request):
            requests.append(request)
            return httpx.Response(200, json={"id": "owned"})
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond), base_url="http://test") as client:
            state = CallState(client, "+15555550111", yaml.safe_load((ROOT / "clinic.yaml").read_text()))
            state.appointments = [{"id": "owned"}]
            state.slots = [{"start": "2030-01-03T13:00:00+05:45"}]
            agent = BookingAgent(state)
            assert (await agent.modify("cancel", "other"))["ok"] is False
            assert (await agent.modify("reschedule", "owned", "2030-01-03T14:00:00+05:45"))["ok"] is False
            assert not requests
            assert (await agent.modify("reschedule", "owned", state.slots[0]["start"]))["ok"] is True
            assert requests[-1].method == "PATCH" and state.outcome == "rescheduled"
            assert (await agent.modify("cancel", "owned"))["ok"] is True
            assert requests[-1].method == "DELETE" and state.outcome == "cancelled"
            assert all(json.loads(r.content)["phone"] == state.phone for r in requests)
    asyncio.run(run())
