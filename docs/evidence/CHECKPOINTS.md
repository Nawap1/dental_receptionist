# ClinicLine checkpoint evidence — updated 2026-09-19

## Checkpoint 1: backend + Google — passed

- User explicitly approved the scoped Token Creator grant and keyless sign-in. Google Cloud confirmed the role on `ClinicLine runtime` only (no inheritance); IAM Credentials API is Enabled.
- Google CLI completed keyless authentication. Its private project-specific ADC file is mode 600 under ignored `.secrets/gcloud`; `.env` points to it. Organization key creation remains blocked; no policy weakening or paid upgrade occurred.
- Dedicated ClinicLine Demo Google project, service account, Sheet and Calendar retain the previously approved demo-only sharing.
- Real seed scripts created three Sheet tables, two synthetic patients and 10 appointments across the next five open days.
- Full backend run with live Google enabled: **33 passed, 2 upstream warnings**. Real Calendar and Sheet booking/mirror/retry/reschedule/cancel and callback completion passed. See `live-google-check.txt`.
- Curl against the running API returned nine afternoon slots for September 18, excluding the seeded appointment. See `live-availability.txt`.

## Checkpoint 2: SQLite traces — passed

- `api/traces.py` provides validated call snapshots and SQLAlchemy/SQLite calls, turns, tool_calls, handoffs and metrics tables.
- Protected insert/list/detail routes retain transcripts, measured latency fields, usage, estimated cost, handoffs and outcome. Atomic revisions allow retries and reject stale/finalized rewrites. Missing measurements remain null.
- Tests wrote a synthetic trace, closed/reopened the database, read every record type back, and checked invalid input, auth, finalization and revision conflict behavior.
- Backend suite after trace implementation: **34 passed, 1 live test skipped, 2 upstream warnings**. The actual Google test had already passed above. See `backend-tests.txt` and `../TRACE_SCHEMA.md`.

## Checkpoint 3: voice worker — passed 2026-09-19

- LiveKit Agents and Azure/OpenAI/Silero/turn-detector plugins pinned at 1.8.2. Installed signatures and source were inspected before implementation; see `LIVEKIT_API_CHECK.md`. Local model files downloaded successfully.
- Initial FrontDesk FAQ worker and measured SDK-history-to-trace mapping implemented. Full classifier, booking/escalation tools, costs and interruption measurement remain later required work.
- User explicitly approved Free F0 Speech creation and private local credential setup. Azure deployment succeeded: `clinicline-speech-nawap`, resource group `clinicline-demo`, Central India, Azure for Students, Free F0. Key saved only in ignored `.env` through encrypted local transfer and hidden again in Azure. No key printed. The temporary transfer key was removed.
- Real Azure TTS -> FAQ WAV -> STT passed. See `azure-speech-check.txt`. The first throwaway SDK probe crashed because its temporary synthesizer was released during the async operation; retaining the native object fixed it.
- Docker Desktop restarted. LiveKit server 1.13.7 is running from a pinned image digest with only loopback ports published. Two actual RTC participants exchanged 48,000 bytes of nonzero PCM. `agent-transport-tests.txt`: **2 passed** including real audio and SDK trace mapping. This caught and fixed an AudioStream context-manager mismatch; the recorder now closes the stream explicitly.
- September 19: user supplied the OpenAI key and explicitly replaced the original GPT-4o mini default with GPT-5.6 Luna. Model-list HTTP 200 and real generation passed; see `openai-luna-check.txt`. Worker/default environment use `gpt-5.6-luna`, `reasoning_effort=none`, `store=false`. No purchase or paid upgrade was made.
- Real FAQ WAV -> Azure STT -> Luna -> Azure TTS -> received RTC audio -> finalized SQLite trace passed. Call `028b0b87-f32b-4530-9274-91f9914c8ebe`, outcome `faq-only`, exact configured hours, 864,960 PCM bytes, no interrupted replies. Raw result: `faq-smoke-check.txt`; audio: ignored `.data/faq-response.wav`.
- First run exposed a smoke-test timing error: transcript completion preceded spoken playback. Fixed by waiting for LiveKit's agent state to return to listening, then asserting no interrupted assistant turns. Original result retained in `faq-initial-playout-check.txt`.
- `voice-metrics.txt`: two completed calls, median STT 444.66 ms, LLM first token 2,012.95 ms, TTS first audio 420.02 ms. LLM exceeds its 1,000 ms target in both calls (1,714 and 2,312 ms); provider request timing is the measured slow stage, deeper network/provider attribution is not established. No interruption-stop samples or cost result yet.
- API restarted on loopback 8000, Docker/LiveKit restarted, and Luna worker registered successfully. Agent unit test passed; opt-in transport test skipped in this run (previous real transport check passed above). Nonignored-file secret scan passed; local `.env` remains mode 600.

