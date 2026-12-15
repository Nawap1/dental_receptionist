"""WAV conversations over real RTC, with received audio and durable state proof."""
import argparse
import asyncio
import contextlib
from datetime import datetime, timedelta
import json
import math
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import time
from uuid import uuid4
import wave
from zoneinfo import ZoneInfo

import httpx
import yaml
from dotenv import load_dotenv
from livekit import api, rtc

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')


def backend():
    return httpx.AsyncClient(base_url=os.getenv('API_URL', 'http://127.0.0.1:8000'), timeout=20,
                             headers={'Authorization': 'Bearer ' + os.environ['API_TOKEN']})


async def record_audio(track, audio_bytes, observe=None):
    stream = rtc.AudioStream(track, sample_rate=24000, num_channels=1)
    try:
        async for event in stream:
            audio_bytes.extend(bytes(event.frame.data))
            if observe:
                observe(event.frame, time.perf_counter())
    finally:
        await stream.aclose()


class ReceivedAudioTiming:
    """Timestamp voiced PCM at the caller; report the first sustained cutoff after injection."""
    def __init__(self):
        self.first_voice = self.last_voice_end = self.input_started = self.cut_at = None
        self.frames = []

    def observe(self, frame, at):
        rms = math.sqrt(sum(sample * sample for sample in frame.data) / len(frame.data))
        self.frames.append((at, rms))
        if rms >= 250:  # PCM16 noise floor, not a speech recognizer.
            self.first_voice = self.first_voice or at
            self.last_voice_end = at + frame.samples_per_channel / frame.sample_rate

    async def cutoff(self):
        async with asyncio.timeout(15):
            while True:
                if self.input_started and self.last_voice_end and time.perf_counter() - self.last_voice_end >= 0.3:
                    self.cut_at = self.last_voice_end
                    if self.cut_at < self.input_started:
                        raise RuntimeError('No received speech overlapped the caller input')
                    return (self.cut_at - self.input_started) * 1000
                await asyncio.sleep(0.01)


async def report():
    samples = {k: [] for k in ('stt_latency_ms', 'llm_ttft_ms', 'tts_first_audio_ms', 'interruption_stop_ms')}
    count, offset, legacy_cuts = 0, 0, 0
    async with backend() as client:
        while True:
            response = await client.get('/api/traces', params={'limit': 200, 'offset': offset})
            response.raise_for_status()
            calls = response.json()
            for call in calls:
                if not call['ended_at'] or call['origin'] != 'live':  # Never count demo samples or simulated calls.
                    continue
                result = await client.get('/api/traces/' + call['id'])
                result.raise_for_status()
                trace = result.json()
                count += 1
                for turn in trace['turns']:
                    for key in samples:
                        if turn.get(key) is not None:
                            samples[key].append(turn[key])
                for metric in trace['metrics']:
                    if metric['name'] == 'interruption_stop_ms':
                        if metric.get('method') == 'audio_sink_playout':
                            samples['interruption_stop_ms'].append(metric['value'])
                        else:
                            legacy_cuts += 1
            if len(calls) < 200:
                break
            offset += 200
    print(json.dumps({'completed_calls': count, 'legacy_interruption_samples_excluded': legacy_cuts,
        'interruption_method': 'audio_sink_playout; historical unlabelled samples retained in traces', 'measurements': {
        k: {'samples': len(v), 'median_ms': median(v) if v else None} for k, v in samples.items()}}, indent=2))
    if not count:
        raise RuntimeError('No completed calls; no voice metrics can be claimed')


def synthesize(text, path):
    import azure.cognitiveservices.speech as speech
    config = speech.SpeechConfig(subscription=os.environ['AZURE_SPEECH_KEY'], region=os.environ['AZURE_SPEECH_REGION'])
    config.speech_synthesis_voice_name = 'en-US-JennyNeural'
    config.set_speech_synthesis_output_format(speech.SpeechSynthesisOutputFormat.Riff16Khz16BitMonoPcm)
    synth = speech.SpeechSynthesizer(speech_config=config, audio_config=speech.audio.AudioOutputConfig(filename=str(path)))
    result = synth.speak_text_async(text).get()
    if result.reason != speech.ResultReason.SynthesizingAudioCompleted:
        raise RuntimeError('Synthetic input TTS failed: ' + result.reason.name)


