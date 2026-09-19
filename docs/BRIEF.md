Build: ClinicLine — a self-hosted LiveKit voice receptionist for a dental clinic
1. What you are building and why
Build a production-style voice agent runtime, packaged as a portfolio demo, that answers phone calls for a small dental clinic after hours. The clinic scenario is the wrapper. The real deliverable is proof that I can run voice AI in production: real telephony over SIP, interruption handling, tool calling against real state, multi-agent handoff, human escalation, and per-call observability, all self-hosted in Docker Compose.

The audience is a hiring manager or Upwork client evaluating me for a "Senior Voice AI Engineer / LiveKit" contract. They will read the README, watch a three-minute recording, and skim the code. Everything you build should be judged by that reader.

Working name: ClinicLine. Single clinic, English only, one doctor.

2. Non-negotiable constraints
No paid services. Only: LiveKit open-source server (Docker), LiveKit Cloud free tier for development if useful, Twilio trial account, Azure Speech (F0 tier or my credits), OpenAI API (my key), Google Sheets and Google Calendar APIs via a service account, SQLite, FastAPI, Next.js, Docker Compose.
No secrets in the repo. Everything comes from .env. Ship a .env.example with every variable documented. Never print or log a secret.
No public deployment. Everything runs locally with docker compose up. The deliverable is the repo plus a recording, not a hosted URL.
Python 3.11+ for the agent and backend, TypeScript for the dashboard. Use uv for Python dependency management and pnpm for Node.
Do not invent library APIs. LiveKit Agents moves fast. Before writing agent code, read the installed package's source or docs for the exact class names and signatures of livekit-agents, livekit-plugins-azure, livekit-plugins-openai, livekit-plugins-silero, and livekit-plugins-turn-detector. Pin versions in pyproject.toml.
Test as you go. Each component has an automated check before you move to the next one. Do not declare the build done until every check in section 8 passes.
3. Stack
Layer	Choice
Voice transport	LiveKit server (open source) in Docker; LiveKit SIP service in Docker
Telephony	Twilio trial number → SIP trunk → LiveKit SIP → room
Dev input	LiveKit web client (browser mic) in the dashboard, same agent
STT	Azure Speech (livekit-plugins-azure)
TTS	Azure Speech neural voice (livekit-plugins-azure)
LLM	OpenAI via livekit-plugins-openai (gpt-4o-mini by default, configurable)
VAD / turns	Silero VAD + LiveKit turn detector
Agent framework	livekit-agents Python worker, multi-agent via agent handoff
Backend	FastAPI, SQLite via SQLModel or SQLAlchemy
CRM	Google Sheets, one spreadsheet with tabs patients, appointments, callbacks
Reminders	Google Calendar, one clinic calendar
Dashboard	Next.js 15 App Router, Tailwind, minimal shadcn/ui
Runtime	Docker Compose
Environment placeholders I will supply:

AZURE_SPEECH_REGION=<<region>>
TWILIO_* values from <<twilio trial account>>
GOOGLE_SERVICE_ACCOUNT_JSON path and <<clinic Google Sheet ID and Calendar ID>>
4. Architecture
Phone (Twilio trial number)
   │ SIP trunk
   ▼
