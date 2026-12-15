# ClinicLine

A local voice receptionist portfolio demo for **Bright Smile Dental**, a fictional single-doctor clinic. The intended proof is real SIP audio, interruptions, agent handoffs, Google-backed scheduling, human escalation and measured call traces.

**Build status: checkpoints 1–6 passed; checkpoint 7 is partial.** Real Google state, durable traces, four WAV conversations and the browser dashboard are verified. Local SIP signaling, caller-ID handling and guarded transfer logic are ready, but no real phone call has been verified. Twilio requires a funded upgrade. The approved LiveKit Cloud Build account is created; its free-number banner conflicts with a paid rental confirmation, so no number was rented. Full six-service Compose and the continuous recording remain unfinished. See [checkpoint evidence](docs/evidence/CHECKPOINTS.md) and the [original brief](docs/BRIEF.md).

## Architecture

```mermaid
flowchart TD
    Phone[Phone: awaiting a verified route] -.-> Provider[SIP provider: free number unresolved]
    Provider -.-> SIP[Local LiveKit SIP]
    SIP --> LK[Local LiveKit server]
    Browser[Dashboard browser microphone] --> LK
    LK --> Front[FrontDeskAgent]
    Front --> Booking[BookingAgent]
    Front --> Escalation[EscalationAgent]
    Booking --> Front
    Escalation --> Human[On-call transfer or callback]
    Front & Booking & Escalation --> API[FastAPI tool boundary]
    API --> Calendar[Google Calendar: scheduling authority]
    API --> Sheets[Google Sheets: patients, appointments, callbacks]
    API --> DB[SQLite: call traces]
    Dashboard[Next.js doctor dashboard] --> API
```

The API/Google boundary and trace store are implemented. Python business logic lives in `api/services/clinic.py`; `api/services/google.py` is the Google REST boundary. The agent never accesses Google directly. Trace schema and HTTP contracts are in [TRACE_SCHEMA.md](docs/TRACE_SCHEMA.md).

## Backend setup

Requires Python 3.11–3.13 and `uv`. Dependencies and their transitive versions are pinned in `api/pyproject.toml` and `api/uv.lock`.

1. Copy `.env.example` to `.env` and fill the backend variables. Generate an `API_TOKEN` using the command in `.env.example`. Keep `.env` local.
2. Create a dedicated Google Cloud project with no billing account. Enable Google Sheets API and Google Calendar API.
3. Create a `clinicline-runtime` service account with **no project IAM roles**. Choose one approved authentication method below and set `GOOGLE_SERVICE_ACCOUNT_JSON` to the credential file's absolute path. Restrict the file to mode `600`.
4. In the owner's Google account, create a spreadsheet named `ClinicLine Demo — CRM` and a secondary calendar named `ClinicLine Demo — Appointments`. Set the calendar timezone to match `clinic.yaml` (default: Asia/Kathmandu). Do not use the owner's primary calendar.
5. Share only this Sheet with the service-account email as **Editor**, and only this Calendar as **Make changes to events**. The runtime does not need sharing administration, Drive-wide access, Gmail, domain-wide delegation, or project Editor.
6. Set `GOOGLE_SHEET_ID` from the Sheet URL and `GOOGLE_CALENDAR_ID` from Calendar settings → Integrate calendar. Set the actual ID, not `primary`.

For environments permitting JSON keys, download the service-account key into ignored `.secrets/google-service-account.json`. If Google blocks key creation, keep the policy enabled and use Google's supported **service-account impersonation** flow:

- Enable the Service Account Credentials API in the dedicated project.
- With approval, grant the owner account **Service Account Token Creator on the individual `clinicline-runtime` service account**, not on the whole project.
- Use a project-specific `CLOUDSDK_CONFIG` directory under `.secrets/` to avoid replacing other projects' local logins. Run the following after replacing the service-account email with the one shown in your console:

```sh
export CLOUDSDK_CONFIG="$PWD/.secrets/gcloud"
gcloud auth application-default login --disable-quota-project --impersonate-service-account=SERVICE_ACCOUNT_EMAIL
```

