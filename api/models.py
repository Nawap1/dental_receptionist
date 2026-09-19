from datetime import date as Date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Phone = Annotated[str, StringConstraints(pattern=r"^\+[1-9]\d{7,14}$")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
Window = Literal["any", "morning", "afternoon"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AvailabilityQuery(Input):
    date: Date
    window: Window = "any"


class Caller(Input):
    phone: Phone


class Patient(Caller):
    name: Name


class AppointmentSearch(Caller):
    date: Date
    days: int = Field(default=366, ge=1, le=366)


class TimeChange(Caller):
    start: datetime

    @field_validator("start")
    @classmethod
    def timezone_required(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("start must include a timezone offset")
        return value


class Booking(TimeChange, Patient):
    request_id: UUID
    reason: Reason


class Callback(Patient):
    request_id: UUID
    reason: Reason
    transcript: str = Field(max_length=40000)


class CallbackUpdate(Input):
    status: Literal["done"]
