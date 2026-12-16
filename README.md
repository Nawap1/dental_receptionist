# ClinicLine

An after-hours voice receptionist for a small dental clinic. It answers calls, stops when the caller talks over it, books appointments, refuses to give medical advice, and leaves the doctor a dashboard with every transcript, tool call and response time.

Portfolio project. **Bright Smile Dental is fictional and every patient is synthetic.**

![A measured booking call in the dashboard](docs/evidence/demo-trace.png)

## Try it for $0

You need Docker. No account, API key, `.env` file or phone number.

```sh
docker compose up --build
```

Open <http://127.0.0.1:3000>, choose **Test call**, and place a simulated call. If port 3000 is busy, run `WEB_PORT=3200 docker compose up --build` and open that port.

Or place all three calls from a terminal and check what each one saved:

```sh
python3 scripts/simulate_call.py
```

### What is real in the demo

| Real, running locally | Stand-in, labelled in the dashboard |
| --- | --- |
| SIP call, RTP audio, LiveKit room and agent dispatch | The caller sends tone codes that map to written lines, not speech |
| The three agents, handoffs, safety routing and interruption handling | Replies follow fixed rules, not a language model |
| Booking rules, the API and saved call traces | The receptionist's voice is a soft hum |
| | Calendar and Sheets are in memory and reset on restart |

The three calls already in the history are **sample calls**: measured calls from 19 September 2026 with their original timings, and with names, numbers and dates replaced. Calls you place are marked **simulated**, and their timings are never shown as provider performance. Microphone calls need the real providers.

The switch is `DEMO_MODE`, which `docker-compose.yml` sets to 1. In that mode no credential from `.env` reaches a container.

## Architecture

```mermaid
flowchart LR
    Sim[Call simulator<br/>demo only] -- SIP + RTP --> SIP
    Phone[Phone carrier<br/>not connected] -.-> SIP
    Mic[Browser microphone<br/>real providers] -- WebRTC --> LK
    subgraph Compose[Docker Compose: six services]
        SIP[livekit-sip] --> LK[livekit]
        LK <--> Redis[(redis)]
        LK <--> Agent
        subgraph Agent[agent]
            Front[Front desk] <--> Booking
            Front <--> Escalation
        end
        Agent -- tools --> API[api: FastAPI]
        Web[web: Next.js] --> API
        API --> DB[(SQLite traces)]
    end
    Agent -. real providers .-> AI[Azure Speech, OpenAI]
    API -. real providers .-> Google[Google Calendar, Sheets]
```

- **Front desk** greets the caller, answers questions from `clinic.yaml` and routes everything else.
- **Booking** offers up to two available slots and books, moves or cancels through the API. It never says something was saved until the API confirms it.
- **Appointment pricing** comes from `doctor_notes.appointment_fee` in `clinic.yaml`. The fictional clinic charges $150 at the visit. Procedure fees need separate confirmation from staff.
- **Escalation** handles anything clinical with fixed wording: no advice, emergency instructions, then a callback. No language model writes its replies.
- **Callback scheduling** saves a request, checks the doctor's calendar and asks the caller to choose an opening. The callback summary links to the same appointment in Today. The seeded Elena follow-up is a separate fictional reservation, outside the original measured call.
- The **API** owns every rule and every credential. Retrying a booking with the same request ID cannot book twice.
- The **dashboard** shows Today, Calls, Callbacks and Test call, and refreshes every three seconds.

Details: [tool contracts](docs/API.md), [trace schema and measurement definitions](docs/TRACE_SCHEMA.md).

## Measured performance

Medians across **30 completed calls with the real providers**, 19 to 22 September 2026: synthetic WAV and browser audio through Azure Speech and GPT-5.6 Luna, with the worker on one laptop. None was a phone-network call. [Raw report](docs/evidence/voice-metrics.txt).

| Stage | Median | Target | Samples | |
| --- | ---: | ---: | ---: | --- |
| Speech to final transcript | 494 ms | under 800 ms | 41 | Met |
| Language model, first token | **1,186 ms** | under 1,000 ms | 23 | **Missed by 186 ms** |
| Speech synthesis, first audio | 257 ms | under 500 ms | 83 | Met |
| Agent stops when interrupted | 114 ms | under 300 ms | 4 | Met, small sample |

