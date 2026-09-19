"""Explicit opt-in: CLINICLINE_LIVE_GOOGLE=1 uv run --directory api pytest -m live_google -s"""
import os
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from config import Settings
from main import create_app
from services.clinic import Clinic
from services.google import GoogleStore


@pytest.mark.live_google
@pytest.mark.skipif(os.getenv("CLINICLINE_LIVE_GOOGLE") != "1", reason="Live Google writes require explicit opt-in")
def test_live_google_booking_mirror_reschedule_cancel_and_callback():
    settings = Settings()
    settings.require_google()
    assert settings.api_token, "API_TOKEN missing"
    store = GoogleStore(settings)
    try:
        store.assert_demo_resources()
        store.seed_headers()
        clinic = Clinic(settings.clinic, store)
        selected = []
        for offset in range(1, 8):
            day = clinic.now().date() + timedelta(days=offset)
            selected = clinic.availability(day)["slots"]
            if len(selected) >= 2:
                break
        assert len(selected) >= 2, "Need two free demo slots in the next week"
        with TestClient(create_app(settings, clinic), headers={"Authorization": f"Bearer {settings.api_token}"}) as client:
            body = {"request_id": str(uuid4()), "name": "Integration Demo", "phone": "+15555550103",
                    "reason": "Automated ClinicLine proof", "start": selected[0]["start"]}
            booked = client.post("/api/appointments", json=body)
            assert booked.status_code == 200, booked.text
            event_id = booked.json()["id"]
            assert store.event(event_id)["summary"] == "Appointment: Integration Demo"
            assert any(r["id"] == event_id for r in store.rows("appointments"))
            assert client.post("/api/appointments", json=body).json()["id"] == event_id
            path = f"/api/appointments/{event_id}"
            moved = client.patch(path, json={"phone": body["phone"], "start": selected[1]["start"]})
            assert moved.status_code == 200, moved.text
            assert store.event(event_id)["start"]["dateTime"] == selected[1]["start"]
            assert client.request("DELETE", path, json={"phone": body["phone"]}).status_code == 200
            cancelled = store.event(event_id)
            assert cancelled is None or cancelled.get("status") == "cancelled"
            assert next(r for r in store.rows("appointments") if r["id"] == event_id)["status"] == "cancelled"
            callback = client.post("/api/callbacks", json={"request_id": str(uuid4()), "name": body["name"],
                "phone": body["phone"], "reason": "Synthetic doctor request", "transcript": "Caller: Please ask the doctor to call."})
            assert callback.status_code == 200, callback.text
            callback_id = callback.json()["id"]
            assert any(r["id"] == callback_id for r in store.rows("callbacks"))
            assert client.patch(f"/api/callbacks/{callback_id}", json={"status": "done"}).status_code == 200
            print(f"Real Google proof: event={event_id}; booking, mirror, retry, reschedule, cancellation, callback verified.")
    finally:
        store.close()