Set `GOOGLE_SERVICE_ACCOUNT_JSON` to the resulting `.secrets/gcloud/application_default_credentials.json` file. It contains a sensitive source refresh credential and must remain private even though the service-account access tokens are short-lived. The backend accepts only service-account or impersonated-service-account credential types; it does not fall back to the owner's personal Google identity. Use only credential files produced by Google's approved flow. This method retains the service-account boundary and the same demo-only Sheet/Calendar sharing. Disabling the explicit quota-project field avoids requiring a project-level quota permission on the otherwise unprivileged service account.

From the repository root:

```sh
uv sync --project api --frozen
uv run --project api python scripts/seed_sheet.py
uv run --project api python scripts/seed_calendar.py
uv run --directory api uvicorn main:app --host 127.0.0.1 --port 8000 --no-access-log
```

The scripts require both resource titles to start with `ClinicLine Demo`. They create table headers and synthetic patients, then two appointments on each open day in the next seven days. Re-running uses deterministic Calendar event IDs. Existing personal resources are not seed targets.

Swagger UI is at `http://127.0.0.1:8000/docs`; use its Authorize button with the local token. `/health` checks process liveness only. It does not certify Google access.

```sh
uv run --directory api pytest -q
CLINICLINE_LIVE_GOOGLE=1 uv run --directory api pytest -m live_google -s -q
```

The first command explicitly skips live Google writes. The second must pass before checkpoint 2 starts; it fails when configuration is missing. It books a synthetic appointment, verifies Calendar and Sheets, retries without duplication, reschedules, cancels and verifies the cancelled mirror, then creates and completes a callback. Synthetic CRM rows remain as evidence. It sends no invitations.

To curl availability without displaying the token (run after starting the backend):

```sh
uv run --project api python scripts/check_availability.py
```

## Initial voice checkpoint

