# ClinicLine checkpoint evidence — updated 2026-09-22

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

## Checkpoint 7: local SIP prepared; real phone proof pending — 2026-09-19

- The authenticated Twilio account has a 30-day trial and 75 voice minutes. Its Elastic SIP page requires adding funds. Current new-trial documentation also excludes `Dial/Sip`, `Stream` and `Refer`. Login is resolved; funded SIP eligibility is not. No upgrade or credential extraction was made.
- With explicit approval, created a dedicated **ClinicLine Demo** LiveKit Cloud project on the $0 Build plan. Observability is disabled; no cloud agent was deployed. Its first-number banner promises a free US local number, but the final rental confirmation states $1/month plus $0.01/minute. Billing's $0 next invoice does not resolve that future-price conflict. No number was rented and no Cloud dispatch or credentials were configured. [Current provider setup](../../livekit/TWILIO_SETUP.md) records the exact remaining gate.
- Added pinned SIP v1.15.0 and Redis to local Compose, with Redis persistence and internal-only access. SIP shares LiveKit's network namespace; all published signaling/RTC/RTP ports are loopback-only. `docker compose config --quiet` and `up -d --wait` passed. All three containers are running. A real TCP SIP `OPTIONS` probe returned matching `200 OK` (`sip-signaling-check.txt`); no phone media or external reachability is implied.
- Worker identity uses actual SIP participant kind plus validated caller ID. Transfer requires explicit choice and a confirmed successful API result; cancellation cannot discard an in-flight result. Failure offers a consented callback. Ordinary SIP shutdown removes only the caller. `ONCALL_NUMBER` is empty, so the current deployment offers callback only.
- Returning patient names now appear in the first greeting when lookup finishes within 600 ms. A slower lookup produces a prompt generic greeting and later identification, avoiding an indefinite startup wait. Fresh named greetings measured 1,345 ms (FAQ), 1,152 ms (booking) and 1,013 ms (callback). The later interruption call exercised the slow-lookup fallback with a 1,449 ms generic greeting. A first-name greeting on a real phone remains unverified.
- Initial live regression exposed a real final-trace bug: a metrics loop shadowed the new `source` argument, causing populated snapshots to fail API validation. Renamed the loop variable and added a populated-history regression for both sources. Retained failure output: `sip-worker-initial-failure.txt` (3 failed, 12 passed, 2 deselected). The three retained snapshots were recovered using each call's durable initial source; only that field changed. Original private snapshots remain untouched, and `trace-source-recovery.json` records finalized read-back results.
- Fresh regression: **20 passed, 1 failed in 167.49 s** (`sip-worker-regression.txt`). FAQ `1ed6f8aa-5e21-4b5e-9ba1-3d3ed0ae08c7`, booking `3944c620-df6c-4e7a-84a0-813f4b38d819`, and callback `50c309e7-ed8b-4430-adeb-461f35c53a44` all finalized with correct source, received audio, usage and positive estimates. Google independently confirmed booking and callback writes. Actual RTC transport passed.
- The remaining failure was the interruption fixture accepting a recently voiced frame during a greeting pause: the last voiced sample ended 32.65 ms before injected speech. Raw frame evidence is `sip-interruption-pause.json`. Moved injection after file preparation and inside a currently voiced frame. The focused rerun **passed in 17.33 s** (`sip-interruption-check.txt`), call `d544b6db-cf1d-472f-a84e-db51fdb99ebe`: **245.81 ms caller cutoff**, **114.91 ms measured sink cutoff**, interrupted greeting, exact hours reply and finalized trace. The previous failure is retained rather than described as a clean full-suite pass.
- Current default agent run: **16 passed, 5 opt-in tests skipped** (`sip-agent-unit-tests.txt`). Backend: **35 passed, 1 live test skipped**, two upstream warnings (`sip-backend-regression.txt`). The four provider-backed conversations and RTC transport have separate current evidence above.
- Updated report: **28 completed calls**, STT median **494.06 ms** (39 samples), LLM first token **1,119.50 ms** (21), TTS first audio **255.47 ms** (79), tagged sink interruption **114.16 ms** (4). Three unlabelled historical cut samples remain excluded. LLM still exceeds the 1,000 ms target; deeper provider/network attribution is not established.
- No configured secret values appeared in 142 nonignored repository/build files checked. `.env` and Google ADC remain mode 600. API and built dashboard return HTTP 200 on loopback. All code changes remain local on `codex/clinicline`, based on `cb301d8`; this checkpoint made no commit or push.