- The cause of the slow first token is not established. The network path and the provider are both possible.
- Three early interruption samples are excluded because they used a timestamp that did not measure when audio stopped.
- The greeting is slow on a cold connection: 2,846 ms and 3,192 ms in the two LiveKit Cloud calls, against a two-second goal.
- These calls were made before the December 2026 fixes. They have not been re-measured.

## Use the real providers

1. Copy `.env.example` to `.env` and fill in Google, Azure Speech, OpenAI and your own LiveKit keys.
2. Seed the demo Sheet and Calendar.
3. Start the same six services with the override file:

```sh
docker compose -f docker-compose.yml -f docker-compose.live.yml up --build
```

OpenAI usage is billed to your key. Full steps, least-privilege Google access and provider checks: [docs/REAL_PROVIDERS.md](docs/REAL_PROVIDERS.md).

## Tests

None of these needs a key or an account.

```sh
uv run --directory agent pytest -q
uv run --directory api pytest -q
cd web
npx pnpm@11.19.0 install --frozen-lockfile
npx pnpm@11.19.0 build
npx playwright install chromium
npx playwright test
```

Playwright starts its own demo API and dashboard. To use an installed Chrome instead of the download, set `PLAYWRIGHT_CHANNEL=chrome`. To place simulated calls through the interface against a running stack:

```sh
E2E_TARGET=running API_TOKEN=clinicline-local-demo-not-a-secret npx playwright test dashboard demo simulated-call
```

[Checkpoint evidence](docs/evidence/CHECKPOINTS.md) keeps every result, including the failed ones.

## Known limitations

- **No real phone call has been verified.** Local SIP works end to end with the simulator, but no carrier or number is connected, and the SIP ports listen on this machine only. Every free route found needed a paid step, which this project does not take. See [phone status](livekit/TWILIO_SETUP.md).
- **Transfer to a doctor is untested on a phone line.** The transfer logic has unit tests only. The fallback is a recorded callback.
- **The demo does not test speech recognition or model quality.** It tests everything around them.
- **Caller ID is not identity.** Anyone calling from a patient's number is treated as that patient.
- **One clinic, one API process.** A lock in memory prevents double booking. A person editing Google Calendar at the same moment can still conflict with a booking.
- **Calendar and Sheets are two writes.** A failed second write is reported and repaired on retry, but nothing repairs it unattended.
- **The dashboard has no login.** It accepts local requests only. Do not put real patient data in it.
- Moving and cancelling by voice have tool tests but no recorded voice call.

## Scaling to many clinics

1. **Tenancy.** Map the called number to a clinic at dispatch. Scope every record, credential and API token to that clinic, and replace the shared token with per-user login.
2. **Booking.** Move scheduling to Postgres with a unique constraint on clinic, chair and slot. Calendar and Sheets become copies, updated from an outbox with retries. This removes the in-memory lock, so the API can run many copies.
3. **Voice.** Run agents as their own autoscaled pool, sized by concurrent calls. The current SIP media range has 21 ports, enough for a few calls at once. Give SIP a public address, TLS and SRTP, and restrict it to the carrier's networks.
4. **Latency.** Keep warm provider connections per region and alert on each stage's 95th percentile, not its median.
5. **Safety and privacy.** Verify patients beyond caller ID, set retention limits for transcripts, audit access, sign the required agreements with each provider, and test escalation against recorded, consented calls before any real clinic uses it.

## Repository

| Path | Contents |
| --- | --- |
| `agent/` | Voice worker, agents, tracing; `demo.py` holds the local stand-ins |
| `api/` | FastAPI tools, Google integration, trace store; `demo/` holds sample data and the call simulator |
| `web/` | Next.js 15 dashboard |
| `demo/` | Sample calls and call scripts shared by the API and the agent |
| `livekit/` | LiveKit and SIP configuration, phone status |
| `scripts/` | Seeding, simulated calls, provider smoke tests |
| `clinic.yaml` | Clinic name, hours, time zone and answers |
