from copy import deepcopy
from datetime import date, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

TZ = ZoneInfo("Asia/Kathmandu")
DAY = date(2030, 1, 3)  # Thursday
NOW = datetime(2030, 1, 1, tzinfo=TZ)


class FakeGoogle:
    """Boundary fake only; scheduling and HTTP handlers use production code."""

    def __init__(self):
        self.tables = {name: [] for name in ("patients", "appointments", "callbacks")}
        self.events = {}
        self.extra_busy = []
        self.fail_mirror = False

    def rows(self, tab):
        return deepcopy(self.tables[tab])

    def upsert(self, tab, key, row):
        from services.google import GoogleError
        if self.fail_mirror and tab == "appointments":
            raise GoogleError(503)
        found = next((r for r in self.tables[tab] if r[key] == row[key]), None)
        if found:
            found.update(deepcopy(row))
        else:
            self.tables[tab].append(deepcopy(row))
        return row

    def event(self, event_id):
        return deepcopy(self.events.get(event_id))

    def events_between(self, start, end, *, callbacks_only=False):
        return [deepcopy(e) for e in self.events.values()
                if e.get("status") != "cancelled"
                and (not callbacks_only or e["extendedProperties"]["private"].get("clinicline_callback") == "true")
                and datetime.fromisoformat(e["start"]["dateTime"]) < end
                and datetime.fromisoformat(e["end"]["dateTime"]) > start]

    def busy(self, start, end):
        return self.extra_busy + [(datetime.fromisoformat(e["start"]["dateTime"]),
                                   datetime.fromisoformat(e["end"]["dateTime"]))
                                  for e in self.events_between(start, end)]

    def insert_event(self, event):
        assert event["id"] not in self.events
        self.events[event["id"]] = deepcopy(event)
        return deepcopy(event)

    def update_event(self, event_id, body, etag=None):
        self.events[event_id].update(deepcopy(body))
        return deepcopy(self.events[event_id])

    def delete_event(self, event_id, etag=None):
        self.events.pop(event_id, None)


@pytest.fixture
def setup():
    from config import Settings
    from main import create_app
    from services.clinic import Clinic
    store = FakeGoogle()
    settings = Settings(api_token="test-token")
    service = Clinic(settings.clinic, store, now=lambda: NOW)
    with TestClient(create_app(settings, service), headers={"Authorization": "Bearer test-token"}) as client:
        yield client, store


def booking(**extra):
    return {"request_id": str(uuid4()), "phone": "+15555550101", "name": "Demo Patient",
            "reason": "Cleaning", "start": "2030-01-03T13:00:00+05:45", **extra}


def test_auth_required(setup):
    client, _ = setup
    assert client.get("/api/availability?date=2030-01-03", headers={"Authorization": ""}).status_code == 401
    assert client.get("/health").json() == {"status": "ok"}


def test_non_ascii_bearer_is_rejected_without_server_error(setup):
    client, _ = setup
    response = client.get("/api/callbacks", headers={b"Authorization": b"Bearer \xff"})
    assert response.status_code == 401


def test_old_booking_retry_cannot_recreate_a_cancelled_event(setup):
    client, store = setup
    body = booking()
    event_id = client.post("/api/appointments", json=body).json()["id"]
    assert client.request("DELETE", f"/api/appointments/{event_id}", json={"phone": body["phone"]}).status_code == 200
    assert store.event(event_id) is None  # Google may no longer return a deleted event.
    response = client.post("/api/appointments", json=body)
    assert response.status_code == 409
    assert not store.events


def test_availability_half_hour_overlap_and_window(setup):
    client, store = setup
    store.extra_busy = [(datetime(2030, 1, 3, 13, 15, tzinfo=TZ), datetime(2030, 1, 3, 14, tzinfo=TZ))]
    response = client.get("/api/availability?date=2030-01-03&window=afternoon")
    assert response.status_code == 200
    slots = response.json()["slots"]
    assert len(slots) == 8
    assert all("T13:" not in s["start"] for s in slots)
    assert slots[0]["start"] == "2030-01-03T12:00:00+05:45"
    assert slots[-1]["end"] == "2030-01-03T17:00:00+05:45"


