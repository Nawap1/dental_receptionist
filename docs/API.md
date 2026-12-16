# Tool HTTP contracts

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
| GET `/api/callbacks` | None | Open requests with `scheduled` (Calendar appointment or null) and `calendar_checked` |
| POST `/api/callbacks` | `{request_id: UUID, name, phone, reason, transcript}` | Saved callback with `id`, `status`, `created_at` and up to two open `slots` on the next available day within a week |
| POST `/api/callbacks/{id}/schedule` | `{phone, start: RFC3339}` | Doctor callback appointment after the caller chooses a slot |
| PATCH `/api/callbacks/{id}` | `{status: "done"}` | Updated callback |
| GET `/api/status` | None | `{mode: "demo"\|"live", simulator: bool}`; the dashboard's only source for demo labels |
| GET `/api/demo/scenarios` | None | Scripted callers. Demo mode only, 404 otherwise |
| POST `/api/demo/calls` | `{scenario: "faq"\|"booking"\|"escalation"}` | 202 with the running call; 409 while one is running; 503 without the SIP service |
| GET `/api/demo/calls/{id}` | None | `{state, events, trace_id, error}` |

`morning` ends at noon; `afternoon` begins at noon in clinic time. Slots last 30 minutes, stay inside clinic hours, exclude the past and any overlapping busy intervals. Returning patient lookup requires an exact E.164 phone number; URL-encode `+` in queries.

Booking uses the request UUID as the Calendar event ID. Reuse the same body and ID after a transport or mirror error. Reusing an ID with different data returns 409. Calendar is written before its Sheet mirror; a mirror failure returns HTTP 503 with `calendar_committed: true` and the event ID. Never tell a caller that booking failed or start a new booking solely because the mirror is pending. The same request repairs it. Cancellation saves a recovery row before deleting the event. Rescheduling uses `If-Match` when Google supplies an ETag.

Google response contents and credentials are excluded from error messages. Sheets writes use `RAW`, so caller-provided text cannot execute spreadsheet formulas. Access logging is disabled in the startup command to keep caller-phone query strings out of logs.

The callback request remains open until staff mark it done. Asking for a callback saves the reason and transcript first. Only a separate, explicit time choice creates an event. The API checks the caller, rechecks availability and uses one stable event ID per callback. Calendar and its appointment mirror contain the label “Doctor callback” without the clinical concern. The callback list reads the scheduled time from Calendar, so moves and cancellations are reflected there. If Calendar is unavailable, the request remains visible without a confirmed time.

A date outside the supported calendar range returns 422. `POST /api/traces` returns 409 when the trace's `origin` does not match the API's mode, so demo and measured calls can never share a store.

Trace routes are described in [TRACE_SCHEMA.md](TRACE_SCHEMA.md).