On 2026-09-19 the user supplied an OpenAI key locally and selected **GPT-5.6 Luna**, replacing the original GPT-4o mini default. Model discovery, a real generation request and the complete FAQ voice call passed. Set `OPENAI_MODEL=gpt-5.6-luna`; the worker uses `reasoning_effort="none"` for short voice replies. The key remains only in ignored `.env`. No purchase or account upgrade was made. [Official model documentation](https://developers.openai.com/api/docs/models/gpt-5.6-luna).

Azure Speech `clinicline-speech-nawap` was created with explicit approval in Central India on **Free F0**. Real TTS generated the synthetic FAQ WAV, and real STT recognized it. This validates Azure access, not the whole agent.

The current Compose file runs **LiveKit, LiveKit SIP and Redis**. Published ports are bound to 127.0.0.1; Redis has no host port. API, worker and dashboard still run on the host. This is not the final six-service Compose deliverable, and the loopback SIP service cannot receive an Internet phone call.

```sh
uv sync --project agent --frozen
uv run --directory agent python -m livekit.agents download-files
docker compose up -d --wait
# In one terminal, start the API using the backend command above.
# In another, after configuring all provider keys:
uv run --directory agent python worker.py dev
# From the repository root:
uv run --project agent python scripts/prepare_audio.py
uv run --project agent python scripts/smoke_call.py
uv run --project agent python scripts/smoke_call.py --report
```

The smoke check publishes 16 kHz PCM into a real room, requires the expected transcript and outcome, captures received audio, then requires a finalized SQLite trace. Ordinary calls require complete playout; the interruption case requires a cut greeting and a correct answer to the overlapping question. Missing credentials, missing audio, missing final trace and zero report samples fail explicitly. The current regression run passed **20 checks**; its interruption check started during a greeting pause and failed to establish overlap. After moving injection into a currently voiced frame, the focused rerun passed with **246 ms at the caller**, **115 ms at the worker sink**, and a **1,449 ms greeting**. Both results are retained in the checkpoint evidence. Current medians across 30 completed calls, including two Cloud transport FAQs: STT **494 ms**, LLM first token **1,186 ms**, TTS first audio **257 ms**. The September 22 Cloud FAQ passed, but its first-name greeting took **2,846 ms**, over the 1.5-second behavior and two-second recording targets. LLM latency exceeds the 1,000 ms target; its network/provider cause is not established. Classification adds separate routing delay. Historical diagnostic calls remain in SQLite; unlabelled interruption measurements are explicitly counted and excluded from the corrected sink-timing median.

The worker has FrontDesk, Booking and Escalation agents. FrontDesk looks up the caller, saves a supplied name and routes scheduling. A lookup completed within 600 ms puts the returning patient's first name in the opening greeting; a slower lookup falls back to a prompt greeting and later identification. Booking offers two real slots and uses the API for booking, rescheduling and cancellation. Clinical keywords plus a separate strict classifier route to Escalation, which has conversational generation disabled: refusal, emergency instructions, consent, callback confirmation and browser transfer simulation use fixed speech. A classifier failure also routes to escalation. Callback transcripts retain the clinical utterance. SIP callers use the actual participant kind and caller-ID attribute. Transfers require explicit choice, a configured target and a confirmed successful REFER result; otherwise the agent offers a callback. These SIP paths have unit checks but still need real phone evidence. New completed calls include cost estimates from real conversational/classifier tokens and speech usage, with zero marginal Azure F0 rates; see [measurement and pricing definitions](docs/TRACE_SCHEMA.md).

Run the provider-backed conversation suite with local API, LiveKit and worker already running:

```sh
CLINICLINE_LIVE_VOICE=1 CLINICLINE_LIVE_TRANSPORT=1 uv run --directory agent pytest -q -s
uv run --project agent python scripts/smoke_call.py --scenario booking
uv run --project agent python scripts/smoke_call.py --scenario escalation
uv run --project agent python scripts/smoke_call.py --scenario interruption
```

These write only fixed synthetic demo identities. Booking verifies the event directly in Calendar and its Sheet mirror; escalation verifies a callback row containing the actual recognized toothache statement and refusal. Each call must record both its handoff and return to FrontDesk. `agent.*` trace entries measure SDK tool execution; unprefixed entries measure individual API requests, including startup lookup. Failed/uncertain writes preserve request IDs and report failure instead of claiming success. Callback wording promises a recorded request, not a guaranteed clinical response.

`uv run --directory agent pytest -q` checks the real SDK history-to-trace mapping. `CLINICLINE_LIVE_TRANSPORT=1 uv run --directory agent pytest -q -s` additionally exchanges real synthetic audio between two local RTC participants. This transport check requires no model calls and is not the FAQ conversation check. [Installed API evidence](docs/evidence/LIVEKIT_API_CHECK.md) records the pinned versions and relevant source contracts.

## Dashboard

Next.js **15.5.25**, React **19.3.0**, TypeScript **5.9.3**, Tailwind 4 and minimal shadcn components. TypeScript 7 lacks the compiler API Next.js 15 expects, so it is not used. Node 26.7.0 and pnpm 11.19.0 were verified locally. All package versions and the pnpm lockfile are pinned.

With API, LiveKit and the worker running:

```sh
pnpm --dir web install --frozen-lockfile
pnpm --dir web dev
# Open http://127.0.0.1:3000
pnpm --dir web exec playwright install chromium
pnpm --dir web test tests/dashboard.spec.ts
# prepare_audio.py also creates the padded fake-microphone WAV:
uv run --project agent python scripts/prepare_audio.py
RUN_BROWSER_VOICE_TEST=1 pnpm --dir web test
pnpm --dir web build
```

The tests require the seeded demo resources and a prior successful booking WAV trace. They create only synthetic appointments and callbacks. The voice check uses Chromium's synthetic microphone, detects nonzero received audio, requires the exact configured hours, hangs up, and verifies a finalized browser trace. It does not capture the owner's microphone. Five checks passed, followed by four navigation/state/security checks against the built standalone server. Raw output: [dashboard tests](docs/evidence/dashboard-tests.txt), [production tests](docs/evidence/dashboard-production-tests.txt), [production build](docs/evidence/dashboard-build.txt), [browser trace JSON](docs/evidence/browser-call-trace.json).

- **Today:** current day and tomorrow in the clinic timezone, or a selected two-day window. Calendar data refreshes every three seconds while visible. A new real booking appeared within five seconds without reloading.
- **Calls:** paginated history, transcript with measured latency badges, interrupted turns, chronological tools/handoffs, and usage/cost estimates. Missing measurements remain absent or explicitly labelled.
- **Callbacks:** oldest open request first; Mark done saves to Sheets before removing the row. Tests independently verified the saved Sheet status.
- **Test call:** browser microphone with echo cancellation, room-scoped five-minute join token, automatic named-agent dispatch, audible output, live transcript, and cleanup on hang-up or navigation.

The web server reads the root ignored `.env`; `API_TOKEN` and provider secrets never use `NEXT_PUBLIC_`. Server actions validate IDs and phone numbers. Tokens permit microphone publication only, no room administration or identity changes. `LIVEKIT_BROWSER_URL` must be reachable by the browser; the worker's `LIVEKIT_URL` may later use an internal Docker hostname. All pages are dynamic so private records are not embedded in static build output. Keep the server bound to loopback: this demo has no user login and rejects non-loopback Host headers.

![Today with synthetic appointments](docs/evidence/dashboard-today.png)

![A real booking transcript and activity timeline](docs/evidence/dashboard-trace.png)

## Tool HTTP contracts

Every protected route uses `Authorization: Bearer <API_TOKEN>`. Request bodies are JSON and unknown fields are rejected. The POST availability counterpart resolves the brief's GET availability requirement and JSON-body tool-call requirement. GET routes remain available to the dashboard.

| Method and path | Input | JSON response |
|---|---|---|
| GET `/api/patients` | Query `phone` in E.164 form | Patient or `null` |
| POST `/api/patients/lookup` | `{phone}` | Patient or `null`; JSON tool counterpart |
| POST `/api/patients` | `{phone, name}` | Saved patient with `created_at` |
| GET `/api/availability` | Query `date=YYYY-MM-DD`, `window=any\|morning\|afternoon` | `{timezone, slots: [{start, end}]}` |
| POST `/api/availability` | `{date, window}` | Same slot result |
| GET `/api/appointments` | Optional `date`, `days` (1–366, default 2), `phone` | ClinicLine events in that range |
| POST `/api/appointments/search` | `{phone, date, days: 1–366}` | Caller-filtered appointments; JSON tool counterpart |
| POST `/api/appointments` | `{request_id: UUID, phone, name, reason, start: RFC3339}` | `{id, phone, name, reason, start, end, status}` |
| PATCH `/api/appointments/{id}` | `{phone, start: RFC3339}` | Updated appointment |
| DELETE `/api/appointments/{id}` | `{phone}` | Cancelled appointment |
| GET `/api/callbacks` | None | Open callback rows |
| POST `/api/callbacks` | `{request_id: UUID, name, phone, reason, transcript}` | Callback with `id`, `status`, `created_at` |
| PATCH `/api/callbacks/{id}` | `{status: "done"}` | Updated callback |

`morning` ends at noon; `afternoon` begins at noon in clinic time. Slots last 30 minutes, stay inside clinic hours, exclude the past and any overlapping busy intervals. Returning patient lookup requires an exact E.164 phone number; URL-encode `+` in queries.

Booking uses the request UUID as the Calendar event ID. Reuse the same body and ID after a transport or mirror error. Reusing an ID with different data returns 409. Calendar is written before its Sheet mirror; a mirror failure returns HTTP 503 with `calendar_committed: true` and the event ID. Never tell a caller that booking failed or start a new booking solely because the mirror is pending. The same request repairs it. Cancellation saves a recovery row before deleting the event. Rescheduling uses `If-Match` when Google supplies an ETag.

Google response contents and credentials are excluded from error messages. Sheets writes use `RAW`, so caller-provided text cannot execute spreadsheet formulas. Access logging is disabled in the startup command to keep caller-phone query strings out of logs.

## Telephony setup (phone proof pending)

Current account evidence and remaining setup are recorded in [TWILIO_SETUP.md](livekit/TWILIO_SETUP.md). The authenticated Twilio trial has 75 voice minutes, but its Elastic SIP page requires adding funds. Its new-trial rules also block `Dial/Sip`, `Stream` and `Refer`; the advertised minutes do not enable this LiveKit route. No upgrade was made.

The owner approved free LiveKit Cloud development transport and its dedicated project key. **ClinicLine Demo** is on the $0 Build plan, with observability disabled and the agent still running locally. Private Cloud credentials, an individual-room `clinicline-inbound` dispatch rule and an actual Cloud RTC FAQ call are verified. The Cloud call's greeting was **3,192 ms**, above the two-second goal; measured TTS first audio was **1,664 ms**. LiveKit advertises one included US local number and 50 inbound minutes, but this account's rental confirmation explicitly shows $1/month and $0.01/minute. The owner reaffirmed strictly free phone service. That conflict remains unresolved, and no number has been rented or assigned to the rule. LiveKit's own numbers do not support transfer, so this route uses the callback path.

A self-hosted SIP endpoint must be reachable by the telephone provider. The local SIP service answers a real TCP `OPTIONS` request with `200 OK`, but its loopback signaling and RTP ports are not Internet-reachable. An approved cloud phone call would prove cloud transport with the local agent; it would not establish the final self-hosted SIP route. Dashboard and API remain local. Full Compose packaging follows the real phone checkpoint.

## Demo recording acceptance (not recorded)

1. Show Today with tomorrow's seeded appointments and the complete Compose stack running.
2. Call the trial number; observe caller-ID patient lookup and greeting in under two seconds.
3. Interrupt with a cleaning request; observe speech stop and booking handoff.
4. Choose one of two Thursday-afternoon slots; show matching Calendar, Today and Sheets changes.
5. Ask about tooth pain; observe the medical-advice boundary, then an approved transfer or a persisted callback.
6. Hang up, open the call transcript/tool timeline with measured latency badges, then show architecture.

## Known limitations and remaining proof

- Browser FAQ, booking, callback, interruption audio, handoffs and matching Google state are verified. Voice reschedule/cancel paths have API and tool checks but no dedicated WAV proof yet. Dashboard navigation, real browser microphone audio, callback completion in Sheets, and automatic appointment refresh are verified. SIP remains unverified. Default backend tests use mock Google boundaries; explicit live checks supply separate external-state evidence.
- Immediate barge-in disables LiveKit's three-second echo warmup and false-interruption resume. Browser microphone clients must enable echo cancellation. A short noise classified as speech can stop playback; the PCM test does not prove echo handling on every microphone or phone.
- Single-process locking serializes this API's writes. Google Calendar does not provide atomic slot reservation; an external calendar editor can race a booking. Do not run multiple API workers with this design.
- Calendar and Sheets cannot commit atomically. Retriable partial-write responses recover mirrors; there is no unattended reconciliation worker yet.
- Caller ID is a demo lookup mechanism, not strong identity verification. Do not attach real patient records to this portfolio instance.
- The default clinic schedule is fictional. Address, parking and insurance are honest demo statements, not invented clinic facts. Adjust `clinic.yaml` for an approved real scenario.
- The event has a clinic Calendar popup reminder. A caller identified only by phone cannot receive a personal Calendar reminder. No email/SMS delivery or invitation is implemented or promised.
- Existing FastAPI/Starlette test helpers emit two upstream deprecation warnings. They are kept visible in the test output.
- Google API, Azure F0, OpenAI allowance and Twilio trial availability are external prerequisites. No paid fallback is authorized.

## What I'd change for multi-clinic production

Use tenant-scoped authentication and verified patient identity, a transactional scheduling database with unique slot reservations, and an outbox to reconcile Calendar/CRM writes. Replace the process lock with database transactions. Add tenant-specific provider credentials, data retention controls, access auditing, reliable callback ownership and monitoring backed by real SLO measurements. Provision and secure a supported SIP network endpoint, load-test calls, and evaluate routing and escalation with recorded consented fixtures before handling real clinic data.

## References checked

- [Google Calendar event insertion](https://developers.google.com/workspace/calendar/api/v3/reference/events/insert)
- [Google Calendar free/busy query](https://developers.google.com/workspace/calendar/api/v3/reference/freebusy/query)
- [Google Sheets append and input options](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values/append)
- [LiveKit self-hosted SIP requirements](https://docs.livekit.io/transport/self-hosting/sip-server/)
- [Google local service-account impersonation](https://docs.cloud.google.com/docs/authentication/use-service-account-impersonation)