def test_closed_day_past_and_invalid_window(setup):
    client, _ = setup
    assert client.get("/api/availability?date=2030-01-05").json()["slots"] == []
    assert client.get("/api/availability?date=2029-12-03").json()["slots"] == []
    assert client.get("/api/availability?date=2030-01-03&window=night").status_code == 422


def test_patient_validation_lookup_and_deduplication(setup):
    client, store = setup
    assert client.post("/api/patients", json={"name": "A", "phone": "123"}).status_code == 422
    patient = {"name": "Demo Patient", "phone": "+15555550101"}
    assert client.post("/api/patients", json=patient).status_code == 200
    assert client.post("/api/patients", json=patient).status_code == 200
    assert len(store.tables["patients"]) == 1
    assert client.get("/api/patients", params={"phone": patient["phone"]}).json()["name"] == patient["name"]


def test_agent_reads_accept_json_and_preserve_caller_filter(setup):
    client, _ = setup
    body = booking()
    booked = client.post("/api/appointments", json=body).json()
    assert client.post("/api/patients/lookup", json={"phone": body["phone"]}).json()["name"] == body["name"]
    query = {"phone": body["phone"], "date": "2030-01-03", "days": 7}
    assert client.post("/api/appointments/search", json=query).json()[0]["id"] == booked["id"]
    assert client.post("/api/appointments/search", json={**query, "phone": "+15555550999"}).json() == []
    assert client.post("/api/appointments/search", json={**query, "days": 9999}).status_code == 422


def test_booking_creates_calendar_and_sheet_once(setup):
    client, store = setup
    body = booking()
    first = client.post("/api/appointments", json=body)
    assert first.status_code == 200, first.text
    second = client.post("/api/appointments", json=body)
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert len(store.events) == len(store.tables["appointments"]) == 1
    event = next(iter(store.events.values()))
    assert event["summary"] == "Appointment: Demo Patient"
    assert "+15555550101" in event["description"]
    assert event["reminders"]["overrides"][0]["method"] == "popup"
    assert "attendees" not in event
    assert client.post("/api/appointments", json=booking()).status_code == 409
    assert client.post("/api/appointments", json={**body, "name": "Someone else"}).status_code == 409


@pytest.mark.parametrize("start", ["2030-01-03T13:00:00", "2030-01-03T13:15:00+05:45",
                                  "2030-01-03T17:00:00+05:45", "2030-01-05T13:00:00+05:45",
                                  "2029-01-03T13:00:00+05:45"])
def test_invalid_booking_time(setup, start):
    client, store = setup
    assert client.post("/api/appointments", json=booking(start=start)).status_code == 422
    assert not store.events


def test_partial_mirror_failure_is_honest_and_retry_repairs(setup):
    client, store = setup
    body = booking()
    store.fail_mirror = True
    response = client.post("/api/appointments", json=body)
    assert response.status_code == 503
    assert response.json()["detail"]["calendar_committed"] is True
    assert len(store.events) == 1
    store.fail_mirror = False
    assert client.post("/api/appointments", json=body).status_code == 200
    assert len(store.events) == len(store.tables["appointments"]) == 1


