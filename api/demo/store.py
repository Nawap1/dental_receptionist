"""In-memory replacement for Google Calendar and Sheets, filled with synthetic records.

Implements the same methods as services.google.GoogleStore, so every scheduling rule in services.clinic still runs.
State resets on restart, which keeps the sample dates current.
"""
from copy import deepcopy
from datetime import datetime, time, timedelta
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from models import Booking, Callback, Patient, TimeChange
from services.clinic import Clinic
from traces import Trace

FIXTURES = Path(__file__).resolve().parents[2] / "demo"
PATIENTS = {"+15555550121": "Maya Thornton", "+15555550122": "Samuel Okafor", "+15555550123": "Elena Petrova",
            "+15555550124": "Rohan Shrestha", "+15555550125": "Grace Lin", "+15555550126": "Tomas Alvarez",
            "+15555550127": "Priya Nair", "+15555550128": "Hannah Weiss"}
# One row per open day, repeating. Every afternoon keeps two free slots for the simulated booking call.
BOOK = [
    [("09:30", "+15555550124", "Six-month check-up and cleaning"), ("11:00", "+15555550125", "Replace a lost retainer"),
     ("14:30", "+15555550126", "Crown fitting, second visit")],
    [("10:00", "+15555550127", "First visit, new patient exam"), ("15:30", "+15555550128", "Whitening consultation")],
    [("09:00", "+15555550126", "Follow-up after crown fitting"), ("10:30", "+15555550124", "Night guard impression"),
     ("13:30", "+15555550127", "Cleaning"), ("16:00", "+15555550125", "Retainer pickup")],
    [("11:30", "+15555550128", "Cleaning"), ("15:00", "+15555550122", "Six-month check-up and cleaning")],
]


class DemoStore:
    def __init__(self):
        self.tables = {name: [] for name in ("patients", "appointments", "callbacks")}
        self.events = {}

    def close(self):
        pass

    def rows(self, tab):
        return deepcopy(self.tables[tab])

    def upsert(self, tab, key, row):
        found = next((r for r in self.tables[tab] if r[key] == row[key]), None)
        if found:
            found.update(deepcopy(row))
        else:
            self.tables[tab].append(deepcopy(row))
        return row

    def event(self, event_id):
        return deepcopy(self.events.get(event_id))

    def events_between(self, start, end, *, callbacks_only=False):
        return [deepcopy(e) for e in list(self.events.values())
                if datetime.fromisoformat(e["start"]["dateTime"]) < end and datetime.fromisoformat(e["end"]["dateTime"]) > start
                and (not callbacks_only or e["extendedProperties"]["private"].get("clinicline_callback") == "true")]

    def busy(self, start, end):
        return [(datetime.fromisoformat(e["start"]["dateTime"]), datetime.fromisoformat(e["end"]["dateTime"]))
                for e in self.events_between(start, end)]

    def insert_event(self, event):
        self.events[event["id"]] = deepcopy(event)
        return deepcopy(event)

    def update_event(self, event_id, body, etag=None):
        self.events[event_id].update(deepcopy(body))
        return deepcopy(self.events[event_id])

    def delete_event(self, event_id, etag=None):
        self.events.pop(event_id, None)


def stable_id(*parts):
    return uuid5(NAMESPACE_URL, "clinicline-demo:" + ":".join(map(str, parts)))


