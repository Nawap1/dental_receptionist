# Real phone-call gate

Status on 2026-09-19: **not configured or verified**. The owner Chrome session reaches the Twilio password form for the approved account, but the password is empty. `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER` and `ONCALL_NUMBER` are not configured. The sign-in tab is retained for the owner. Do not request a password in chat.

Before creating a trunk, inspect the actual account's trial entitlement, remaining allowance, assigned voice number and verified calling number. Current [Twilio SIP limits](https://www.twilio.com/docs/sip-trunking/scale-and-limits) say SIP trunking requires an upgraded account for the new trial. The [legacy trial guide](https://help.twilio.com/articles/360036052753-Twilio-Free-Trial-Limitations) allows one trial Elastic SIP trunk with verified callers. These do not establish which rules apply to this account. No purchase or paid upgrade is authorized.

If existing free entitlement permits Elastic SIP:

1. Confirm the owner-controlled calling number is verified. Use a second verified number for the on-call target only if available; otherwise use the callback path.
2. Choose and approve a reachable SIP route. The current loopback deployment cannot receive Twilio traffic. [LiveKit's self-hosting requirements](https://docs.livekit.io/transport/self-hosting/sip-server/) need external signaling and RTP reachability. Keep the web dashboard, API and Redis private. The brief allows LiveKit Cloud free development transport, but that would not prove the final local SIP deployment.
3. Configure only the dedicated ClinicLine trunk and number, a trunk-bound inbound dispatch rule, and a unique room with named `clinicline` agent dispatch. Restrict inbound calling identities and authentication to the intended demo.
4. Read the caller ID from the actual SIP participant kind and `sip.phoneNumber`; do not relabel a browser participant as SIP. Log a SIP outcome only after actual phone evidence.
5. Have the owner call the assigned number. Verify received audio, early name greeting, interruption, Google booking and callback/transfer, then inspect Twilio's call receipt and the finalized SQLite `source=sip` trace.

If Elastic SIP is unavailable without payment, stop at this gate. [LiveKit's TwiML forwarding route](https://docs.livekit.io/telephony/accepting-calls/inbound-twilio/) is a possible alternative only if the account permits it and the user accepts the change; it does not support SIP REFER. A simulated/browser call is not a substitute for the required real phone trace.

Local implementation still needed: Redis/SIP Compose services, caller-ID extraction, transfer handling and early by-name greeting. Full six-service Compose and recording follow only after the real SIP checkpoint passes.
