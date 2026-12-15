# Installed voice API verification — 2026-09-17

Source of truth: installed packages under `agent/.venv/lib/python3.13/site-packages`. All dependency versions are locked in `agent/uv.lock`; direct requirements are pinned in `agent/pyproject.toml`.

- `livekit-agents`, `livekit-plugins-azure`, `livekit-plugins-openai`, `livekit-plugins-silero`, `livekit-plugins-turn-detector`: **1.8.2**.
- RTC `livekit`: **1.1.18**; server API: **1.2.1**; Azure Speech SDK: **1.51.2**.
- Docker LiveKit server: **1.13.7**, digest recorded in `docker-compose.yml`; `--help` confirmed `LIVEKIT_KEYS`, config path and node-IP options.

Inspected before implementation:

| Installed source | Contract used |
| --- | --- |
| `livekit/agents/worker.py` | AgentServer, setup_fnc prewarm, rtc_session(agent_name=...) |
| `livekit/agents/job.py` | connect, wait_for_participant, add_shutdown_callback |
| `livekit/agents/voice/agent.py` | Agent instructions, on_user_turn_completed, StopResponse |
| `livekit/agents/voice/agent_session.py` | AgentSession, start, say, aclose, history and usage |
| `livekit/agents/voice/turn.py` | TurnHandlingOptions is a TypedDict; endpointing/interruption settings are nested mappings |
| `livekit/agents/voice/room_io/types.py` | RoomOptions participant_identity and close_on_disconnect |
| `livekit/agents/llm/chat_context.py` | ChatMessage text_content, created_at, interrupted, metrics; AgentHandoff IDs |
| `livekit/agents/metrics/usage.py` | AgentSessionUsage model_usage and LLM/TTS/STT counters |
| `livekit/plugins/azure` | Explicit speech_key and speech_region for STT/TTS; STT language and segmentation timeout |
| `livekit/plugins/openai/llm.py` | LLM model/api_key/store/temperature/max_completion_tokens |
| `livekit/plugins/silero` | VAD.load with min_silence_duration |
| `livekit/plugins/turn_detector/english.py` and `base.py` | EnglishModel runs downloaded local ONNX inference |

Latency mapping uses the final SDK ChatMessage metrics: transcription_delay, llm_node_ttft and tts_node_ttfb, converted from seconds to milliseconds. Absent fields stay null. This measures worker pipeline boundaries; it does not include all caller-device/network playout latency. Interruption-stop measurement was added at checkpoint 5 using the played-run endpoint from audio output events; see TRACE_SCHEMA.md.

The installed turn-detector plugin warns that it is deprecated in favor of LiveKit inference. The requested local plugin is retained and pinned, avoiding an unrequested hosted inference dependency. The current recommended model download command is `python -m livekit.agents download-files` (the older worker-script command still completed but emitted a deprecation warning).

The actual local audio test revealed that RTC AudioStream does not implement an async context manager. The shared smoke recorder uses iteration plus `aclose()` in a finally block; the real transport test passes against it.

Official references: [LiveKit agent sessions](https://docs.livekit.io/agents/logic/sessions/), [Azure integrations](https://docs.livekit.io/agents/integrations/azure/), [OpenAI GPT-5.6 Luna](https://developers.openai.com/api/docs/models/gpt-5.6-luna). The user replaced the original GPT-4o mini default with Luna on September 19; model discovery and real generation are recorded in `openai-luna-check.txt`.
# Checkpoint 4 installed-source verification (2026-09-19)

LiveKit Agents 1.8.2: `Agent.on_enter`, `on_user_turn_completed`, `on_user_turn_exceeded`, `AgentSession.update_agent`, and function-tool return handling were checked in the installed source. A function tool may return an `Agent` for handoff. `Agent(llm=None)` explicitly disables conversational generation for Escalation; `AgentActivity.llm` honors that override. `StopResponse` skips normal history insertion, so intercepted recognized messages are inserted through the public `session.history.insert` API before routing. `ToolExecutionUpdatedEvent` supplies start/end events with timestamps, used for measured SDK-tool durations. Business HTTP requests are separately timed with `perf_counter`.

## Browser SDK inspection — 2026-09-19

- `livekit-client` 2.22.3: inspected `Room.ts`, `events.ts`, `track/create.ts`, transcription types and track attachment APIs. Browser client uses `createLocalAudioTrack`, `publishTrack`, `RoomEvent.TranscriptionReceived`, participant agent-state attributes, audio playback status, `startAudio` and disconnect cleanup. Installed Python RoomIO emits both legacy and stream transcriptions; the browser uses its supported transcription event.
- `livekit-server-sdk` 2.19.0 and `@livekit/protocol` 1.52.0: inspected `AccessToken.ts`, video grants, `RoomConfiguration` and `RoomAgentDispatch`. A unique room per five-minute token applies named-agent dispatch on creation. Publication is microphone-only; room administration, data publication and own-metadata changes are not granted.
- Actual Playwright browser call passed with received PCM, live transcript, exact configured hours and a finalized trace; this is stronger evidence than merely issuing a JWT or joining a room.

## SIP contracts checked — 2026-09-19

- Installed RTC participant kind distinguishes actual SIP participants from standard browser participants. Caller ID comes from `sip.phoneNumber` only for SIP, with E.164 validation; a browser attribute cannot establish a SIP source.
- Installed server API 1.2.1 accepts `TransferSIPParticipantRequest` with room, participant identity, `tel:` destination, dial tone and protobuf ringing timeout. Only `STS_TRANSFER_SUCCESSFUL` establishes a transfer; the default/ongoing result does not. The transfer task is shielded across caller disconnect and awaited before final trace persistence.
- `RoomService.remove_participant(RoomParticipantIdentity(...))` ends the individual SIP leg. Already absent callers are treated as disconnected; other API failures are not reported as success. Worker shutdown allows 120 seconds for the bounded transfer and trace retries.
- SIP image v1.15.0 `--help` and [tagged config source](https://github.com/livekit/sip/blob/v1.15.0/pkg/config/config.go) were checked for `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `LIVEKIT_WS_URL`, Redis, SIP/RTP ports, NAT addresses and health port. Compose pins exact image digests for SIP, LiveKit and Redis. SIP shares LiveKit's network namespace for the loopback-only Docker Desktop setup.
- All three containers started; the signaling probe received SIP `200 OK` with the matching call ID (`sip-signaling-check.txt`). This proves local signaling only. No inbound trunk, phone media session or PSTN receipt has been verified.