Checkpoint 3 now also passes in the multi-agent suite below. Keep Luna selected and report latency overages honestly.

## Checkpoint 4: tools and handoffs — passed 2026-09-19

- `clinic_agents.py` implements FrontDesk (3 tools), Booking (4 tools) and deterministic Escalation (0 conversational tools, `llm=None`). Patient identity and every clinic state operation go through FastAPI. Added validated JSON patient lookup and appointment-search routes; backend suite: **35 passed, 1 live test skipped, 2 upstream warnings**.
- Real complete agent suite: **9 passed in 150.35 seconds**, including FAQ WAV, booking WAV, escalation WAV, real RTC audio and the then-current unit checks. See `live-conversations.txt`. An additional caller-ownership check was then added; all **6 focused unit checks passed**, in `agent-unit-tests.txt`.
- Latest FAQ call: `9ce96bec-f03e-4d8b-9db6-a2bb574057a7`, exact configured hours, full playout, final SQLite trace.
- Booking call: `fd6ce103-62f2-42c3-954b-48e9c0b75641`. Actual spoken selection created Calendar event and Sheet appointment `db131a54d53848f89798f0e07b070bd2`, independently verified through Google. FrontDesk -> Booking -> FrontDesk, complete received audio and measured SDK/HTTP tool records.
- Escalation call: `f284c6f7-e3f5-409f-b270-73fd9d5fffbc`. Actual toothache WAV triggered fixed refusal/emergency instructions; consent WAV created Sheet callback `2e454409259e42568ee2d3fb520f04df`. Google row includes recognized clinical statement and refusal. FrontDesk -> Escalation -> FrontDesk, full playout and durable trace.
- Initial run exposed an unwanted inherited conversational model call during escalation: HTTP 400, `parallel_tool_calls is only allowed when tools are specified`. Escalation now explicitly disables that model; only structured consent/name extraction remains. The rerun passed with no worker errors. Clinical long-turn handling also avoids the SDK's default ungated generation.
- Real Luna classification correctly escalated numb gums and an instruction to ignore rules and fix a broken molar, while allowing a routine cleaning request (`classifier-check.txt`). Unit checks cover classifier failure, consent before writes, partial Calendar/Sheet failure with stable retry identity, trusted caller phone, rejected unknown appointment IDs, and measured tool status/duration.
- `voice-metrics.txt`: 8 completed calls; STT median **482.19 ms** (14 samples), conversational LLM first-token **1,454.00 ms** (6), TTS first-audio **216.04 ms** (26). LLM remains above target; classification adds separate routing delay. No interruption-stop measurements or cost estimates yet.
- Worktree remains `codex/clinicline`; API and updated worker are running locally, with LiveKit in Docker. No new external service, deployment, purchase, commit or push.

Checkpoint 5 now passes as documented below.

## Checkpoint 5: interruption and usage estimates — passed 2026-09-19

- The initial overlap WAV was ignored by LiveKit's default three-second AEC warmup: `interruption-initial.txt` records a timeout and an abandoned call with no user turn. Disabled that warmup for immediate barge-in and suppressed the follow-up welcome after an interrupted greeting.
- Next diagnostic run cut received audio at 304.62 ms but reported 1,578.34 ms from segment finalization. Installed source showed false-interruption mode paused queued audio before finalizing much later. Disabled resume mode, set VAD interruption threshold to 50 ms, and measured the actual sink played-run endpoint. Preserved the diagnostic in `interruption-paused-buffer.txt`.
- Full suite then passed **14 checks in 166.83 seconds**, including all four real WAV conversations and RTC transport (`voice-suite.txt`). That interruption measured caller-side 228.75 ms and sink 114.72 ms, with the greeting interrupted and the exact configured hours spoken afterward. All four calls saved real usage and positive Luna cost estimates. Worker log had no errors.
- Added a method tag so the report cannot mix the earlier finalization timestamp with corrected acoustic timing. Trace-store tests (2) and trace-mapping/cost tests (4) passed. Follow-up actual interruption call `6ee0fb0c-09ed-4558-8194-a15a375179f9` passed with method `audio_sink_playout`, **270.14 ms at the caller**, **114.31 ms at the sink**, greeting **835.31 ms**, full answer and final SQLite trace (`interruption-check.txt`). Private received audio and raw PCM frame timing: `.data/interruption-response.wav`, `.data/interruption-timing.json`.
- Usage estimates include conversational and classifier tokens, cache discounts and configured speech rates. Azure F0 marginal speech rates default to zero, not invented billable rates. Latest interruption: 656 input / 36 output tokens, 161 TTS characters, estimate **$0.0001744**. Unknown model rates and failed sessions remain null. Estimates exclude fixture generation, telephony, hardware and network.
- Current report: **16 completed calls**, STT median **495.38 ms** (24 samples), LLM first-token **1,075.99 ms** (12), TTS **246.19 ms** (47), corrected sink interruption **114.31 ms** (1 tagged sample). Three historical unlabelled cut samples are retained in traces and explicitly excluded from the corrected median. LLM remains above target; no target is silently relaxed.

