"""Place the scripted demo calls through the local LiveKit SIP service and check what each one saved.

Needs the demo stack (`docker compose up`). Uses no provider, key or phone number:
    python3 scripts/simulate_call.py            # all three scenarios
    python3 scripts/simulate_call.py booking    # one scenario
Standard library only. Set API_URL and API_TOKEN for a stack with other values.
"""
import json
import os
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

API = os.getenv("API_URL", "http://127.0.0.1:8000")
TOKEN = os.getenv("API_TOKEN", "clinicline-local-demo-not-a-secret")
EXPECTED = {"faq": "faq-only", "booking": "booked", "escalation": "callback"}


def call(path, body=None):
    request = Request(f"{API}/api/{path}", json.dumps(body).encode() if body else None,
                      {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=10) as response:
            return json.load(response)
    except HTTPError as error:
        raise SystemExit(f"{path}: {json.load(error).get('detail', error.reason)}") from None
    except URLError:
        raise SystemExit(f"No API at {API}. Start the demo with docker compose up.") from None


def run(scenario):
    before = {"booking": len(call("appointments?days=15")), "escalation": len(call("callbacks"))}
    current = call("demo/calls", {"scenario": scenario})
    while current["state"] not in ("completed", "failed"):
        time.sleep(0.5)
        current = call(f"demo/calls/{current['id']}")
    if current["state"] == "failed":
        raise SystemExit(f"{scenario}: {current['error']}")
    trace = call(f"traces/{current['trace_id']}")
    checks = {
        "outcome": trace["outcome"] == EXPECTED[scenario],
        "labelled simulated": trace["origin"] == "simulated" and trace["source"] == "sip",
        "no cost": trace["estimated_cost_usd"] == 0,
        "no failed tool": all(tool["status"] != "error" for tool in trace["tool_calls"]),
    }
    if scenario == "faq":
        checks["interruption measured"] = any(m["name"] == "interruption_stop_ms" and m["method"] == "audio_sink_playout" for m in trace["metrics"])
    if scenario == "booking":
        checks["one new appointment"] = len(call("appointments?days=15")) == before["booking"] + 1
    if scenario == "escalation":
        checks["one new callback"] = len(call("callbacks")) == before["escalation"] + 1
    print(f"\n{scenario}: {trace['outcome']}, {len(trace['turns'])} turns, {len(trace['tool_calls'])} tool records, {len(trace['handoffs'])} handoffs, trace {trace['id']}")
    for turn in trace["turns"]:
        print(f"  {turn['speaker']:<9} {turn['text']}" + (" [interrupted]" if turn["interrupted"] else ""))
    for name, passed in checks.items():
        print(f"  {'PASS' if passed else 'FAIL'} {name}")
    return all(checks.values())


if __name__ == "__main__":
    chosen = sys.argv[1:] or list(EXPECTED)
    if unknown := set(chosen) - set(EXPECTED):
        raise SystemExit(f"Unknown scenario: {', '.join(unknown)}. Choose from {', '.join(EXPECTED)}.")
    if not call("status")["simulator"]:
        raise SystemExit("This API is not running the full demo stack. Start it with docker compose up.")
    raise SystemExit(0 if all([run(name) for name in chosen]) else 1)
