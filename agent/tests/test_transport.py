"""Real local RTC media; intentionally distinct from the provider-backed FAQ test."""
import array
import asyncio
import math
import os
from uuid import uuid4

from dotenv import load_dotenv
from livekit import api, rtc
import pytest

from smoke_call import ROOT, record_audio


def test_received_audio_timing_counts_voiced_pcm_and_ignores_silence():
    import time
    from smoke_call import ReceivedAudioTiming
    async def run():
        meter = ReceivedAudioTiming()
        now = time.perf_counter()
        voiced = rtc.AudioFrame(array.array('h', [1000] * 480).tobytes(), 24000, 1, 480)
        silence = rtc.AudioFrame(bytes(960), 24000, 1, 480)
        meter.input_started = now - 1
        meter.observe(voiced, now - 0.82)
        meter.observe(silence, now - 0.7)
        assert round(await meter.cutoff()) == 200
        assert meter.first_voice == now - 0.82
    asyncio.run(run())


@pytest.mark.skipif(os.getenv("CLINICLINE_LIVE_TRANSPORT") != "1", reason="Requires local LiveKit server")
def test_real_local_room_carries_audio_to_smoke_recorder():
    load_dotenv(ROOT / ".env")

    async def run():
        name = "clinicline-transport-" + uuid4().hex
        rooms = [rtc.Room(), rtc.Room()]
        lk = api.LiveKitAPI(os.environ["LIVEKIT_URL"])
        source = rtc.AudioSource(16000, 1)
        ready = asyncio.Future()
        recording = None
        audio = bytearray()

        @rooms[1].on("track_subscribed")
        def subscribed(track, publication, participant):
            if track.kind == rtc.TrackKind.KIND_AUDIO and not ready.done():
                ready.set_result(track)

        try:
            await lk.room.create_room(api.CreateRoomRequest(name=name))
            for i, room in enumerate(rooms):
                token = (api.AccessToken().with_identity("transport-" + str(i))
                         .with_grants(api.VideoGrants(room_join=True, room=name)).to_jwt())
                await room.connect(os.environ["LIVEKIT_URL"], token)
            track = rtc.LocalAudioTrack.create_audio_track("synthetic-tone", source)
            await rooms[0].local_participant.publish_track(track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
            remote = await asyncio.wait_for(ready, 15)
            recording = asyncio.create_task(record_audio(remote, audio))
            for n in range(50):
                samples = array.array("h", (int(12000 * math.sin(2 * math.pi * 440 * (n * 320 + j) / 16000)) for j in range(320)))
                await source.capture_frame(rtc.AudioFrame(samples.tobytes(), 16000, 1, 320))
            await source.wait_for_playout()
            for _ in range(30):
                if any(audio):
                    break
                if recording.done():
                    await recording
                await asyncio.sleep(0.1)
            assert any(audio), "Remote participant received no nonzero PCM"
            print(f"Real local RTC audio: {len(audio)} PCM bytes received")
        finally:
            if recording:
                recording.cancel()
                await asyncio.gather(recording, return_exceptions=True)
            for room in rooms:
                await room.disconnect()
            await source.aclose()
            await lk.room.delete_room(api.DeleteRoomRequest(room=name))
            await lk.aclose()

    asyncio.run(run())
