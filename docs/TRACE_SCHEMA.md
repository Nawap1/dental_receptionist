# Call traces

SQLite, through SQLAlchemy Core, stores five tables: `calls`, `turns`, `tool_calls`, `handoffs`, `metrics`. The default private file is `.data/traces.db`, overridden by `TRACES_DB_PATH`. It is ignored by Git and created with mode 600. WAL and foreign keys are enabled. Each child row has `(call_id, ordinal)` as its primary key, cascading from the call, and a validated JSON payload. `calls` has UUID `id`, monotonic `revision`, and a JSON payload for call metadata. This keeps the small single-clinic schema aligned with the validated HTTP model without duplicating every measurement field as a column.

All routes require the same server-side bearer token:

- `POST /api/traces`: a complete snapshot, atomically saved. Identical retries succeed. Active calls accept a higher revision with unchanged caller identity, source and start. Stale/conflicting revisions return 409. A finalized call is immutable except for an identical retry. Child collections are replaced in the same SQLite transaction.
- `GET /api/traces?limit=50&offset=0`: newest-first summaries with duration in seconds (null for active calls), outcome, usage and estimated cost. Limit is 1–200. No transcript payload in the list.
- `GET /api/traces/{uuid}`: full call and ordered child records, read from one consistent database snapshot; 404 if absent.

The exact request schema is generated in FastAPI `/docs` from `api/traces.py`:

| Record | Fields |
| --- | --- |
| Call | id, revision, source (`sip`/`browser`), origin (`live`/`sample`/`simulated`), caller_phone (E.164), started_at, ended_at, outcome, usage, estimated_cost_usd |
| Turn | id, at, speaker, text, agent, stt_latency_ms, llm_ttft_ms, tts_first_audio_ms, interrupted |
| Tool | id, at, name, args, duration_ms, status (`ok`/`error`/`cancelled`) |
| Handoff | id, at, from_agent, to_agent |
| Metric | id, at, name, value, optional turn_id, optional method (`audio_sink_playout`) |
| Usage | llm_input_tokens, llm_output_tokens, tts_characters, stt_audio_seconds |

Measurements are non-negative finite values in milliseconds. Missing turn measurements and cost are **null**, not zero. Usage counters start at zero. Estimated cost is supplied by the worker only when actual usage and applicable rates are available; it is not an invoice. Metric names are STT latency, LLM TTFT, TTS first audio, interruption stop and greeting latency. Optional turn references must exist. All times require offsets, record timestamps must fall within the call, and each child collection requires unique IDs. Completed calls require an outcome and an end at or after the start. Unknown fields and invalid records return 422.

`origin` says what the numbers mean. `live` calls used the real providers. `sample` calls are measured calls with names and dates replaced, shown only in demo mode. `simulated` calls used local stand-ins for speech and language. Rows saved before this field existed read as `live`. An API in demo mode rejects `live` traces and a live API rejects the other two (409), and `smoke_call.py --report` counts `live` only.

A tool still running when the caller hangs up is saved as `cancelled`. If the API cannot accept a trace, the worker retries, then keeps a private copy in `.data/unsent-traces` (mode 600) and the call continues. A booking or callback that was saved stays the call's outcome even if the line fails afterwards.

Allowed outcomes: booked, rescheduled, cancelled, callback, transferred, faq-only, failed, abandoned. These are stored observations; their presence alone does not prove telephony or downstream Google delivery.

No secrets belong in tool arguments. The worker sends bounded business-tool inputs; provider keys and authorization headers never enter traces. Traces include caller data and must remain private. The single shared demo API token is a local-demo boundary, not production per-doctor authorization.

## Measurement definitions

- Turn STT, conversational LLM TTFT and TTS first-audio values come from the installed SDK's measured history fields. The clinical classifier is an additional routing request; its usage is included in cost, but its delay is not part of conversational LLM TTFT.
- Greeting latency starts at job entry before room connection and ends at the first audio sink playback timestamp.
- Interruption stop starts at the SDK's measured caller speech onset and ends at the audio sink's last played run (`playback_progressed.started_at + duration`). It is saved only when that speech handle is confirmed interrupted and an overlapping caller onset exists. A hangup alone is not an interruption sample. Segment-finalization time is not an audio-cutoff timestamp.
- Corrected interruption records carry `method=audio_sink_playout`. The report excludes historical unlabelled cut values, including the diagnostic finalization-time measurement, and prints their count. Original traces remain immutable for audit.
- The WAV interruption test independently measures caller-side received PCM against speech injection, with 20 ms input framing and PCM16 RMS threshold 250. It requires 300 ms sustained silence, reports the end of the last voiced frame rather than the end of that confirmation wait, and requires both caller-side and worker-side cutoff below 300 ms. The private raw timeline is `.data/interruption-timing.json`.
- `agent.*` tool durations come from SDK dispatch/end events; unprefixed business requests use `perf_counter` around the HTTP operation. These are separate observations, not values to add together.

## Cost estimates

The worker combines actual conversational and classifier usage. GPT-5.6 Luna rates checked September 19, 2026: input $0.20, cached input $0.02, cache writes $0.25 and output $1.20 per million tokens, for standard-context requests. [Official model pricing](https://developers.openai.com/api/docs/models/gpt-5.6-luna). Unknown model rates and failed sessions produce null, not a guessed price. This demo does not estimate long-context surcharges.

Azure character counts and STT audio seconds are multiplied by configured rates. The approved Azure Free F0 resource has zero marginal speech cost within its allowance, so both speech rates default to zero. `.env.example` documents overrides for estimates only; they do not change the Azure tier. Totals exclude local hardware, network, telephony and synthetic test-input generation, and are estimates rather than provider invoices. Older calls retain their original null cost; they are not backfilled with invented usage.

Verification: `uv run --directory api pytest tests/test_traces.py -q`. The test uses synthetic data, closes and reopens the app/database, verifies all five record types, checks auth and invalid inputs, and rejects stale and finalized rewrites. It is storage proof, not voice latency evidence.
