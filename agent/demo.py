"""Local $0 stand-ins for Azure Speech and OpenAI, used only when DEMO_MODE is on.

They plug into the same LiveKit session as the real providers, so rooms, SIP, turn taking, interruption, handoffs, tools,
safety routing and traces are the production code. They are not speech recognition or a language model:
- DemoSTT looks up the tone pattern sent by api/demo/simulator.py. Anything else is reported as unclear.
- DemoLLM follows fixed keyword rules.
- DemoTTS plays a soft hum for the length of the sentence.
"""
import array
import ast
import asyncio
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import re
import time
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import numpy as np
import yaml
from livekit import api
from livekit.agents import AgentSession, llm, stt, tts, vad

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = json.loads((ROOT / "demo/simulated_calls.json").read_text())
LINES = {line["code"]: line["text"] for s in SCRIPT["scenarios"].values() for line in s["lines"]}
REQUIRED = ()
UNCLEAR = "[unrecognized demo audio]"
MODEL = "demo-scripted"


# Audio

class DemoVAD(vad.VAD):
    """Energy gate. Enough for synthetic tones; the real worker uses Silero."""
    provider, model = "clinicline", MODEL

    def __init__(self):
        super().__init__(capabilities=vad.VADCapabilities(update_interval=0.1))

    def stream(self):
        return EnergyStream(self)


class EnergyStream(vad.VADStream):
    async def _main_task(self):
        speaking, voiced, silent, frames, samples = False, 0.0, 0.0, [], 0

        def emit(kind):
            self._event_ch.send_nowait(vad.VADEvent(
                type=kind, samples_index=samples, timestamp=time.time(), speech_duration=voiced, silence_duration=silent,
                frames=list(frames), speaking=speaking, raw_accumulated_speech=0.0 if silent else voiced, raw_accumulated_silence=silent))

        async for item in self._input_ch:
            if isinstance(item, self._FlushSentinel):
                speaking, voiced, silent, frames = False, 0.0, 0.0, []
                continue
            samples += item.samples_per_channel
            pcm = np.frombuffer(item.data, dtype=np.int16).astype(np.float64)
            if np.sqrt(np.mean(pcm ** 2)) >= 500:
                voiced, silent = voiced + item.duration, 0.0
                frames.append(item)
                if not speaking and voiced >= 0.04:
                    speaking = True
                    emit(vad.VADEventType.START_OF_SPEECH)
            elif speaking or voiced:
                silent += item.duration
                frames.append(item)
                if silent >= 0.3:
                    if speaking:
                        speaking = False
                        emit(vad.VADEventType.END_OF_SPEECH)
                    voiced, silent, frames = 0.0, 0.0, []
            emit(vad.VADEventType.INFERENCE_DONE)


LOW, HIGH = (697, 770, 852, 941), (1209, 1336, 1477)
KEYS = ("123", "456", "789", "*0#")


