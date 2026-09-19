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


def test_sip_trace_source_is_preserved_without_writing_a_fake_phone_call():
    from call_trace import build_trace
    from livekit.agents.llm import ChatContext
    from livekit.agents.metrics.usage import AgentSessionUsage
    trace = build_trace("00000000-0000-0000-0000-000000000001", "+15555550101", 100,
                        ChatContext(), AgentSessionUsage(model_usage=[]), source="sip")
    assert trace["source"] == "sip"
    assert trace["ended_at"] is None and trace["outcome"] is None
