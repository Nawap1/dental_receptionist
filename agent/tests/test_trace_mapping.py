from livekit.agents.llm import ChatContext, ChatMessage
from livekit.agents.metrics.usage import AgentSessionUsage, LLMModelUsage, TTSModelUsage


def test_real_sdk_history_maps_seconds_to_ms_without_inventing_measurements():
    from call_trace import build_trace

    history = ChatContext([
        ChatMessage(id="user-1", role="user", content=["What are your hours?"], created_at=101,
                    metrics={"transcription_delay": 0.25}),
        ChatMessage(id="agent-1", role="assistant", content=["Nine to five."], created_at=102,
                    metrics={"llm_node_ttft": 0.125, "tts_node_ttfb": 0.09}),
    ])
    usage = AgentSessionUsage(model_usage=[
        LLMModelUsage(provider="openai", model="gpt-5.6-luna", input_tokens=20, output_tokens=5),
        TTSModelUsage(provider="azure", model="voice", characters_count=13),
    ])
    trace = build_trace("00000000-0000-0000-0000-000000000001", "+15555550101", 100, history, usage, ended=105)
    assert trace["turns"][0]["stt_latency_ms"] == 250
    assert trace["turns"][1]["stt_latency_ms"] is None
    assert trace["turns"][1]["llm_ttft_ms"] == 125
    assert trace["turns"][1]["tts_first_audio_ms"] == 90
    assert trace["usage"]["llm_input_tokens"] == 20
    assert trace["usage"]["tts_characters"] == 13
    assert trace["estimated_cost_usd"] is None
    assert trace["outcome"] == "faq-only"


def test_tool_lifecycle_records_elapsed_time_and_semantic_failure():
    from call_trace import ToolRecorder
    from livekit.agents.llm import FunctionCall
    from livekit.agents.voice.events import ToolCallStarted, ToolCallEnded, ToolExecutionUpdatedEvent
    recorder = ToolRecorder()
    call = FunctionCall(call_id="call-1", name="book", arguments='{"start":"demo"}')
    recorder(ToolExecutionUpdatedEvent(created_at=101, update=ToolCallStarted(function_call=call)))
    recorder(ToolExecutionUpdatedEvent(created_at=101.25, update=ToolCallEnded(id="call-1", call_id="call-1", status="done", message=str({"ok": False, "status": 409}))))
    assert recorder.records[0]["duration_ms"] == 250
    assert recorder.records[0]["status"] == "error"
    assert recorder.records[0]["args"] == {"start": "demo"}


def test_interruption_uses_speech_onset_and_confirmed_playback_cut_not_hangup():
    from call_trace import build_trace
    history = ChatContext([
        ChatMessage(id="greeting", role="assistant", content=["Thanks for calling"], created_at=100,
                    interrupted=True, metrics={"started_speaking_at": 100.1, "stopped_speaking_at": 101.15}),
        ChatMessage(id="caller", role="user", content=["What are your hours?"], created_at=102,
                    metrics={"started_speaking_at": 101, "stopped_speaking_at": 102}),
    ])
    trace = build_trace("00000000-0000-0000-0000-000000000001", "+15555550101", 100, history,
                        AgentSessionUsage(model_usage=[]), ended=103, playback_cuts=[(101.2, "greeting")])
    cut = next(m for m in trace["metrics"] if m["name"] == "interruption_stop_ms")
    assert round(cut["value"]) == 200 and cut["turn_id"] == "greeting"
    assert cut["method"] == "audio_sink_playout"
    assert next(m for m in trace["metrics"] if m["name"] == "greeting_latency_ms")["value"] < 101
    history.items[1].metrics.clear()
    trace = build_trace("00000000-0000-0000-0000-000000000001", "+15555550101", 100, history,
                        AgentSessionUsage(model_usage=[]), ended=103, playback_cuts=[(101.2, "greeting")])
    assert not any(m["name"] == "interruption_stop_ms" for m in trace["metrics"])


def test_cost_uses_real_usage_cache_rates_and_configured_speech_rates():
    from call_trace import estimate_cost
    from livekit.agents.metrics.usage import STTModelUsage
    usage = AgentSessionUsage(model_usage=[
        LLMModelUsage(provider="openai", model="gpt-5.6-luna", input_tokens=1000, input_cached_tokens=200, output_tokens=100),
        TTSModelUsage(provider="azure", model="voice", characters_count=1000),
        STTModelUsage(provider="azure", model="speech", audio_duration=36),
    ])
    assert round(estimate_cost(usage), 9) == 0.000284  # Azure F0 marginal rate is zero.
    assert round(estimate_cost(usage, tts_per_million=1, stt_per_hour=1), 9) == 0.011284
    usage.model_usage[0].model = "unknown-model"
    assert estimate_cost(usage) is None