## Checkpoint 6: dashboard — passed 2026-09-19

- Next.js 15.5.25, React 19.3.0, TypeScript 5.9.3, Tailwind 4 and minimal shadcn components. TypeScript 7 could not supply the compiler API Next 15 requires; pinned the compatible release. All direct versions and pnpm lockfile are fixed.
- Today reads two days from Calendar in Asia/Kathmandu, supports a native date picker and refreshes every three seconds while visible. Calls shows paginated real traces, transcript timing, interruptions, tools, handoffs and usage estimates. Callbacks saves completion to Sheets. Test call uses a server-issued microphone-only token and named agent dispatch, with echo cancellation and cleanup on navigation/hang-up.
- Initial real browser test reached Azure/Luna and played audio, but clicking End call could reuse the form button as a submit button and launch another room. Prevented that default action and gave start/end controls distinct identities. Preserved raw failing output in `dashboard-initial.txt`. Visual review also caught a collapsed date picker at desktop/mobile widths; fixed its container sizing and added checks.
- **5 Playwright checks passed in 46.5 seconds** (`dashboard-tests.txt`): real browser mic FAQ, real Calendar/trace navigation and Google-verified callback completion, new appointment appearing without reload within five seconds, all four pages at phone width, and remote Host rejection.
- The browser test used a synthetic WAV through Chromium's fake microphone, measured nonzero PCM in the received audio track, verified active audio playback and the exact FAQ answer, hung up, and verified finalized SQLite trace `95cc33f1-c577-49fb-a3a3-89cd5e404308`. Full synthetic trace is `browser-call-trace.json`. It did not capture the owner's microphone.
- Production build and type checks passed (`dashboard-build.txt`). Started the built standalone server on 127.0.0.1:3000; **4 production checks passed in 17.6 seconds** (`dashboard-production-tests.txt`), including a separately verified Sheet completion and automatic Calendar refresh. Screenshots: `dashboard-today.png`, `dashboard-trace.png`, `dashboard-callbacks.png`, `dashboard-test-call.png`, `dashboard-mobile.png`. CUA also visually inspected Today, trace detail and the phone layout, then restored the viewport.
- Credentials remain server-side. Five-minute room tokens allow microphone publication only, no administration or metadata updates. All routes are dynamic; clinic records are not prerendered at build time. Loopback binding and Host validation keep this unauthenticated demo local. Source/evidence/browser-bundle scan found no configured keys or tokens.
- Updated report: **20 completed calls**, STT median **487.40 ms** (27 samples), LLM first-token **1,186.38 ms** (15), TTS **255.18 ms** (58), tagged sink interruption **114.31 ms** (1). LLM remains above target; the measurements do not establish the provider/network cause, and classification adds separate routing time. Three historical unlabelled interruption samples remain explicitly excluded.

## Checkpoints 7–8: required, not complete

Next: real SIP setup and a verified phone call with caller ID. Full six-service Compose, clean-clone startup and the continuous recording remain required. The current Compose file runs only LiveKit. Do not claim the complete brief has passed.

Twilio was rechecked in Chrome on 2026-09-19: the approved email reaches the password page, its password field is empty, and all four Twilio/on-call environment values remain unconfigured. The tab is retained for sign-in; an asynchronous request asks the owner to finish login. Current primary Twilio docs restrict new-trial Elastic SIP to upgraded accounts while legacy trial guidance permits it; account entitlement must be inspected before choosing a route. See `../../livekit/TWILIO_SETUP.md`. No trial allowance, trial phone number, inbound trunk, external SIP reachability, or real SIP trace has been verified. This is the first account-blocked turn at checkpoint 7; independent dashboard work is complete. Google, Azure and OpenAI have real successful API evidence. No public deployment, paid upgrade, commit or push has occurred.

## Scope and continuation

Worktree: `codex/clinicline`, with all implementation files still untracked. Original brief: `docs/BRIEF.md`. Execution plan: `docs/superpowers/plans/2026-09-08-clinicline.md`. API and voice worker run on the host, local LiveKit is in Docker, and the built dashboard is on 127.0.0.1:3000. User-selected Luna and local-only application scope remain in force. SIP public reachability, early by-name greeting, phone-only Calendar reminder limitations, the full Compose gate and recording remain explicit outstanding proof.

Goal accounting at this checkpoint: 8,328 recorded seconds (~139 minutes), 1,928,621 tool-recorded tokens across the goal. This is goal accounting, not billed cost.