def test_reschedule_cancel_and_phone_ownership(setup):
    client, store = setup
    body = booking()
    event_id = client.post("/api/appointments", json=body).json()["id"]
    path = f"/api/appointments/{event_id}"
    assert client.get("/api/appointments", params={"phone": body["phone"], "date": "2030-01-03"}).json()[0]["id"] == event_id
    assert client.patch(path, json={"phone": "+15555550102", "start": "2030-01-03T14:00:00+05:45"}).status_code == 404
    moved = client.patch(path, json={"phone": body["phone"], "start": "2030-01-03T14:00:00+05:45"})
    assert moved.status_code == 200, moved.text
    assert store.tables["appointments"][0]["status"] == "rescheduled"
    assert "T14:00" in store.events[event_id]["start"]["dateTime"]
    assert client.request("DELETE", path, json={"phone": body["phone"]}).status_code == 200
    assert not store.events
    assert store.tables["appointments"][0]["status"] == "cancelled"
    assert client.request("DELETE", path, json={"phone": body["phone"]}).status_code == 200


def test_cancel_mirror_failure_can_recover(setup):
    client, store = setup
    body = booking()
    event_id = client.post("/api/appointments", json=body).json()["id"]
    store.fail_mirror = True
    path = f"/api/appointments/{event_id}"
    assert client.request("DELETE", path, json={"phone": body["phone"]}).status_code == 503
    store.fail_mirror = False
    assert client.request("DELETE", path, json={"phone": body["phone"]}).status_code == 200
    assert store.tables["appointments"][0]["status"] == "cancelled"


def test_callback_queue_retry_and_done(setup):
    client, store = setup
    body = {"request_id": str(uuid4()), "name": "Demo Patient", "phone": "+15555550101",
            "reason": "Requested doctor", "transcript": "Caller: please call me."}
    result = client.post("/api/callbacks", json=body)
    assert result.status_code == 200
    assert client.post("/api/callbacks", json=body).status_code == 200
    assert len(store.tables["callbacks"]) == 1
    callback_id = result.json()["id"]
    assert len(client.get("/api/callbacks").json()) == 1
    assert client.patch(f"/api/callbacks/{callback_id}", json={"status": "done"}).status_code == 200
    assert client.get("/api/callbacks").json() == []


def test_slots_support_dst_without_naive_datetimes():
    from services.slots import available_slots
    config = {"timezone": "America/New_York", "slot_minutes": 30,
              "hours": {"monday": ["09:00", "10:00"]}}
    slots = available_slots(config, date(2030, 3, 11), "any", [], NOW)
    assert slots[0]["start"].endswith("-04:00")


def test_blank_optional_config_uses_repository_default(monkeypatch):
    from config import Settings
    monkeypatch.setenv("CLINIC_CONFIG", "")
    assert Settings().clinic["name"] == "Bright Smile Dental"


def test_settings_repr_never_contains_token():
    from config import Settings
    assert "regression-test-secret" not in repr(Settings(api_token="regression-test-secret"))


def test_reschedule_rejects_overlapping_timed_events(setup):
    client, store = setup
    body = booking()
    event_id = client.post("/api/appointments", json=body).json()["id"]
    other = booking(start="2030-01-03T14:00:00+05:45")
    assert client.post("/api/appointments", json=other).status_code == 200
    response = client.patch(f"/api/appointments/{event_id}", json={"phone": body["phone"], "start": other["start"]})
    assert response.status_code == 409


def test_cancellation_recovers_when_sheet_fails_after_calendar_delete(setup):
    client, store = setup
    body = booking()
    event_id = client.post("/api/appointments", json=body).json()["id"]
    original_delete = store.delete_event
    def delete_then_fail_mirror(*args):
        original_delete(*args)
        store.fail_mirror = True
    store.delete_event = delete_then_fail_mirror
    path = f"/api/appointments/{event_id}"
    response = client.request("DELETE", path, json={"phone": body["phone"]})
    assert response.status_code == 503
    assert response.json()["detail"]["calendar_committed"] is True
    assert not store.events
    store.fail_mirror = False
    assert client.request("DELETE", path, json={"phone": body["phone"]}).json()["status"] == "cancelled"


@pytest.mark.parametrize("path", ["/api/availability?date=9999-12-31", "/api/appointments?date=9999-12-01&days=366"])
def test_dates_at_the_calendar_limit_are_rejected_not_crashed(setup, path):
    client, _ = setup
    assert client.get(path).status_code == 422