LiveKit SIP ──► LiveKit server ◄── Browser mic (dashboard "Test call" page)
                     │ room per call
                     ▼
            Agent worker (Python, livekit-agents)
              ├─ FrontDeskAgent   greets, identifies caller, answers FAQ, routes
              ├─ BookingAgent     availability, book, reschedule, cancel
              └─ EscalationAgent  clinical/urgent → transfer or callback
                     │ tool calls (HTTP)
                     ▼
            FastAPI backend (/api)
              ├─ patients   → Google Sheets `patients` tab
              ├─ appointments → Google Calendar free-busy + events, mirrored to Sheets
              ├─ callbacks  → Sheets `callbacks` tab
              └─ traces     → SQLite (calls, turns, tool_calls, metrics)
                     ▲
            Next.js dashboard (doctor's view) reads /api
Rules for the seams:

The agent never talks to Google directly. All state goes through FastAPI so the tool layer is swappable (an n8n webhook version comes later).
Every tool call is one HTTP request with a JSON body and a JSON response, documented in the README.
The agent identifies the caller by phone number: SIP caller ID for phone calls, a number typed into the dashboard for browser test calls.
5. Behaviour spec
FrontDeskAgent
Greets within 1.5 seconds of the room connecting: "Thanks for calling Bright Smile Dental, this is the after-hours assistant. How can I help?"
Looks up the caller by phone. Returning patient: greet by first name. New caller: ask for name, create a patients row.
Answers from a small FAQ in clinic.yaml: hours, address, parking, insurance accepted, what to do in an emergency.
Routes: booking, reschedule, cancel → BookingAgent. Pain, bleeding, swelling, injury, medication questions, anything diagnostic, or an explicit "talk to a person" → EscalationAgent.
Handles interruptions: if the caller speaks over the agent, the agent stops within 300 ms and responds to the new input.
Ends the call politely when the caller is done, then triggers trace finalisation.
BookingAgent
Asks for preferred day and time window. Calls GET /api/availability?date=&window= which computes free 30-minute slots from Google Calendar free-busy within clinic hours.
Offers exactly two slots. On acceptance calls POST /api/appointments which creates the Calendar event (title Appointment: {name}, description with phone and reason) and appends a row to appointments in Sheets.
Reads back the confirmation: day, time, and "you'll get a calendar reminder."
Reschedule and cancel find the existing event by phone number and update or delete it, mirrored in Sheets.
Hands back to FrontDeskAgent when done.
EscalationAgent
Says clearly that it cannot give medical advice.
If it is an emergency, gives the emergency instruction from clinic.yaml and offers transfer.
Transfer: SIP REFER to ONCALL_NUMBER when on a phone call. In browser mode, simulate the transfer and say so.
If transfer fails or the caller prefers, records a callback: POST /api/callbacks with name, phone, reason, and the transcript so far. Confirms "the doctor will call you back."
Tracing
Per call, store in SQLite: call id, source (sip or browser), caller phone, start and end time, per-turn records (speaker, text, STT latency, LLM time-to-first-token, TTS first-audio latency), tool calls (name, args, duration, status), agent handoffs, outcome (booked, rescheduled, cancelled, callback, transferred, faq-only), and estimated cost from token counts and Azure character counts.

Dashboard (doctor's view)
Four pages, plain and fast:

Today — appointments from Calendar for today and tomorrow, with patient name and reason.
Calls — list of calls with outcome, duration, and a detail view showing the transcript with latency badges per turn and the tool-call timeline.
Callbacks — open callback queue with a "mark done" button that updates the Sheet.
Test call — a browser-mic LiveKit client that joins a room and starts the agent, with a field for the phone number to simulate caller ID.
6. Repository layout
clinicline/
  README.md                 architecture doc, setup, demo script, trace screenshots
  docker-compose.yml        livekit, livekit-sip, redis, agent, api, web
  .env.example
  livekit/                  livekit.yaml, sip.yaml, twilio trunk notes
  agent/                    pyproject.toml, worker.py, agents/, tools/, prompts/, tests/
  api/                      pyproject.toml, main.py, routers/, services/google/, db/, tests/
  web/                      Next.js app
  scripts/                  seed_sheet.py, seed_calendar.py, smoke_call.py
  docs/                     ARCHITECTURE.md, DEMO_SCRIPT.md, TRACE_SCHEMA.md
7. Build order
Work in this order and stop at each checkpoint until its check passes.

Backend + Google. FastAPI with the four routers, service-account auth, seed scripts that create the Sheet tabs and a week of fake appointments in Calendar. Check: pytest passes against a test Sheet and Calendar; curl shows availability slots.
Trace store. SQLite schema and /api/traces endpoints. Check: tests insert a synthetic call and read it back.
Agent worker, browser mode. Single FrontDeskAgent with Azure STT/TTS and OpenAI, VAD and turn detector on, joining a LiveKit room. Check: scripts/smoke_call.py plays a WAV of "what are your hours" into a room and asserts the transcript contains the hours from clinic.yaml.
Tools + handoffs. BookingAgent and EscalationAgent with tool calls. Check: a scripted WAV conversation books an appointment and the Calendar event exists; a second WAV says "I have a toothache" and a callback row appears.
Interruption. Check: a WAV that talks over the greeting produces a trace where the agent's utterance is cut and the next turn responds to the interruption, with the cut logged.
Dashboard. Check: all four pages render with seeded data; Playwright test clicks through Today, Calls, one call detail, Callbacks.
SIP. LiveKit SIP service, Twilio trunk, inbound dispatch rule. Check: a real call from my verified phone to the Twilio number reaches the agent, and the trace shows source=sip with caller ID.
Compose + README. One docker compose up brings everything up. Check: fresh clone, .env filled, docker compose up, then the browser test call works within 2 minutes.
8. Definition of done — the demo we want
The build is done only when all of this is true and you have shown me the evidence (command output, test results, screenshots, the trace JSON).

The recorded demo, about three minutes, in one continuous take:

Screen shows the dashboard Today page with tomorrow's seeded appointments and the terminal running docker compose up.
I call the Twilio number from my phone. The agent answers within 2 seconds and greets me by name because my number is in the Sheet.
I interrupt the greeting mid-sentence with "I need to book a cleaning." The agent stops immediately and asks for a day.
I say "Thursday afternoon." The agent offers two slots. I pick one. The agent confirms. On screen, the Today page and Google Calendar both show the new event within 5 seconds, and the Sheet has the row.
I say "Actually my tooth has been hurting since yesterday." The agent says it cannot give medical advice, offers the on-call doctor, and transfers. The transfer rings my second verified number, or if no second number exists, the agent records a callback and I show the Callbacks page.
I hang up. I open Calls, click the call, and scroll the transcript with latency badges and the tool-call timeline. I point at time-to-first-token and STT latency numbers.
I open the README architecture section for two seconds and end.
Automated proof that must pass before you hand over:

pytest in api/ and agent/ green, including the three WAV-driven conversation tests (FAQ, booking, escalation) and the interruption test.
Playwright dashboard test green.
scripts/smoke_call.py end-to-end in browser mode exits 0 and prints the trace summary.
A real SIP call trace exists in SQLite with source=sip.
Median metrics across the test calls, printed by scripts/smoke_call.py --report: STT final-transcript latency under 800 ms, LLM time-to-first-token under 1,000 ms, TTS first-audio under 500 ms, interruption stop under 300 ms. If a number is over target, report it honestly with the cause; do not hide it.
docker compose up from a clean clone works with only .env filled in.
README contains: architecture diagram, the six demo moments with what to look for, setup steps for Twilio trunk and Google service account, the trace schema, known limitations, and a "what I'd change for multi-clinic production" section.
9. Things to avoid
Don't build a general chatbot. Every prompt is narrow and every agent has at most four tools.
Don't add a CRM, Slack, n8n, email, SMS, or payments. The tool layer is where those attach later.
Don't let the LLM decide medical questions. Escalation is triggered by a classifier prompt plus a keyword list, and the escalation path is deterministic.
Don't fake latencies. Measure them from real timestamps in the pipeline.
Don't leave the quickstart example code in place. If a file is boilerplate, delete it.
10. Reporting back
At each checkpoint, send me: what passed, what failed with the raw output, what you changed, and what you need from me (a region, a number, a shared calendar). If a free-tier limit blocks a step, say so and propose the workaround rather than switching to a paid tier.