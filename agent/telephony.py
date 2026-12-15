"""Trusted LiveKit caller identity and confirmed SIP REFER results."""
import asyncio
import re
import time
from uuid import uuid4

import aiohttp
from google.protobuf.duration_pb2 import Duration
from livekit import api, rtc

from call_trace import timestamp

PHONE = re.compile(r"\+[1-9]\d{7,14}")


def caller_identity(participant):
    if participant.kind == rtc.ParticipantKind.PARTICIPANT_KIND_SIP:
        source, attribute = "sip", "sip.phoneNumber"
    elif participant.kind == rtc.ParticipantKind.PARTICIPANT_KIND_STANDARD:
        source, attribute = "browser", "clinicline.phone"
    else:
        raise ValueError("Unsupported caller kind")
    phone = participant.attributes.get(attribute, "")
    if source == "sip" and re.fullmatch(r"[1-9]\d{10,14}", phone):
        phone = "+" + phone  # Some trunks drop the plus. Shorter national numbers stay rejected as ambiguous.
    if not PHONE.fullmatch(phone):
        raise ValueError("A valid caller phone number is required")
    return source, phone


async def hangup_call(ctx, identity):
    try:
        await asyncio.wait_for(ctx.api.room.remove_participant(
            api.RoomParticipantIdentity(room=ctx.room.name, identity=identity)), timeout=5)
        return True
    except api.ServerError as exc:
        return exc.code == "not_found"  # Caller may have already hung up.
    except (aiohttp.ClientError, asyncio.TimeoutError):
        return False


async def transfer_call(state, ctx, identity, number):
    if state.source != "sip" or not PHONE.fullmatch(number):
        raise ValueError("Transfers require a SIP caller and a configured E.164 destination")

    async def perform():
        record = {"id": str(uuid4()), "at": timestamp(time.time()), "name": "sip_transfer",
                  "args": {"to": number}, "status": "error", "duration_ms": 0}
        started = time.perf_counter()
        try:
            result = await ctx.api.sip.transfer_sip_participant(api.TransferSIPParticipantRequest(
                room_name=ctx.room.name, participant_identity=identity, transfer_to="tel:" + number,
                play_dialtone=True, ringing_timeout=Duration(seconds=30)), timeout=40)
            if result.status == api.SIPTransferStatus.STS_TRANSFER_SUCCESSFUL:
                state.outcome = "transferred"
                record["status"] = "ok"
                return True
            return False
        except (api.ServerError, aiohttp.ClientError, asyncio.TimeoutError):
            return False  # Unknown results must not be described as a completed transfer.
        finally:
            record["duration_ms"] = (time.perf_counter() - started) * 1000
            state.tool_calls.append(record)

    if state.transfer_task is None or state.transfer_task.done():
        state.transfer_task = asyncio.create_task(perform())
    # The caller can leave the room before the successful REFER response arrives.
    # Final trace persistence waits for this same task, even if the turn is cancelled.
    return await asyncio.shield(state.transfer_task)
