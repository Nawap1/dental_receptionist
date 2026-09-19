"""Call the running backend using curl; bearer token travels through stdin, not argv."""
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
from config import Settings


def main():
    settings = Settings()
    if not settings.api_token:
        raise SystemExit("API_TOKEN is missing")
    day = datetime.now(ZoneInfo(settings.clinic["timezone"])).date() + timedelta(days=1)
    while day.strftime("%A").lower() not in settings.clinic["hours"]:
        day += timedelta(days=1)
    # json.dumps produces a curl-compatible quoted header, not shell code.
    header = json.dumps("Authorization: Bearer " + settings.api_token)
    result = subprocess.run(["curl", "--silent", "--show-error", "--fail-with-body", "--max-time", "30", "--config", "-",
        f"http://127.0.0.1:8000/api/availability?date={day}&window=afternoon"],
        input=f"header = {header}\n", text=True, capture_output=True)
    print(result.stdout or result.stderr)
    if result.returncode:
        raise SystemExit(result.returncode)
    data = json.loads(result.stdout)
    if not isinstance(data.get("slots"), list):
        raise SystemExit("Expected an availability slot list")
    print(f"Verified live API availability: {len(data['slots'])} slots for {day}")


if __name__ == "__main__":
    main()
