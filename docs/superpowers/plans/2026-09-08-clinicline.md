# ClinicLine implementation plan

**Goal:** Execute the supplied `docs/BRIEF.md` in its checkpoint order, with observed evidence before advancing.

**Architecture:** Local LiveKit/SIP/Redis, Python agent calling a single FastAPI boundary, Google Calendar as scheduling authority, Google Sheets as CRM, SQLite traces, and a Next.js doctor dashboard. No public app deployment, paid upgrade, unrelated account access, or invented measurements.

**Execution:** Inline, following test-driven development. The user's supplied architecture and explicit build authorization are the design baseline. The repository is empty; work starts on `codex/clinicline` in the supplied workspace.

## 1. Backend + Google (passed 2026-09-17)

- [x] Read brief, inspect repository/toolchain, verify browser identity.
- [x] Create dedicated unbilled Google project; prepare service account and demo-only Sheet/Calendar access.
- [x] Add failing `api/tests/test_backend.py` checks for 30-minute availability, overlap, closed days, time zones, invalid inputs, booking/retry/conflict, reschedule/cancel, and callbacks.
- [x] Implement `api/config.py`, `api/models.py`, `api/services/slots.py`, `api/services/google.py`, `api/services/clinic.py`, and `api/main.py`.
- [x] Add `scripts/seed_sheet.py` and `scripts/seed_calendar.py`; protect unrelated resources by requiring dedicated demo markers before writes.
- [x] Run `uv run --project api pytest api/tests`; retain raw output in `docs/evidence/`.
- [x] Run explicit live Google test against demo Sheet and Calendar, then curl real availability. Do not advance without this check.

Booking writes use caller-supplied UUID request IDs as deterministic Calendar event IDs. Calendar commits before the Sheet mirror; return a clear retriable partial-write error rather than claiming success. Retries reconcile the same event. A single-process lock serializes this demo's booking writes; external Calendar editors remain a documented race.

## Subsequent checkpoints (only after the preceding check passes)

2. SQLite call/turn/tool/metric/handoff trace records and insert/read tests.
3. Install and inspect pinned LiveKit plugin source; implement FrontDesk browser worker and real WAV FAQ smoke test.
4. Booking/Escalation handoffs and bounded tools; real WAV booking and callback tests verified in Google.
5. Measure real interruption timing with overlapping WAV input; preserve interruption events.
6. Build four Next.js 15 pages and real Playwright navigation checks.
7. SIP configuration, inbound dispatch, real verified-phone call with caller ID trace.
8. Full Compose clean-clone startup, report medians, README/demo evidence, continuous recording.

## Known requirements to resolve with evidence

- SIP requires internet-reachable signaling and RTP; a localhost-only server is unreachable by Twilio. Keep local app private; obtain an explicitly approved network route or discuss the allowed Cloud development option at checkpoint 7.
- A phone number cannot receive a Calendar invitation. Use a clinic event reminder and honest wording unless the user supplies an approved recipient mechanism.
- Azure F0 availability, Twilio trial eligibility, OpenAI usable key/credit and Google service-account authorization must be verified in owner-controlled services.
- Real phone participation, second verified number and recording are manual evidence gates, not synthetic test substitutes.

Checkpoints 1–6 passed. The dashboard has real Calendar data, call traces, callback completion, and browser microphone calling; five Playwright checks passed plus four against the built standalone server. Latest browser trace: `95cc33f1-c577-49fb-a3a3-89cd5e404308`. User-selected GPT-5.6 Luna remains configured. Current LLM first-token median is 1,186 ms, above target. Next: checkpoint 7 real SIP; then full Compose and continuous recording. See `docs/evidence/CHECKPOINTS.md` for current proof and pending requirements.