### Cloud development follow-up — 2026-09-19

- The owner approved the LiveKit project key and ignored local environment storage, while explicitly keeping phone setup strictly free. Generated `clinicline-local-worker`, transferred the secret in encrypted form, saved `LIVEKIT_CLOUD_*` only in mode-600 `.env`, and removed the temporary transfer key. Local `LIVEKIT_*` values are unchanged. Signed Cloud room-list request succeeded (`livekit-cloud-auth.json`).
- Created and read back the individual-room `clinicline-inbound` dispatch rule for named agent `clinicline`, with a maximum of two participants and bounded empty/departure cleanup. No number is assigned (`livekit-cloud-dispatch.json`). This is configuration proof, not inbound phone proof.
- A separate local dev worker registered with the Cloud project in India South. Real Cloud RTC FAQ call `17c8525f-ffdd-434b-ab9c-f5222c2aa926` passed with **1,115,040 received PCM bytes**, complete spoken hours, caller lookup, actual Luna usage and finalized SQLite `source=browser` trace (`livekit-cloud-faq.txt`). No cloud agent deployment was made.
- That call's first-name greeting took **3,191.50 ms**, above the two-second demo target. Measured first TTS audio took **1,664.05 ms**, patient lookup 473.70 ms and answer LLM first token 1,826.62 ms. These measurements identify slow pipeline stages; they do not establish a deeper provider/network cause.
- A bounded Azure diagnostic made four direct requests through the installed TTS plugin, with two fresh connections and one reused request each (`azure-tts-connection-timing.json`). First PCM arrived in **1,220.68 / 643.15 / 308.37 / 262.08 ms**. Fresh DNS/TCP/TLS setup took **371.15 / 113.85 ms**, including **220.85 / 1.85 ms** DNS. Connection setup and subsequent response time both varied. The plugin already pools connections within a job; its inherited `prewarm()` is a no-op. These separate probes do not establish the exact cause of the earlier Cloud sample or prove the greeting target now passes. No runtime change was made.
- Report now contains **29 completed calls**: STT median **498.71 ms** (40 samples), LLM first token **1,152.94 ms** (22), TTS first audio **255.95 ms** (81), tagged sink interruption **114.16 ms** (4). The LLM median remains over target.
- Current official phone-number docs explicitly exclude transfers through `TransferSIPParticipant` for LiveKit's own numbers. The Cloud worker runs with an empty `ONCALL_NUMBER` and uses callbacks. Self-hosted SIP transfer logic remains available for a supported provider.
- The rental was cancelled without confirming a charge. The final UI still contradicts the first-number-free banner and documented Build allowance. No purchase, paid fallback, number assignment or support message occurred. A configured-secret scan of 145 repository/build files found no matches; `.env` remains mode 600.

### Resumed runtime check — 2026-09-22