def decode_tones(pcm, rate):
    """Read the two-digit line code. Returns None unless both transmissions agree."""
    window, keys = int(rate * 0.04), []
    if len(pcm) < window:
        return None
    t = np.arange(window) / rate
    probe = np.exp(-2j * np.pi * np.array(LOW + HIGH)[:, None] * t)
    for start in range(0, len(pcm) - window, window // 2):
        block = pcm[start:start + window].astype(np.float64)
        power = np.sqrt(np.mean(block ** 2))
        level = np.abs(probe @ block) / window
        low, high = int(np.argmax(level[:4])), int(np.argmax(level[4:]))
        tone = power >= 500 and min(level[low], level[4 + high]) >= 0.3 * power
        keys.append(KEYS[low][high] if tone else None)
    digits, previous = "", None
    for key in keys:
        if key and key != previous:
            digits += key
        previous = key
    # A repeated digit such as "11" is separated by a silent window, so it still counts twice.
    return digits[:2] if len(digits) == 4 and digits[:2] == digits[2:] else None


class DemoSTT(stt.STT):
    provider, model = "clinicline", MODEL

    def __init__(self):
        super().__init__(capabilities=stt.STTCapabilities(streaming=False, interim_results=False))

    async def _recognize_impl(self, buffer, *, language=None, conn_options=None):
        frames = buffer if isinstance(buffer, list) else [buffer]
        pcm = np.concatenate([np.frombuffer(f.data, dtype=np.int16)[::f.num_channels] for f in frames])
        text = LINES.get(decode_tones(pcm, frames[0].sample_rate), UNCLEAR)
        return stt.SpeechEvent(type=stt.SpeechEventType.FINAL_TRANSCRIPT, request_id=str(uuid4()),
                               alternatives=[stt.SpeechData(language="en", text=text, confidence=1.0)])


class DemoTTS(tts.TTS):
    provider, model = "clinicline", MODEL

    def __init__(self):
        super().__init__(capabilities=tts.TTSCapabilities(streaming=False), sample_rate=24000, num_channels=1)

    def synthesize(self, text, *, conn_options=None):
        return Hum(tts=self, input_text=text, conn_options=conn_options or api_options())


def api_options():
    from livekit.agents import APIConnectOptions
    return APIConnectOptions(max_retry=0)


class Hum(tts.ChunkedStream):
    async def _run(self, output_emitter):
        output_emitter.initialize(request_id=str(uuid4()), sample_rate=24000, num_channels=1, mime_type="audio/pcm")
        t = np.arange(int(24000 * max(0.6, len(self.input_text) * 0.03))) / 24000
        # About four soft pulses a second, so it reads as a voice-like murmur rather than an alarm.
        hum = 3500 * np.sin(2 * np.pi * 196 * t) * (0.65 + 0.35 * np.sin(2 * np.pi * 4 * t))
        output_emitter.push(array.array("h", hum.astype(np.int16).tolist()).tobytes())
        output_emitter.flush()


# Conversation

async def extract(_, text, properties):
    """Keyword version of the structured classifier. Clinical words are already caught in clinic_agents.CLINICAL."""
    said = text.lower()
    if "escalate" in properties:
        return {"escalate": text == UNCLEAR}
    if "selection" in properties:
        for key, pattern in (("goodbye", r"goodbye|that's all"), ("skip", r"^no\b|skip|neither"),
                             ("first", r"^(?:please book )?(?:the )?first(?: one)?(?:,? please)?[.!]?$"),
                             ("second", r"^(?:please book )?(?:the )?second(?: one)?(?:,? please)?[.!]?$"),
                             ("yes", r"^yes[.!]?$")):
            if re.search(pattern, said):
                return {"selection": key}
        return {"selection": "unclear"}
    for intent, words in (("goodbye", r"goodbye|that's all"), ("decline", r"^no\b|never mind"), ("transfer", r"transfer|put me through"),
                          ("callback", r"call\w* (me )?back"), ("affirm", r"\byes\b|please|okay")):
        if re.search(words, said):
            return {"intent": intent, "name": ""}
    return {"intent": "unclear", "name": ""}


class DemoLLM(llm.LLM):
    provider, model = "clinicline", MODEL

    def __init__(self, clinic, today=None):
        super().__init__()
        self.clinic = clinic
        self.today = today or (lambda: datetime.now(ZoneInfo(clinic["timezone"])).date())

    def chat(self, *, chat_ctx, tools=None, conn_options=None, **_):
        return ScriptedReply(self, chat_ctx=chat_ctx, tools=tools or [], conn_options=conn_options or api_options())

    def decide(self, items, names):
        """Return speech, or a (tool, arguments) pair."""
        said = next((i.text_content or "" for i in reversed(items) if i.type == "message" and i.role == "user"), "").lower()
        last = next((i for i in reversed(items) if i.type in ("function_call_output", "message") and getattr(i, "role", "user") != "system"), None)
        result = read(last.output) if last is not None and last.type == "function_call_output" else None
        if "book" in names:
            return self.schedule(items, said, last, result)
        if result is not None and result.get("ok") is False:
            return "May I have your name first?"
        if result is not None:
            return f"Thank you, {result['data']['name'].split()[0]}. How can I help?"
        faq = self.clinic["faq"]
        if re.search(r"goodbye|that's all|\bbye\b", said):
            return "finish_call", {}
        if re.search(r"book|appointment|reschedul|cancel|cleaning|tomorrow afternoon", said):
            return "scheduling", {}
        if name := re.search(r"my name is ([a-z' -]+)", said):
            return "identify", {"name": name[1].strip().title()}
        for topic, words in (("hours", r"hours|open"), ("address", r"address|where"), ("parking", r"park"), ("insurance", r"insur")):
            if re.search(words, said):
                return faq[topic]
        return "I can help with clinic information or scheduling. What would you like?"

    def schedule(self, items, said, last, result):
        calls = {i.call_id: json.loads(i.arguments or "{}") for i in items if i.type == "function_call"}
        if result is not None and last.name == "availability" and result["ok"]:
            slots = result["data"]["slots"]
            asked = date.fromisoformat(calls[last.call_id]["date"])
            if slots:
                times = [datetime.fromisoformat(s["start"]) for s in slots]
                if len(times) == 1:
                    return f"On {times[0]:%A, %B} {times[0].day}, I have {spoken(times[0])}. Would you like that time?"
                return (f"On {times[0]:%A, %B} {times[0].day}, I have {spoken(times[0])} or {spoken(times[1])}. Which would you prefer?")
            if (asked - self.today()).days < 10:  # Closed or full: try the following day.
                return "availability", {"date": (asked + timedelta(days=1)).isoformat(), "window": "afternoon"}
            return "I cannot find an open afternoon in the next ten days. Please call during clinic hours."
        if result is not None:
            return "I could not save that, so nothing is booked yet. Would you like me to look for another time?"
        offered = next((read(i.output) for i in reversed(items) if i.type == "function_call_output" and i.name == "availability"), None)
        if re.search(r"never mind|goodbye|that's all|^no\b", said):
            return "frontdesk", {}
        if offered and offered["ok"] and (choice := re.fullmatch(r"(?:the )?(first|second|yes)(?: one)?(?:,? please)?[.!]?", said)):
            slots = offered["data"]["slots"]
            if not slots or (choice[1] == "second" and len(slots) < 2) or (choice[1] == "yes" and len(slots) > 1):
                return "Please choose an available time."
            slot = slots[0 if choice[1] != "second" else 1]
            return "book", {"start": slot["start"], "reason": "Cleaning"}
        return "availability", {"date": (self.today() + timedelta(days=1)).isoformat(), "window": "afternoon"}


def read(output):
    try:
        value = ast.literal_eval(output)
    except (ValueError, SyntaxError):
        return None
    return value if isinstance(value, dict) else None


def spoken(moment):
    return f"{moment:%I:%M %p}".lstrip("0")


class ScriptedReply(llm.LLMStream):
    async def _run(self):
        reply = self._llm.decide(self._chat_ctx.items, {tool.info.name for tool in self._tools if hasattr(tool, "info")})
        delta = llm.ChoiceDelta(role="assistant", content=reply) if isinstance(reply, str) else llm.ChoiceDelta(
            role="assistant", tool_calls=[llm.FunctionToolCall(name=reply[0], arguments=json.dumps(reply[1]), call_id="call_" + uuid4().hex)])
        self._event_ch.send_nowait(llm.ChatChunk(id=str(uuid4()), delta=delta))


# Worker hooks, matching providers.py

def prewarm(_):
    pass


def new_session(_):
    clinic = yaml.safe_load(Path(os.getenv("CLINIC_CONFIG") or ROOT / "clinic.yaml").read_text())
    return AgentSession(
        aec_warmup_duration=0, vad=DemoVAD(), stt=DemoSTT(), llm=DemoLLM(clinic), tts=DemoTTS(),
        turn_handling={"turn_detection": "vad", "endpointing": {"min_delay": 0.2, "max_delay": 2},
                       "interruption": {"mode": "vad", "enabled": True, "min_duration": 0.05, "resume_false_interruption": False}},
    )


async def prepare():
    """Check the API is also in demo mode, then create the local inbound number and dispatch rule once."""
    async with httpx.AsyncClient(base_url=os.getenv("API_URL", "http://127.0.0.1:8000"), timeout=5,
                                 headers={"Authorization": "Bearer " + os.environ["API_TOKEN"]}) as client:
        for attempt in range(30):
            try:
                response = await client.get("/api/status")
                response.raise_for_status()
                break
            except httpx.HTTPError:
                if attempt == 29:
                    raise SystemExit("The API is not reachable with this API_TOKEN") from None
                await asyncio.sleep(1)
        if response.json()["mode"] != "demo":
            raise SystemExit("The API is using real providers. Set DEMO_MODE the same for the API and the worker.")
    lk = api.LiveKitAPI(os.getenv("LIVEKIT_URL", "ws://127.0.0.1:7880"))
    try:
        trunks = (await lk.sip.list_sip_inbound_trunk(api.ListSIPInboundTrunkRequest())).items
        trunk = next((t for t in trunks if t.name == "clinicline-demo"), None) or await lk.sip.create_sip_inbound_trunk(
            api.CreateSIPInboundTrunkRequest(trunk=api.SIPInboundTrunkInfo(name="clinicline-demo", numbers=[SCRIPT["called_number"]])))
        rules = (await lk.sip.list_sip_dispatch_rule(api.ListSIPDispatchRuleRequest())).items
        if not any(trunk.sip_trunk_id in rule.trunk_ids for rule in rules):
            await lk.sip.create_sip_dispatch_rule(api.CreateSIPDispatchRuleRequest(
                name="clinicline-demo", trunk_ids=[trunk.sip_trunk_id],
                rule=api.SIPDispatchRule(dispatch_rule_individual=api.SIPDispatchRuleIndividual(room_prefix="clinicline-sip-")),
                room_config=api.RoomConfiguration(empty_timeout=60, departure_timeout=10, max_participants=2,
                                                  agents=[api.RoomAgentDispatch(agent_name="clinicline")])))
    finally:
        await lk.aclose()
