# Real-provider setup

The demo needs none of this. These steps connect Google Calendar and Sheets, Azure Speech and OpenAI to the same six services. Use only a fictional clinic and synthetic patients.

**What can cost money.** OpenAI calls are billed to your key. Azure Speech F0, Google Sheets and Google Calendar were free for this project when checked in September 2026. No step here rents a phone number.

## 1. Google Calendar and Sheets

1. Copy `.env.example` to `.env`, set it to mode `600` and fill the backend variables. Generate an `API_TOKEN` using the command in `.env.example`. Keep `.env` local.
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

## 2. Azure Speech, OpenAI and LiveKit

1. Create an Azure Speech resource on the **F0** tier. Set `AZURE_SPEECH_KEY` and `AZURE_SPEECH_REGION`.
2. Set `OPENAI_API_KEY`. `OPENAI_MODEL` defaults to `gpt-5.6-luna`, the model measured here.
3. Set `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` to your own long random values. They protect the local LiveKit server; no LiveKit account is needed.

## 3. Seed the clinic

```sh
uv sync --project api --frozen
uv run --project api python scripts/seed_sheet.py
uv run --project api python scripts/seed_calendar.py
```

Both scripts refuse resources whose titles do not start with `ClinicLine Demo`. Seeding again reuses the same event IDs.

## 4. Start

```sh
docker compose -f docker-compose.yml -f docker-compose.live.yml up --build
```

Or uncomment `COMPOSE_FILE` in `.env`, after which plain `docker compose up` starts the real providers. The first build downloads the turn-detection model. A missing variable stops Compose with its name.

The sidebar says **Live providers**, and Test call uses your microphone. Call traces are kept in the `call-traces` volume, separate from the host's `.data/traces.db`. On Linux, the mounted Google credential must be readable by container user 10001.

## Run on the host instead

```sh
uv sync --project agent --frozen
uv run --directory agent python -m livekit.agents download-files
docker compose -f docker-compose.yml -f docker-compose.live.yml up -d --wait redis livekit livekit-sip
uv run --directory api uvicorn main:app --host 127.0.0.1 --port 8000 --no-access-log
uv run --directory agent python worker.py dev
npx pnpm@11.19.0 --dir web install --frozen-lockfile && npx pnpm@11.19.0 --dir web dev
```

Each of the last three commands needs its own terminal. The API and worker read the root `.env`. The worker refuses to start in demo mode against a live API.

## Checks that use the providers

```sh
CLINICLINE_LIVE_GOOGLE=1 uv run --directory api pytest -m live_google -s -q
uv run --project agent python scripts/prepare_audio.py
CLINICLINE_LIVE_VOICE=1 CLINICLINE_LIVE_TRANSPORT=1 uv run --directory agent pytest -q -s
uv run --project agent python scripts/smoke_call.py --scenario booking
uv run --project agent python scripts/smoke_call.py --report
cd web && E2E_TARGET=running RUN_BROWSER_VOICE_TEST=1 npx playwright test
```

These write synthetic rows to the demo Sheet and Calendar and use OpenAI and Azure allowance. `--report` prints the medians in the README and counts only calls made with the real providers.

## Phone calls

No phone number is connected. [TWILIO_SETUP.md](../livekit/TWILIO_SETUP.md) records why, and what a verified phone call still needs.