def sample_trace(key, started, phone, name, **values):
    """Move a measured call to new names and dates. Its latency, usage and cost figures stay as recorded."""
    text = (FIXTURES / "sample_calls.json").read_text()
    call = json.loads(text)[key]
    values = {"phone": phone, "name": name, "first": name.split()[0], **values}

    def fill(value):
        if isinstance(value, str):
            for field, replacement in values.items():
                value = value.replace("{" + field + "}", str(replacement))
            return value
        if isinstance(value, list):
            return [fill(v) for v in value]
        return {k: fill(v) for k, v in value.items()} if isinstance(value, dict) else value

    def at(offset):
        return (started + timedelta(milliseconds=offset)).isoformat()

    records = {group: [{**{k: v for k, v in fill(r).items() if k != "offset_ms"}, "at": at(r["offset_ms"])} for r in call[group]]
               for group in ("turns", "tool_calls", "handoffs", "metrics")}
    return Trace(id=stable_id("call", key), revision=1, source="browser", origin="sample", caller_phone=phone,
                 started_at=started, ended_at=at(call["duration_ms"]), outcome=call["outcome"],
                 estimated_cost_usd=call["estimated_cost_usd"], usage=call["usage"], **records)


def seed(config, store, traces, now=None):
    """Two weeks of appointments, three callbacks and three completed calls, relative to today."""
    now = now or Clinic(config, store).now()
    today = now.date()
    midnight = datetime.combine(today, time.min, now.tzinfo)
    clinic = Clinic(config, store, now=lambda: midnight)  # Let this morning's appointments be booked too.
    for phone, name in PATIENTS.items():
        clinic.save_patient(Patient(phone=phone, name=name))

    open_days = [day for day in (today + timedelta(days=n) for n in range(15)) if day.strftime("%A").lower() in config["hours"]]
    last_night = midnight - timedelta(days=1)
    booked_day = next(day for day in open_days if day > today)
    slot = datetime.combine(booked_day, time(13), now.tzinfo)
    request_id = stable_id("booking", slot.isoformat())
    clinic.book(Booking(request_id=request_id, phone="+15555550121", name="Maya Thornton", reason="cleaning", start=slot))
    for index, day in enumerate(open_days):
        for clock, phone, reason in BOOK[index % len(BOOK)]:
            start = datetime.combine(day, time.fromisoformat(clock), now.tzinfo)
            clinic.book(Booking(request_id=stable_id("booking", start.isoformat()), phone=phone, name=PATIENTS[phone],
                                reason=reason, start=start))

    spoken = f"{booked_day:%A, %B} {booked_day.day}"
    traces.save(sample_trace("booking", last_night + timedelta(hours=18, minutes=42), "+15555550121", "Maya Thornton",
                             day=spoken, date=booked_day, today=last_night.date(), slot=slot.isoformat(), request_id=request_id))
    traces.save(sample_trace("faq", last_night + timedelta(hours=20, minutes=5), "+15555550122", "Samuel Okafor"))
    night_call = last_night + timedelta(hours=21, minutes=37)
    callback_id = stable_id("callback", "escalation")
    escalation = sample_trace("escalation", night_call, "+15555550123", "Elena Petrova", request_id=callback_id)
    traces.save(escalation)
    saved = next(tool.args for tool in escalation.tool_calls if tool.name == "callback")
    for moment, body in [
        (last_night + timedelta(hours=17, minutes=20), Callback(
            request_id=stable_id("callback", "refund"), name="Tomas Alvarez", phone="+15555550126",
            reason="Wants to talk to a person about last month's crown invoice.",
            transcript="user: Can I talk to a person about my crown invoice?\nassistant: Would you like me to record a callback request for the doctor?\nuser: Yes please.")),
        (night_call, Callback(**saved)),
        (midnight, Callback(
            request_id=stable_id("callback", "bleeding"), name="Grace Lin", phone="+15555550125",
            reason="Gums bleed around the retainer.",
            transcript="user: My gums bleed a little around the retainer.\nassistant: I cannot give medical advice. Would you like me to record a callback request for the doctor?\nuser: Yes, a callback please.")),
    ]:
        Clinic(config, store, now=lambda: moment).callback(body)
    # A separate synthetic follow-up, not part of the measured escalation trace.
    first_opening = clinic.availability(booked_day, "morning")["slots"][0]
    clinic.schedule_callback(callback_id.hex, TimeChange(phone=saved["phone"], start=first_opening["start"]))
