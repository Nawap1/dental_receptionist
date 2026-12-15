import asyncio
from types import SimpleNamespace

import pytest
from livekit import api, rtc


def test_caller_identity_uses_participant_kind_and_rejects_spoofed_or_missing_phone():
    from telephony import caller_identity
    sip = SimpleNamespace(kind=rtc.ParticipantKind.PARTICIPANT_KIND_SIP,
                          attributes={"sip.phoneNumber": "+15555550101", "clinicline.phone": "+15555550199"})
    assert caller_identity(sip) == ("sip", "+15555550101")
    browser = SimpleNamespace(kind=rtc.ParticipantKind.PARTICIPANT_KIND_STANDARD, attributes=dict(sip.attributes))
    assert caller_identity(browser) == ("browser", "+15555550199")
    del browser.attributes["clinicline.phone"]
    with pytest.raises(ValueError):
        caller_identity(browser)
    sip.attributes["sip.phoneNumber"] = "anonymous"
    with pytest.raises(ValueError):
        caller_identity(sip)


def test_transfer_requires_confirmed_success_and_survives_turn_cancellation():
    from telephony import transfer_call
    from clinic_agents import CallState

    async def run():
        pending = asyncio.Future()
        requests = []
        async def transfer(request, **kwargs):
            requests.append(request)
            return await pending
        ctx = SimpleNamespace(room=SimpleNamespace(name="synthetic-sip-unit"),
                              api=SimpleNamespace(sip=SimpleNamespace(transfer_sip_participant=transfer)))
        state = CallState(None, "+15555550101", {}, source="sip")
        task = asyncio.create_task(transfer_call(state, ctx, "synthetic-caller", "+15555550102"))
        while not requests:
            await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not state.transfer_task.done()
        pending.set_result(api.TransferSIPParticipantResponse(status=api.SIPTransferStatus.STS_TRANSFER_SUCCESSFUL))
        assert await state.transfer_task is True
        assert state.outcome == "transferred" and state.tool_calls[-1]["status"] == "ok"
        assert requests[0].transfer_to == "tel:+15555550102"
        assert requests[0].room_name == ctx.room.name and requests[0].participant_identity == "synthetic-caller"
        assert len(requests) == 1

        async def unconfirmed(*args, **kwargs):
            return api.TransferSIPParticipantResponse()
        ctx.api.sip.transfer_sip_participant = unconfirmed
        second = CallState(None, "+15555550101", {}, source="sip")
        assert await transfer_call(second, ctx, "synthetic-caller", "+15555550102") is False
        assert second.outcome is None and second.tool_calls[-1]["status"] == "error"
        with pytest.raises(ValueError):
            await transfer_call(CallState(None, "+15555550101", {}), ctx, "browser", "+15555550102")
    asyncio.run(run())


@pytest.mark.parametrize("source", ["browser", "sip"])
def test_trace_source_survives_populated_history_without_writing_a_fake_phone_call(source):
    from call_trace import build_trace
    from livekit.agents.llm import ChatContext
    from livekit.agents.metrics.usage import AgentSessionUsage
    history = ChatContext()
    history.add_message(role="assistant", content="Unit-test greeting.")
    trace = build_trace("00000000-0000-0000-0000-000000000001", "+15555550101", 100,
                        history, AgentSessionUsage(model_usage=[]), ended=200, source=source)
    assert trace["source"] == source
    assert trace["revision"] == 2 and trace["turns"][0]["text"] == "Unit-test greeting."


def test_hangup_removes_only_the_caller_and_tolerates_already_ended_calls():
    from telephony import hangup_call

    async def run():
        removed = []
        async def remove(request):
            removed.append(request)
        ctx = SimpleNamespace(room=SimpleNamespace(name="unit-room"),
                              api=SimpleNamespace(room=SimpleNamespace(remove_participant=remove)))
        assert await hangup_call(ctx, "unit-caller") is True
        assert removed[0].room == "unit-room" and removed[0].identity == "unit-caller"
        async def missing(request):
            raise api.ServerError("not_found", "already left", status=404)
        ctx.api.room.remove_participant = missing
        assert await hangup_call(ctx, "unit-caller") is True
        async def rejected(request):
            raise api.ServerError("permission_denied", "denied", status=403)
        ctx.api.room.remove_participant = rejected
        assert await hangup_call(ctx, "unit-caller") is False
    asyncio.run(run())


def test_sip_escalation_requires_a_choice_and_offers_callback_after_failed_transfer():
    from clinic_agents import CallState, EscalationAgent
    from livekit.agents import StopResponse
    from livekit.agents.llm import ChatContext, ChatMessage

    async def run():
        spoken, transfers, callbacks = [], [], []
        class Session:
            history = ChatContext()
            closed = False
            def say(self, text, **kwargs):
                spoken.append(text)
                self.history.add_message(role="assistant", content=text)
                completed = asyncio.get_running_loop().create_future()
                completed.set_result(None)
                return completed
            def shutdown(self, **kwargs):
                self.closed = True
            def update_agent(self, agent):
                pass
        session = Session()
        class AttachedEscalation(EscalationAgent):
            @property
            def session(self):
                return session
        async def transfer():
            transfers.append(True)
            return False
        state = CallState(None, "+15555550101", {"faq": {"emergency": "Contact emergency services."}},
                          source="sip", transfer=transfer)
        state.name = "Demo Patient"
        choices = iter(["affirm", "transfer", "affirm"])
        async def extract(*args):
            return {"intent": next(choices), "name": ""}
        async def save(*args):
            callbacks.append(args)
            return {"ok": False}
        state.extract, state.request = extract, save
        agent = AttachedEscalation(state)
        await agent.on_enter()
        assert "browser" not in spoken[-1] and "transfer" in spoken[-1]
        for utterance in ("Yes", "Transfer me", "Yes, please"):
            with pytest.raises(StopResponse):
                await agent.on_user_turn_completed(None, ChatMessage(role="user", content=[utterance]))
            if utterance == "Yes":
                assert not transfers and not callbacks
            if utterance == "Transfer me":
                assert len(transfers) == 1 and not callbacks
                assert "could not confirm" in spoken[-1].lower()
        assert len(callbacks) == 1 and not session.closed and state.outcome is None

        async def confirmed():
            state.outcome = "transferred"
            return True
        async def choose_transfer(*args):
            return {"intent": "transfer", "name": ""}
        state.transfer, state.extract = confirmed, choose_transfer
        with pytest.raises(StopResponse):
            await agent.on_user_turn_completed(None, ChatMessage(role="user", content=["Transfer me"]))
        assert session.closed and state.outcome == "transferred" and len(callbacks) == 1
    asyncio.run(run())