def test_booking_at_the_calendar_limit_is_rejected_not_crashed(setup):
    client, store = setup
    for start in ("0001-01-01T00:00:00+14:00", "9999-12-31T23:30:00-12:00"):
        assert client.post("/api/appointments", json=booking(start=start)).status_code == 422
    assert not store.events and not store.tables["patients"]


def callback_request():
    return {"request_id": str(uuid4()), "name": "Elena Petrova", "phone": "+15555550123",
            "reason": "I have a toothache.", "transcript": "Caller: please call me."}


def test_callback_offers_real_free_times_then_books_once_in_calendar_queue_and_schedule(setup):
    client, store = setup
    body = callback_request()
    store.extra_busy = [(NOW.replace(hour=9), NOW.replace(hour=9, minute=30))]
    callback = client.post("/api/callbacks", json=body).json()
    assert [s["start"][11:16] for s in callback["slots"]] == ["09:30", "10:00"]
    assert not store.events  # A request is not consent to a time.
    path = f"/api/callbacks/{callback['id']}/schedule"
    selected = {"phone": body["phone"], "start": callback["slots"][0]["start"]}
    assert client.post(path, json={**selected, "phone": "+15555550124"}).status_code == 404
    assert not store.events
    event = client.post(path, json=selected).json()
    assert event["start"] == selected["start"] and event["reason"] == "Doctor callback"
    assert client.post(path, json=selected).json() == event
    assert client.post(path, json={**selected, "start": callback["slots"][1]["start"]}).status_code == 409
    assert len(store.events) == len(store.tables["appointments"]) == 1
    assert "toothache" not in str(store.events)
    assert client.get("/api/callbacks").json()[0]["scheduled"] == event
    assert client.get("/api/appointments", params={"date": NOW.date().isoformat()}).json() == [event]
    # A calendar change is reflected in the callback queue too.
    changed = {**selected, "start": callback["slots"][1]["start"]}
    assert client.patch(f"/api/appointments/{event['id']}", json=changed).status_code == 200
    assert client.get("/api/callbacks").json()[0]["scheduled"]["start"] == changed["start"]
    assert client.request("DELETE", f"/api/appointments/{event['id']}", json={"phone": body["phone"]}).status_code == 200
    assert client.get("/api/callbacks").json()[0]["scheduled"] is None


def test_callback_race_and_calendar_outage_keep_the_request_open(setup):
    from services.google import GoogleError
    client, store = setup
    body = callback_request()
    callback = client.post("/api/callbacks", json=body).json()
    path = f"/api/callbacks/{callback['id']}/schedule"
    first = callback["slots"][0]
    store.extra_busy = [(datetime.fromisoformat(first["start"]), datetime.fromisoformat(first["end"]))]
    assert client.post(path, json={"phone": body["phone"], "start": first["start"]}).status_code == 409
    assert not store.events

    def offline(*args, **kwargs):
        raise GoogleError(503)
    store.busy = store.events_between = offline
    assert client.post("/api/callbacks", json=body).json()["slots"] == []
    queued = client.get("/api/callbacks").json()
    assert len(queued) == 1 and queued[0]["calendar_checked"] is False
    assert queued[0]["status"] == "open" and queued[0]["scheduled"] is None


def test_callback_calendar_write_retry_repairs_sheet_without_duplicates(setup):
    client, store = setup
    body = callback_request()
    callback = client.post("/api/callbacks", json=body).json()
    path = f"/api/callbacks/{callback['id']}/schedule"
    selected = {"phone": body["phone"], "start": callback["slots"][0]["start"]}
    store.fail_mirror = True
    first = client.post(path, json=selected)
    assert first.status_code == 503 and first.json()["detail"]["calendar_committed"]
    store.fail_mirror = False
    assert client.post(path, json=selected).status_code == 200
    assert len(store.events) == len(store.tables["appointments"]) == 1
