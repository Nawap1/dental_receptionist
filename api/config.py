import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


def enabled(name):
    return os.getenv(name, "").lower() in ("1", "true", "yes", "on")


@dataclass
class Settings:
    demo_mode: bool = field(default_factory=lambda: enabled("DEMO_MODE"))
    # Set by Compose. Simulated calls need the local LiveKit SIP service; without it only the sample data is available.
    demo_sip_host: str = field(default_factory=lambda: os.getenv("DEMO_SIP_HOST", ""))
    api_token: str = field(default_factory=lambda: os.getenv("API_TOKEN", ""), repr=False)
    service_account_file: str = field(default_factory=lambda: os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", ""), repr=False)
    sheet_id: str = field(default_factory=lambda: os.getenv("GOOGLE_SHEET_ID", ""))
    calendar_id: str = field(default_factory=lambda: os.getenv("GOOGLE_CALENDAR_ID", ""))
    traces_path: str = field(default_factory=lambda: os.getenv("TRACES_DB_PATH") or str(ROOT / ".data/traces.db"))
    clinic: dict = field(default_factory=lambda: yaml.safe_load(
        Path(os.getenv("CLINIC_CONFIG") or ROOT / "clinic.yaml").read_text()))

    def require_google(self):
        if not all((self.service_account_file, self.sheet_id, self.calendar_id)):
            raise ValueError("Configure GOOGLE_SERVICE_ACCOUNT_JSON, GOOGLE_SHEET_ID and GOOGLE_CALENDAR_ID")
        if self.calendar_id == "primary":
            raise ValueError("Use a dedicated ClinicLine calendar ID, never primary")
