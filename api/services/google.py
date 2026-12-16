"""Small Google REST adapter. No caller/credential contents in exceptions or logs."""
import json
from datetime import datetime
from pathlib import Path
from threading import Lock
from urllib.parse import quote

import httpx
from google.auth.transport.requests import Request
from google.auth.impersonated_credentials import Credentials as ImpersonatedCredentials
from google.oauth2.service_account import Credentials

HEADERS = {
    "patients": ["phone", "name", "created_at"],
    "appointments": ["id", "phone", "name", "reason", "start", "end", "status"],
    "callbacks": ["id", "phone", "name", "reason", "transcript", "status", "created_at"],
}
SCOPES = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/calendar.events",
          "https://www.googleapis.com/auth/calendar.readonly"]


def load_service_account(path):
    try:
        info = json.loads(Path(path).read_text())
        if info.get("type") == "service_account":
            return Credentials.from_service_account_info(info, scopes=SCOPES)
        if info.get("type") == "impersonated_service_account":
            return ImpersonatedCredentials.from_impersonated_service_account_info(info, scopes=SCOPES)
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    raise ValueError("Use a valid service-account key or impersonated service-account JSON credential")


class GoogleError(Exception):
    def __init__(self, status):
        self.status = status
        super().__init__(f"Google request failed (HTTP {status}); inspect API access and quota")


class GoogleStore:
    def __init__(self, settings, client=None):
        settings.require_google()
        self.sheet = f"https://sheets.googleapis.com/v4/spreadsheets/{quote(settings.sheet_id, safe='')}"
        self.calendar_id = settings.calendar_id
        self.calendar = f"https://www.googleapis.com/calendar/v3/calendars/{quote(settings.calendar_id, safe='')}"
        self.credentials = None if client else load_service_account(settings.service_account_file)
        self.client = client or httpx.Client(timeout=20)
        self.auth_lock = Lock()

    def close(self):
        self.client.close()

    def request(self, method, url, *, optional=False, **kwargs):
        headers = kwargs.pop("headers", {})
        if self.credentials:
            with self.auth_lock:
                try:
                    if not self.credentials.valid:
                        self.credentials.refresh(Request())
                    headers["Authorization"] = f"Bearer {self.credentials.token}"
                except Exception:
                    raise GoogleError(401) from None
        try:
            response = self.client.request(method, url, headers=headers, **kwargs)
        except httpx.HTTPError:
            raise GoogleError(503) from None
        if optional and response.status_code in (404, 410):
            return None
        if response.is_error:
            raise GoogleError(response.status_code)
        return response.json() if response.content else {}

    def rows(self, tab):
        expected = HEADERS[tab]
        values = self.request("GET", f"{self.sheet}/values/{tab}!A:Z").get("values", [])
        if not values or values[0] != expected:
            raise GoogleError(409)  # Refuse to overwrite a different table/schema.
        return [dict(zip(expected, row + [""] * (len(expected) - len(row)))) for row in values[1:]]

    def upsert(self, tab, key, row):
        rows = self.rows(tab)
        values = [[str(row.get(column, "")) for column in HEADERS[tab]]]
        index = next((i for i, r in enumerate(rows, 2) if r[key] == row[key]), None)
        if index:
            end = chr(64 + len(HEADERS[tab]))
            self.request("PUT", f"{self.sheet}/values/{tab}!A{index}:{end}{index}",
                         params={"valueInputOption": "RAW"}, json={"values": values})
        else:
            self.request("POST", f"{self.sheet}/values/{tab}!A:Z:append",
                         params={"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"}, json={"values": values})
        return row

    def busy(self, start, end):
        data = self.request("POST", "https://www.googleapis.com/calendar/v3/freeBusy", json={
            "timeMin": start.isoformat(), "timeMax": end.isoformat(), "items": [{"id": self.calendar_id}]})
        calendar = data.get("calendars", {}).get(self.calendar_id)
        if calendar is None or calendar.get("errors"):
            raise GoogleError(502)  # An inaccessible calendar must never look available.
        return [(datetime.fromisoformat(b["start"]), datetime.fromisoformat(b["end"])) for b in calendar.get("busy", [])]

    def event(self, event_id):
        return self.request("GET", f"{self.calendar}/events/{quote(event_id, safe='')}", optional=True)

    def events_between(self, start, end, *, callbacks_only=False):
        events, token = [], None
        while True:
            params = {"timeMin": start.isoformat(), "timeMax": end.isoformat(), "singleEvents": "true", "maxResults": 2500}
            if callbacks_only:
                params["privateExtendedProperty"] = "clinicline_callback=true"
            if token:
                params["pageToken"] = token
            data = self.request("GET", f"{self.calendar}/events", params=params)
            events.extend(data.get("items", []))
            token = data.get("nextPageToken")
            if not token:
                return events

    def insert_event(self, event):
        return self.request("POST", f"{self.calendar}/events", params={"sendUpdates": "none"}, json=event)

    def update_event(self, event_id, body, etag=None):
        return self.request("PATCH", f"{self.calendar}/events/{quote(event_id, safe='')}",
                            headers={"If-Match": etag} if etag else {}, params={"sendUpdates": "none"}, json=body)

    def delete_event(self, event_id, etag=None):
        return self.request("DELETE", f"{self.calendar}/events/{quote(event_id, safe='')}", optional=True,
                            headers={"If-Match": etag} if etag else {}, params={"sendUpdates": "none"})

    def assert_demo_resources(self):
        sheet = self.request("GET", self.sheet, params={"fields": "properties.title,sheets.properties"})
        calendar = self.request("GET", self.calendar)
        if not sheet["properties"]["title"].startswith("ClinicLine Demo") or not calendar.get("summary", "").startswith("ClinicLine Demo"):
            raise ValueError("Seed/live checks require a Sheet and Calendar named ClinicLine Demo...")
        return sheet, calendar

    def seed_headers(self):
        sheet, _ = self.assert_demo_resources()
        existing = {s["properties"]["title"] for s in sheet.get("sheets", [])}
        missing = [name for name in HEADERS if name not in existing]
        if missing:
            self.request("POST", f"{self.sheet}:batchUpdate", json={"requests": [
                {"addSheet": {"properties": {"title": name}}} for name in missing]})
        for tab, columns in HEADERS.items():
            current = self.request("GET", f"{self.sheet}/values/{tab}!A1:Z1").get("values", [])
            if current and current[0] != columns:
                raise ValueError(f"Refusing to replace unexpected {tab} headers")
            self.request("PUT", f"{self.sheet}/values/{tab}!A1", params={"valueInputOption": "RAW"}, json={"values": [columns]})
