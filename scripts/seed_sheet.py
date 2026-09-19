"""Run from repo root: uv run --project api python scripts/seed_sheet.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

from config import Settings
from models import Patient
from services.clinic import Clinic
from services.google import GoogleError, GoogleStore


def main():
    settings = Settings()
    store = GoogleStore(settings)
    try:
        store.seed_headers()
        clinic = Clinic(settings.clinic, store)
        for phone, name in [("+15555550101", "Alex Demo"), ("+15555550102", "Sam Demo")]:
            clinic.save_patient(Patient(phone=phone, name=name))
        print("Created/verified patients, appointments, callbacks headers and 2 synthetic patients.")
    finally:
        store.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, GoogleError) as exc:
        print(f"Seed blocked: {exc}", file=sys.stderr)
        raise SystemExit(1)