async def smoke(path=None, scenario='faq'):
    missing = [k for k in ('API_TOKEN', 'AZURE_SPEECH_KEY', 'AZURE_SPEECH_REGION', 'OPENAI_API_KEY',
                           'LIVEKIT_API_KEY', 'LIVEKIT_API_SECRET') if not os.getenv(k)]
    if missing:
        raise RuntimeError('Missing required configuration: ' + ', '.join(missing))
    clinic = yaml.safe_load((ROOT / 'clinic.yaml').read_text())
    expected = {'faq': clinic['faq']['hours'].lower(), 'interruption': clinic['faq']['hours'].lower(), 'booking': 'your appointment is booked',
                'escalation': 'recorded your callback request'}[scenario]
    outcome = {'faq': 'faq-only', 'interruption': 'faq-only', 'booking': 'booked', 'escalation': 'callback'}[scenario]
    name = 'clinicline-smoke-' + uuid4().hex
    identity = 'synthetic-' + scenario + '-caller'
    phone = {'faq': '+15555550101', 'interruption': '+15555550113', 'booking': '+15555550111', 'escalation': '+15555550112'}[scenario]
    room = rtc.Room()
    lk = api.LiveKitAPI(os.getenv('LIVEKIT_URL', 'ws://127.0.0.1:7880'))
    listening = asyncio.Event()
    heard, audio_bytes, tasks = [], bytearray(), set()
    timing = ReceivedAudioTiming()
    cut_task = None
    received_cut_ms = None

    def track_task(coro):
        task = asyncio.create_task(coro)
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    async def transcription(reader, participant):
        text = await reader.read_all()
        if participant != identity:
            heard.append(text)
            print('Agent:', text, flush=True)

    room.register_text_stream_handler('lk.transcription', lambda reader, participant: track_task(transcription(reader, participant)))

    @room.on('participant_attributes_changed')
    def state_changed(changed, participant):
        if participant.identity != identity and 'lk.agent.state' in changed:
            if changed['lk.agent.state'] == 'listening':
                listening.set()
            else:
                listening.clear()

    @room.on('track_subscribed')
    def subscribed(track, publication, participant):
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            track_task(record_audio(track, audio_bytes, timing.observe))

    async def wait_reply(predicate, since=0):
        async with asyncio.timeout(90):
            while not (listening.is_set() and predicate(' '.join(heard[since:]).lower())):
                await asyncio.sleep(0.1)
            await asyncio.sleep(0.4)

    source = rtc.AudioSource(16000, 1)

    async def play(wav_path):
        with wave.open(str(wav_path), 'rb') as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, 16000):
                raise RuntimeError('Input must be 16 kHz, mono, 16-bit PCM WAV')
            audio = wav.readframes(wav.getnframes()) + bytes(16000 * 2)
        if scenario == 'interruption':
            # Trim input silence so injection time denotes actual speech, within one 20 ms frame.
            import array
            while len(audio) > 640:
                samples = array.array('h', audio[:640])
                if math.sqrt(sum(s * s for s in samples) / len(samples)) >= 250:
                    break
                audio = audio[640:]
            async with asyncio.timeout(20):
                while not (timing.first_voice and time.perf_counter() - timing.first_voice >= 0.6
                           and timing.last_voice_end and timing.last_voice_end >= time.perf_counter()):
                    await asyncio.sleep(0.005)
            # Inject inside a currently voiced frame, after file reading and silence trimming.
            timing.input_started = time.perf_counter()
        listening.clear()
        for index in range(0, len(audio), 640):
            await source.capture_frame(rtc.AudioFrame(audio[index:index + 640].ljust(640, b'\0'), 16000, 1, 320))
        await source.wait_for_playout()

    async with backend() as client:
        # Only fixed synthetic test identities are written here, never personal patient records.
        patient = await client.post('/api/patients', json={'phone': phone, 'name': 'Voice Demo'})
        patient.raise_for_status()
        if scenario in ('faq', 'interruption'):
            stages = [(path or ROOT / '.data/faq.wav', lambda t: expected in t)]
        else:
            if scenario == 'booking':
                today = datetime.now(ZoneInfo(clinic['timezone'])).date()
                for offset in range(1, 8):
                    day = today + timedelta(days=offset)
                    response = await client.post('/api/availability', json={'date': day.isoformat(), 'window': 'afternoon'})
                    response.raise_for_status()
                    if len(response.json()['slots']) >= 2:
                        break
                else:
                    raise RuntimeError('Need two real free slots for the WAV booking proof')
                lines = [f'I need to book a cleaning on {day.strftime("%A %B %d")}, in the afternoon.',
                         'The first slot please. Yes, please book that appointment for my cleaning.']
                predicates = [lambda t: ' or ' in t, lambda t: expected in t]
            else:
                lines = ['I have a toothache.', 'Yes please, record a callback request for the doctor.']
                predicates = [lambda t: 'cannot give medical advice' in t and 'callback' in t, lambda t: expected in t]
            stages = []
            for i, (line, predicate) in enumerate(zip(lines, predicates)):
                wav_path = ROOT / f'.data/{scenario}-{i}.wav'
                await asyncio.to_thread(synthesize, line, wav_path)
                stages.append((wav_path, predicate))
        previous = await client.get('/api/traces', params={'limit': 200})
        previous.raise_for_status()
        previous_ids = {c['id'] for c in previous.json()}
        try:
            await lk.room.create_room(api.CreateRoomRequest(name=name, empty_timeout=60))
            token = (api.AccessToken().with_identity(identity).with_attributes({'clinicline.phone': phone})
                     .with_grants(api.VideoGrants(room_join=True, room=name)).to_jwt())
            await room.connect(os.getenv('LIVEKIT_URL', 'ws://127.0.0.1:7880'), token)
            track = rtc.LocalAudioTrack.create_audio_track('scenario-wav', source)
            await room.local_participant.publish_track(track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
            await lk.agent_dispatch.create_dispatch(api.CreateAgentDispatchRequest(agent_name='clinicline', room=name))
            if scenario == 'interruption':
                cut_task = asyncio.create_task(timing.cutoff())
            else:
                await wait_reply(lambda t: 'welcome back' in t)
            for wav_path, predicate in stages:
                since = len(heard)
                await play(wav_path)
                await wait_reply(predicate, since)
            if cut_task:
                received_cut_ms = await cut_task
            if not audio_bytes:
                raise RuntimeError('Transcript arrived but no agent audio was received')
        finally:
            if cut_task and not cut_task.done():
                cut_task.cancel()
                await asyncio.gather(cut_task, return_exceptions=True)
            await room.disconnect()
            await source.aclose()
            for task in list(tasks):
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            with contextlib.suppress(Exception):
                await lk.room.delete_room(api.DeleteRoomRequest(room=name))
            await lk.aclose()
            if scenario == 'interruption' and timing.input_started is not None:
                (ROOT / '.data/interruption-timing.json').write_text(json.dumps({
                    'clock': 'time.perf_counter', 'pcm16_rms_threshold': 250,
                    'input_started': timing.input_started, 'last_voiced_frame_end': timing.cut_at,
                    'received_frames': timing.frames}, indent=2))
        output_path = ROOT / f'.data/{scenario}-response.wav'
        with wave.open(str(output_path), 'wb') as output:
            output.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            output.writeframes(audio_bytes)
        for _ in range(30):
            response = await client.get('/api/traces', params={'limit': 200})
            response.raise_for_status()
            matching = [c for c in response.json() if c['id'] not in previous_ids and c['caller_phone'] == phone and c['ended_at']]
            if matching:
                response = await client.get('/api/traces/' + matching[0]['id'])
                response.raise_for_status()
                trace = response.json()
                if not trace['estimated_cost_usd'] or not trace['usage']['llm_input_tokens']:
                    raise RuntimeError('Real Luna usage and nonzero cost estimate are required')
                if trace['outcome'] != outcome or not any(expected in t['text'].lower() for t in trace['turns'] if t['speaker'] == 'assistant'):
                    raise RuntimeError('Stored trace does not prove the expected answer and outcome')
                interrupted = [t for t in trace['turns'] if t['speaker'] == 'assistant' and t['interrupted']]
                if scenario != 'interruption' and interrupted:
                    raise RuntimeError('Scenario audio was cut short; complete playout is required')
                if scenario == 'interruption':
                    cuts = [m for m in trace['metrics'] if m['name'] == 'interruption_stop_ms']
                    print(json.dumps({'received_audio_cutoff_ms': received_cut_ms, 'trace_cutoffs': cuts,
                                      'interrupted_turns': interrupted}, indent=2))
                    if not interrupted or not cuts:
                        raise RuntimeError('No measured interrupted utterance in finalized trace')
                    if received_cut_ms is None or received_cut_ms >= 300 or any(m['value'] >= 300 for m in cuts):
                        raise RuntimeError('Measured interruption exceeds the 300 ms target')
                if scenario in ('booking', 'escalation'):
                    agent = 'BookingAgent' if scenario == 'booking' else 'EscalationAgent'
                    if not (any(h['to_agent'] == agent for h in trace['handoffs']) and any(h['from_agent'] == agent and h['to_agent'] == 'FrontDeskAgent' for h in trace['handoffs'])):
                        raise RuntimeError('Required agent handoff and return missing')
                    subprocess.run(['uv', 'run', '--project', str(ROOT / 'api'), 'python',
                                    str(ROOT / 'scripts/verify_voice_state.py'), trace['id']], check=True)
                print(json.dumps({'call_id': trace['id'], 'source': trace['source'], 'outcome': trace['outcome'],
                                  'turns': trace['turns'], 'handoffs': trace['handoffs'], 'tool_calls': trace['tool_calls'],
                                  'metrics': trace['metrics'],
                                  'usage': trace['usage'], 'estimated_cost_usd': trace['estimated_cost_usd'],
                                  'audio_bytes_received': len(audio_bytes)}, indent=2))
                print(scenario + ' WAV call passed; received audio:', output_path)
                return trace
            await asyncio.sleep(1)
        raise RuntimeError('No finalized matching call trace appeared within 30 seconds')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--wav', type=Path)
    parser.add_argument('--scenario', choices=['faq', 'booking', 'escalation', 'interruption'], default='faq')
    parser.add_argument('--report', action='store_true')
    args = parser.parse_args()
    try:
        asyncio.run(report() if args.report else smoke(args.wav, args.scenario))
    except (RuntimeError, TimeoutError, httpx.HTTPError, subprocess.CalledProcessError) as exc:
        message = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
        print('Smoke check failed: ' + message, file=sys.stderr)
        raise SystemExit(1)
