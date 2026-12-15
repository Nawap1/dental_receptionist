"""Real speech and language providers. Imported only when demo mode is off."""
import os

from livekit.agents import AgentSession
from livekit.plugins import azure, openai, silero
from livekit.plugins.turn_detector.english import EnglishModel

REQUIRED = ("AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION", "OPENAI_API_KEY")


def prewarm(proc):
    proc.userdata["vad"] = silero.VAD.load(min_silence_duration=0.2)


def new_session(proc):
    speech = {"speech_key": os.environ["AZURE_SPEECH_KEY"], "speech_region": os.environ["AZURE_SPEECH_REGION"]}
    return AgentSession(
        # Browser microphone clients must enable echo cancellation; accept immediate barge-in.
        aec_warmup_duration=0,
        vad=proc.userdata["vad"],
        stt=azure.STT(**speech, language="en-US", segmentation_silence_timeout_ms=300),
        tts=azure.TTS(**speech, voice=os.getenv("AZURE_SPEECH_VOICE", "en-US-JennyNeural")),
        llm=openai.LLM(model=os.getenv("OPENAI_MODEL", "gpt-5.6-luna"), api_key=os.environ["OPENAI_API_KEY"],
                       store=False, reasoning_effort="none", max_completion_tokens=300, parallel_tool_calls=False),
        turn_handling={"turn_detection": EnglishModel(), "endpointing": {"min_delay": 0.2, "max_delay": 2},
                       "interruption": {"mode": "vad", "enabled": True, "min_duration": 0.05,
                                        "resume_false_interruption": False}},
    )