- Rechecked the authenticated number rental, Build quotas and billing. Rental still explicitly states **$1/month plus $0.01/minute** despite the free-first-number banner. Billing shows Build and a $0 next invoice, but no phone-specific allowance line that resolves the conflict. Cancelled without allocating a number. A public pricing question is prepared and awaits explicit permission to send; no message or purchase occurred.
- The Docker daemon and host processes had stopped. Restarted the existing three containers, API, local and Cloud workers, and built dashboard. Compose reported all three containers healthy; API and dashboard returned HTTP 200. This restarts the existing split runtime, not the unfinished six-service Compose package.
- Live Google availability returned **nine slots for September 23**, excluding the seeded afternoon appointment (`restart-availability-2026-09-22.txt`). The rendered Today page showed four appointments over September 22–23, and the Test call page rendered correctly.
- Fresh Cloud RTC FAQ **passed**, call `0470bd85-4eaf-425f-9df9-baabb6e0bc8b`, with **1,122,720 received PCM bytes**, exact spoken clinic hours, successful returning-patient lookup and a finalized `source=browser` SQLite trace. See `livekit-cloud-faq-2026-09-22.txt`. This is a synthetic WAV call over Cloud WebRTC; the real phone check remains missing.
- The fresh first-name greeting took **2,846.09 ms**, still above both the 1.5-second behavior target and two-second recording target. Opening TTS first audio was **1,272.96 ms**, lookup **465.19 ms**, STT **440.25 ms**, and answer LLM first token **1,995.93 ms**. No latency fix is claimed.
- The aggregate now contains **30 completed calls**: STT median **494.06 ms** (41 samples), LLM **1,186.38 ms** (23), TTS **257.41 ms** (83), and tagged sink interruption **114.16 ms** (4). LLM remains above target. The two new evidence files and both current worker logs contained no configured key/token/secret values; `.env` is mode 600.

## Checkpoint 8: six-service Compose and $0 demo passed, recording not started — 2026-12-16

Scope for this pass: finish the application at $0, with local stand-ins wherever a paid service would block it. No number was rented, no account was changed, and no OpenAI or Azure request was made.

**Bugs fixed, each with a regression test.** The first twelve tests failed before the fixes.

- A refused or finished booking left its request open and blocked every later booking in the call.
- A retry with different wording, or a new slot after an unknown result, could be refused forever. The agent now checks the calendar first.
- Return to the front desk depended on the model calling a tool, and an abandoned booking returned in silence.
- A slow patient lookup could speak over the next agent. A failed appointment lookup was presented as "no appointments".
- A second clinical concern resent the first callback. The goodbye could be followed by another line.
- SIP caller IDs without a plus sign were rejected.
- Failed tools were traced as `ok`, and tools cut off by a hangup were missing.
- A trace-store outage, a failed session start or a teardown error could lose the call or leave the caller in silence. A later line failure replaced a booked outcome.
- Dates at the calendar limit returned HTTP 500. They now return 422.
- Dashboard: route-level loading boundaries in Next 15.5.25 dropped some query-only navigations and stopped the automatic refresh. This was introduced and removed during this pass. The skeleton now follows link state, and tests cover both behaviours.

**Results**

| Check | Result | Evidence |
| --- | --- | --- |
| Agent tests | 44 passed, 5 skipped (need providers or a local LiveKit server) | `demo-unit-tests-2026-12-16.txt` |
| API tests | 61 passed, 1 skipped (live Google writes) | `demo-unit-tests-2026-12-16.txt` |
| Six services from a clean clone with no `.env` | All started, five health checks passed (SIP has none) | `demo-compose-2026-12-16.txt` |
| Three simulated SIP calls from that clone | 15 of 15 checks passed | `demo-compose-2026-12-16.txt` |
| Dashboard build | Passed | `demo-dashboard-build-2026-12-16.txt` |
| Browser tests, own demo servers | 10 passed, 5 skipped (need the full stack, a microphone call or the screenshot flag) | `demo-browser-tests-2026-12-16.txt` |
| Browser tests against Compose, including calls placed from the page | 13 passed, 1 skipped (screenshot flag) | `demo-browser-compose-2026-12-16.txt` |
| Real-provider override | Started; API read Google availability (16 slots), worker registered, no call placed | This entry |

An earlier Compose browser run had 12 passed and 1 failed: the test opened the newest booked call, which was a simulated one with different headings. The test now selects a measured call. Browser tests used installed Chrome because the Playwright browser download was not made.

Simulated calls prove local SIP, RTP, dispatch, agents, tools, interruption handling and traces. They do not measure speech recognition, the language model or provider latency, and they are not phone calls. The 30-call medians above are unchanged and were measured before these fixes.

**Still missing:** a verified phone call with caller ID, a provider-backed voice call on the fixed code, and the continuous recording. See `../BRIEF.md` for the unchanged acceptance requirements.
