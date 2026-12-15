# Real phone-call gate

> **December 2026:** nothing here has changed and no number was rented. The demo stack now places a simulated call over the local SIP service, with its own trunk, dispatch rule and caller ID. That proves the local SIP path. It is not a phone call.

Status on 2026-09-22: **local SIP prepared; real phone call not verified**. No paid service or account upgrade is authorized.

## Twilio account result

The owner signed in. The actual trial dashboard shows 75 voice minutes for a 30-day trial. Opening Elastic SIP Trunking shows an upgrade gate requiring funds. [Twilio's SIP limits](https://www.twilio.com/docs/sip-trunking/scale-and-limits) confirm that new-trial SIP requires an upgraded account. [New-trial voice restrictions](https://www.twilio.com/docs/usage/trials/try-out-voice) also block `Dial/Sip`, `Stream` and `Refer`, so forwarding through a TwiML app is not a free workaround for this account. No credentials were copied, trunk created or upgrade made.

## Approved LiveKit Cloud development route

The owner approved free LiveKit Cloud setup and signup terms. **ClinicLine Demo** was created on Build; billing shows a $0 next invoice. Agent observability is disabled, and no agent was deployed. The application, API and agent remain local.

[LiveKit pricing](https://livekit.com/pricing) and its [phone-number documentation](https://docs.livekit.io/telephony/start/phone-numbers/) advertise one included US local number and 50 inbound minutes per month. The authenticated rental dialog repeats the free-first-number banner, but its final confirmation explicitly states a $1 monthly charge plus $0.01 per minute. The account's $0 current invoice does not resolve that future-charge language. Rental was not confirmed.

The owner reaffirmed **strictly free phone service** and approved a dedicated project credential. The `clinicline-local-worker` key is saved only in ignored `.env` as `LIVEKIT_CLOUD_URL`, `LIVEKIT_CLOUD_API_KEY` and `LIVEKIT_CLOUD_API_SECRET`. The original local transport settings are preserved. A signed API request succeeded (`livekit-cloud-auth.json`), and the `clinicline-inbound` dispatch rule was created and read back (`livekit-cloud-dispatch.json`). It places callers in separate rooms and explicitly dispatches agent `clinicline`; it has no assigned number.

A real FAQ WAV traversed Cloud RTC to the local worker and returned complete audio, exact clinic hours and finalized browser trace `17c8525f-ffdd-434b-ab9c-f5222c2aa926`. See [raw Cloud call evidence](../docs/evidence/livekit-cloud-faq.txt). This proves Cloud WebRTC, not SIP or PSTN. Its 3,192 ms greeting exceeded the two-second target, with 1,664 ms measured TTS first-audio latency; the provider/network cause is not established.

No number was rented. Only resume rental after confirming the account's actual $0 allocation. The [Build plan allowance is a hard cap](https://docs.livekit.io/deploy/admin/quotas-and-limits/), including one local number and 50 inbound minutes, but that documentation has not resolved the conflicting final UI wording. The free account exposes community support rather than an email support link.

Run the Cloud development worker from the repository root in a separate terminal. The subshell preserves the local transport environment, and dev mode chooses an available health port. `ONCALL_NUMBER` stays empty because [LiveKit Phone Numbers does not support forwarding through TransferSIPParticipant](https://docs.livekit.io/telephony/start/phone-numbers/).

```sh
(
  set -a
  . ./.env
  set +a
  LIVEKIT_URL="$LIVEKIT_CLOUD_URL" LIVEKIT_API_KEY="$LIVEKIT_CLOUD_API_KEY" \
    LIVEKIT_API_SECRET="$LIVEKIT_CLOUD_API_SECRET" ONCALL_NUMBER= \
    uv run --directory agent python worker.py dev
)
```

For the Cloud FAQ check, use the same environment prefix with `uv run --project agent python scripts/smoke_call.py --scenario faq` in another terminal. The dashboard continues to use local LiveKit unless explicitly configured otherwise.

## Local SIP implementation and evidence

- Compose starts pinned LiveKit, SIP v1.15.0 and Redis images. SIP shares LiveKit's network namespace for Docker Desktop. All published ports bind to `127.0.0.1`; Redis is internal.
- A TCP SIP `OPTIONS` request returned `200 OK` with the matching call ID. Raw evidence: [sip-signaling-check.txt](../docs/evidence/sip-signaling-check.txt). This is signaling readiness, not a phone audio call.
- The worker requires a real SIP participant kind before using `sip.phoneNumber`; ordinary browser attributes cannot create a SIP trace. Invalid caller IDs are rejected. An inbound trunk and dispatch rule are still required.
- A fast patient lookup includes the first name in the opening greeting. After 600 ms the agent starts a generic greeting and finishes identification later. Cold provider latency can therefore prevent a first-utterance name greeting; that requirement still needs the actual phone check.
- `ONCALL_NUMBER` is optional and must be an approved E.164 destination. Without it, SIP offers a callback. With it, explicit transfer choice invokes REFER with a bounded timeout. Only a confirmed successful status sets `transferred`; failure offers callback without recording one until consent. Browser transfer wording stays explicitly simulated.
- Finalization waits for an in-flight transfer before writing the trace. Other SIP endings remove only the caller's participant. Unit checks cover identity, consent, transfer result/cancellation, hangup errors and populated-history source preservation. They do not substitute for a telephone receipt.

## Remaining phone proof

1. Resolve the approved free number's pricing, then assign that number to the existing `clinicline-inbound` dispatch rule. Cloud credentials, local worker connectivity and the rule are already verified. Keep recording/observability disabled and use callbacks because this provider's numbers do not support REFER.
2. Confirm the owner-controlled calling number and seed its approved demo patient name. Have the owner call the number and verify audible greeting, interruption, booking and callback or transfer.
3. Inspect the provider's call receipt and the finalized SQLite trace, including actual SIP caller ID and `source=sip`. Do not synthesize this record by posting a test trace.
4. Keep cloud transport proof separate from the final self-hosted route. [Self-hosted SIP](https://docs.livekit.io/transport/self-hosting/sip-server/) requires provider-reachable signaling and RTP; this loopback configuration is not Internet-reachable.

The six-service Compose package is finished. The continuous recording still follows a real phone call.
