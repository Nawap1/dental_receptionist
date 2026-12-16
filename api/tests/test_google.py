import json
from datetime import datetime, timezone

import httpx
import pytest

from config import Settings
from services.google import GoogleError, GoogleStore, HEADERS


def store_for(handler):
    settings = Settings(service_account_file="unused-test-key", sheet_id="demo-sheet", calendar_id="demo@calendar")
    return GoogleStore(settings, httpx.Client(transport=httpx.MockTransport(handler)))


def test_keyless_service_account_credentials_load_without_network(tmp_path):
    from google.auth.impersonated_credentials import Credentials as ImpersonatedCredentials
    from types import SimpleNamespace
    path = tmp_path / "adc.json"
    email = "clinicline@demo.iam.gserviceaccount.com"
    path.write_text(json.dumps({"type": "impersonated_service_account", "delegates": [],
        "service_account_impersonation_url": f"https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/{email}:generateAccessToken",
        "source_credentials": {"type": "authorized_user", "client_id": "synthetic-client",
            "client_secret": "synthetic-secret", "refresh_token": "synthetic-token"}}))
    settings = Settings(service_account_file=str(path), sheet_id="demo-sheet", calendar_id="demo-calendar")
    store = GoogleStore(settings)
    try:
        assert isinstance(store.credentials, ImpersonatedCredentials)
        assert store.credentials.signer_email == email
        def request(url, method, **kwargs):
            if url == "https://oauth2.googleapis.com/token":
                result = {"access_token": "synthetic-user-token", "expires_in": 3600, "token_type": "Bearer"}
            else:
                assert url == f"https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/{email}:generateAccessToken"
                assert "https://www.googleapis.com/auth/spreadsheets" in json.loads(kwargs["body"])["scope"]
                result = {"accessToken": "synthetic-service-token", "expireTime": "2030-01-01T00:00:00Z"}
            return SimpleNamespace(status=200, data=json.dumps(result).encode(), headers={})
        store.credentials.refresh(request)
        assert store.credentials.token == "synthetic-service-token"
    finally:
        store.close()


@pytest.mark.parametrize("contents", [
    '{"type":"authorized_user","refresh_token":"synthetic-secret"}',
    '{"type":"unexpected","private_key":"synthetic-secret"}',
    'not-json synthetic-secret',
])
def test_credential_loader_rejects_user_identity_and_redacts_errors(tmp_path, contents):
    path = tmp_path / "bad.json"
    path.write_text(contents)
    settings = Settings(service_account_file=str(path), sheet_id="demo-sheet", calendar_id="demo-calendar")
    with pytest.raises(ValueError, match="service-account") as error:
        GoogleStore(settings)
    assert "synthetic-secret" not in str(error.value)


def test_sheets_uses_raw_input_and_updates_existing_row():
    calls = []
    def handle(request):
        calls.append(request)
        if request.method == "GET":
            return httpx.Response(200, json={"values": [HEADERS["patients"], ["+15555550101", "Demo", "now"]]})
        assert request.method == "PUT"
        assert request.url.params["valueInputOption"] == "RAW"
        assert json.loads(request.content)["values"][0][1] == '=IMPORTXML("malicious", "//x")'
        return httpx.Response(200, json={})
    store_for(handle).upsert("patients", "phone", {"phone": "+15555550101", "name": '=IMPORTXML("malicious", "//x")', "created_at": "now"})
    assert len(calls) == 2


def test_sheets_appends_without_formula_interpretation():
    def handle(request):
        if request.method == "GET":
            return httpx.Response(200, json={"values": [HEADERS["patients"]]})
        assert request.method == "POST"
        assert request.url.path.endswith(":append")
        assert request.url.params["valueInputOption"] == "RAW"
        return httpx.Response(200, json={})
    store_for(handle).upsert("patients", "phone", {"phone": "+15555550101", "name": "Demo", "created_at": "now"})


def test_freebusy_errors_fail_closed():
    store = store_for(lambda r: httpx.Response(200, json={"calendars": {"demo@calendar": {"errors": [{"reason": "notFound"}]}}}))
    with pytest.raises(GoogleError):
        store.busy(datetime.now(timezone.utc), datetime.now(timezone.utc))


def test_calendar_pagination_and_etag():
    requests = []
    def handle(request):
        requests.append(request)
        if request.method == "PATCH":
            assert request.headers["If-Match"] == '"version1"'
            return httpx.Response(200, json={"id": "a"})
        if "pageToken" not in request.url.params:
            return httpx.Response(200, json={"items": [{"id": "a"}], "nextPageToken": "page2"})
        assert request.url.params["pageToken"] == "page2"
        return httpx.Response(200, json={"items": [{"id": "b"}]})
    store = store_for(handle)
    assert len(store.events_between(datetime.now(timezone.utc), datetime.now(timezone.utc))) == 2
    store.update_event("a", {}, '"version1"')
    assert len(requests) == 3


def test_errors_never_expose_google_response_or_secret():
    store = store_for(lambda r: httpx.Response(403, json={"secret": "must-not-appear"}))
    with pytest.raises(GoogleError) as error:
        store.rows("patients")
    assert "must-not-appear" not in str(error.value)


def test_seed_refuses_unrelated_resources():
    store = store_for(lambda r: httpx.Response(200, json={"properties": {"title": "Personal finance"}, "summary": "Personal"}))
    with pytest.raises(ValueError, match="ClinicLine Demo"):
        store.seed_headers()


def test_availability_json_rejects_unknown_fields():
    from fastapi.testclient import TestClient
    from main import create_app
    from services.clinic import Clinic
    from test_backend import FakeGoogle, NOW
    config = Settings(api_token="test-token")
    with TestClient(create_app(config, Clinic(config.clinic, FakeGoogle(), now=lambda: NOW)),
                    headers={"Authorization": "Bearer test-token"}) as client:
        assert client.post("/api/availability", json={"date": "2030-01-03", "window": "afternoon"}).status_code == 200
        assert client.post("/api/availability", json={"date": "2030-01-03", "typo": True}).status_code == 422


def test_callback_queue_reads_only_callback_events_from_google():
    def handle(request):
        assert request.url.path.endswith("/events")
        assert request.url.params["privateExtendedProperty"] == "clinicline_callback=true"
        return httpx.Response(200, json={"items": [{"id": "callback"}]})
    now = datetime.now(timezone.utc)
    assert store_for(handle).events_between(now, now, callbacks_only=True) == [{"id": "callback"}]
