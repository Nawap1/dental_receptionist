import hashlib
import json
from datetime import datetime, timedelta
from threading import RLock
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from models import Booking, Callback, Patient
from services.google import GoogleError
from services.slots import available_slots, day_bounds


class Clinic:
    def __init__(self, config, store, now=None):
        self.config, self.store = config, store
        self.tz = ZoneInfo(config["timezone"])
        self.now = now or (lambda: datetime.now(self.tz))
        # ponytail: one API process serializes writes; use database slot locks before multiple replicas.
        self.lock = RLock()

    def availability(self, day, window="any"):
        start, end = day_bounds(self.config, day)
        return {"timezone": self.config["timezone"], "slots": available_slots(
            self.config, day, window, self.store.busy(start, end), self.now())}

    def patient(self, phone):
        return next((p for p in self.store.rows("patients") if p["phone"] == phone), None)

    def save_patient(self, patient: Patient):
        with self.lock:
            old = self.patient(patient.phone)
            return self.store.upsert("patients", "phone", {
                **patient.model_dump(), "created_at": old["created_at"] if old else self.now().isoformat()})

    def slot(self, start):
        local = start.astimezone(self.tz)
        candidates = available_slots(self.config, local.date(), "any", [], self.now())
        found = next((s for s in candidates if datetime.fromisoformat(s["start"]) == local), None)
        if not found:
            raise HTTPException(422, "Choose a future 30-minute slot within clinic hours")
        return found

    @staticmethod
    def fingerprint(body):
        return hashlib.sha256(json.dumps(body.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()

    @staticmethod
    def row(event):
        p = event.get("extendedProperties", {}).get("private", {})
        return {"id": event["id"], "phone": p.get("phone", ""), "name": p.get("name", ""),
                "reason": p.get("reason", ""), "start": event["start"].get("dateTime", event["start"].get("date", "")),
                "end": event["end"].get("dateTime", event["end"].get("date", "")), "status": p.get("clinicline_status", "booked")}

    def mirror(self, row):
        try:
            return self.store.upsert("appointments", "id", row)
        except GoogleError:
            raise HTTPException(503, {"message": "Calendar saved; Sheet mirror pending. Retry the same request.",
                                      "calendar_committed": True, "event_id": row["id"]}) from None

    def book(self, body: Booking, *, callback_id=None):
        with self.lock:
            event_id = body.request_id.hex
            old = self.store.event(event_id)
            if old:
                private = old.get("extendedProperties", {}).get("private", {})
                if old.get("status") == "cancelled" or private.get("request_hash") != self.fingerprint(body):
                    raise HTTPException(409, "Request ID already used; choose a new request ID")
                return self.mirror(self.row(old))
            if any(row["id"] == event_id for row in self.store.rows("appointments")):
                raise HTTPException(409, "Request ID belongs to a removed appointment; choose a new request ID")
            slot = self.slot(body.start)
            if slot not in self.availability(body.start.astimezone(self.tz).date())["slots"]:
                raise HTTPException(409, "That slot is no longer available")
            self.save_patient(Patient(name=body.name, phone=body.phone))
            title = "Doctor callback" if callback_id else "Appointment"
            event = {"id": event_id, "summary": f"{title}: {body.name}",
                     "description": f"Phone: {body.phone}\nReason: {body.reason}\nClinicLine portfolio demo",
                     "start": {"dateTime": slot["start"], "timeZone": self.config["timezone"]},
                     "end": {"dateTime": slot["end"], "timeZone": self.config["timezone"]},
                     "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": 30}]},
                     "extendedProperties": {"private": {"clinicline": "true", "phone": body.phone,
                         "name": body.name, "reason": body.reason, "request_hash": self.fingerprint(body), "clinicline_status": "booked"}}}
            if callback_id:
                event["extendedProperties"]["private"].update(callback_id=callback_id, clinicline_callback="true")
            return self.mirror(self.row(self.store.insert_event(event)))

    def appointments(self, day, days=2, phone=None):
        start, _ = day_bounds(self.config, day)
        end, _ = day_bounds(self.config, day + timedelta(days=days))
        rows = []
        for event in self.store.events_between(start, end):
            if event.get("status") == "cancelled":
                continue
            if event.get("extendedProperties", {}).get("private", {}).get("clinicline") != "true":
                continue
            row = self.row(event)
            if phone is None or row["phone"] == phone:
                rows.append(row)
        return sorted(rows, key=lambda r: r["start"])

    def owned_event(self, event_id, phone):
        event = self.store.event(event_id)
        private = (event or {}).get("extendedProperties", {}).get("private", {})
        if not event or event.get("status") == "cancelled" or private.get("clinicline") != "true" or private.get("phone") != phone:
            raise HTTPException(404, "Appointment not found for this caller")
        return event

    def reschedule(self, event_id, body):
        with self.lock:
            old = self.owned_event(event_id, body.phone)
            slot = self.slot(body.start)
            start, end = day_bounds(self.config, body.start.astimezone(self.tz).date())
            # FreeBusy cannot exclude one event. Expanded Calendar events preserve overlapping external blocks.
            busy = []
            for e in self.store.events_between(start, end):
                if e["id"] == event_id or e.get("status") == "cancelled" or e.get("transparency") == "transparent":
                    continue
                def moment(part):
                    return datetime.fromisoformat(part["dateTime"]) if "dateTime" in part else datetime.fromisoformat(part["date"]).replace(tzinfo=self.tz)
                busy.append((moment(e["start"]), moment(e["end"])))
            if slot not in available_slots(self.config, body.start.astimezone(self.tz).date(), "any", busy, self.now()):
                raise HTTPException(409, "That slot is no longer available")
            private = {**old["extendedProperties"]["private"], "clinicline_status": "rescheduled"}
            result = self.store.update_event(event_id, {
                "start": {"dateTime": slot["start"], "timeZone": self.config["timezone"]},
                "end": {"dateTime": slot["end"], "timeZone": self.config["timezone"]},
                "extendedProperties": {"private": private}}, old.get("etag"))
            return self.mirror(self.row(result))

    def cancel(self, event_id, phone):
        with self.lock:
            event = self.store.event(event_id)
            if event and event.get("status") != "cancelled":
                event = self.owned_event(event_id, phone)
                row = self.row(event)
                # Preserve a recovery row before the destructive Calendar write.
                self.store.upsert("appointments", "id", row)
                self.store.delete_event(event_id, event.get("etag"))
            else:
                row = next((r for r in self.store.rows("appointments") if r["id"] == event_id and r["phone"] == phone), None)
                if not row:
                    raise HTTPException(404, "Appointment not found for this caller")
            return self.mirror({**row, "status": "cancelled"})

    def callbacks(self):
        rows = [r for r in self.store.rows("callbacks") if r["status"] == "open"]
        if not rows:
            return []
        # Use the Calendar source of truth, including moves and cancellations.
        # The original callbacks Sheet schema stays valid.
        scheduled, checked = {}, True
        try:
            start = min(datetime.fromisoformat(r["created_at"]) for r in rows)
            for event in self.store.events_between(start, self.now() + timedelta(days=366), callbacks_only=True):
                p = event.get("extendedProperties", {}).get("private", {})
                if event.get("status") != "cancelled" and p.get("clinicline") == "true" and p.get("callback_id"):
                    scheduled[(p["callback_id"], p["phone"])] = self.row(event)
        except GoogleError:
            checked = False  # A calendar outage must not hide the queue.
        return [{**r, "scheduled": scheduled.get((r["id"], r["phone"])), "calendar_checked": checked} for r in rows]

    def callback_offer(self, body: Callback):
        # The request is durable even if the caller declines a time or hangs up.
        row = self.callback(body)
        if row["status"] != "open":
            raise HTTPException(409, "Callback already completed")
        now, slots = self.now(), []
        try:
            busy = self.store.busy(now, day_bounds(self.config, now.date() + timedelta(days=7))[0])
            for offset in range(7):
                slots = available_slots(self.config, now.date() + timedelta(days=offset), "any", busy, now)
                if slots:
                    break
        except GoogleError:
            pass  # Keep the request. Never offer a time without a successful check.
        return {**row, "slots": slots[:2]}

    def schedule_callback(self, callback_id, body):
        with self.lock:
            row = next((r for r in self.store.rows("callbacks") if r["id"] == callback_id
                        and r["phone"] == body.phone and r["status"] == "open"), None)
            if not row:
                raise HTTPException(404, "Open callback not found for this caller")
            # One retry-safe Calendar event per request. Clinical text stays out of Calendar.
            booking = Booking(request_id=uuid5(NAMESPACE_URL, "clinicline:callback:" + callback_id),
                              phone=row["phone"], name=row["name"], reason="Doctor callback", start=body.start)
            return self.book(booking, callback_id=callback_id)

    def callback(self, body: Callback):
        with self.lock:
            callback_id = body.request_id.hex
            old = next((r for r in self.store.rows("callbacks") if r["id"] == callback_id), None)
            values = body.model_dump(exclude={"request_id"})
            if old:
                if any(old[k] != v for k, v in values.items()):
                    raise HTTPException(409, "Callback request ID already used")
                return old
            return self.store.upsert("callbacks", "id", {"id": callback_id, **values,
                                    "status": "open", "created_at": self.now().isoformat()})

    def complete_callback(self, callback_id):
        with self.lock:
            old = next((r for r in self.store.rows("callbacks") if r["id"] == callback_id), None)
            if not old:
                raise HTTPException(404, "Callback not found")
            return self.store.upsert("callbacks", "id", {**old, "status": "done"})
