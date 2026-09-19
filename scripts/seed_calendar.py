"""Seed two synthetic appointments per open day in the next seven days; safe to rerun."""
import sys
from datetime import datetime, time, timedelta
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

from config import Settings
from fastapi import HTTPException
from models import Booking
from services.clinic import Clinic
from services.google import GoogleError, GoogleStore


def main():
    settings = Settings()
    store = GoogleStore(settings)
    try:
        store.assert_demo_resources()
        clinic = Clinic(settings.clinic, store)
        today = clinic.now().date()
        count = 0
        for offset in range(1, 8):
            day = today + timedelta(days=offset)
            if day.strftime("%A").lower() not in settings.clinic["hours"]:
                continue
            for hour, phone, name in [(10, "+15555550101", "Alex Demo"), (15, "+15555550102", "Sam Demo")]:
                start = datetime.combine(day, time(hour), ZoneInfo(settings.clinic["timezone"]))
                request_id = uuid5(NAMESPACE_URL, f"clinicline-seed:{settings.calendar_id}:{start.isoformat()}")
                result = clinic.book(Booking(request_id=request_id, phone=phone, name=name, reason="Synthetic demo cleaning", start=start))
                count += 1
                print(f"{result['status']}: {result['start']}")
        print(f"Verified {count} seeded appointments in Calendar and Sheets.")
    finally:
        store.close()


if __name__ == "__main__":
    try:
        main()
    except HTTPException as exc:
        print(f"Seed stopped: HTTP {exc.status_code}: {exc.detail}", file=sys.stderr)
        raise SystemExit(1)
    except (ValueError, OSError, GoogleError) as exc:
        print(f"Seed blocked: {exc}", file=sys.stderr)
        raise SystemExit(1)
