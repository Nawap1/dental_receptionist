from contextlib import asynccontextmanager
from datetime import date as Date, datetime
from secrets import compare_digest
from typing import Annotated
from zoneinfo import ZoneInfo
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from config import Settings
from models import AppointmentSearch, AvailabilityQuery, Booking, Callback, CallbackUpdate, Caller, Patient, Phone, TimeChange, Window
from services.clinic import Clinic
from services.google import GoogleError, GoogleStore
from traces import Trace, TraceStore
from sqlalchemy.exc import SQLAlchemyError


def create_app(settings=None, clinic=None):
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app):
        if not settings.api_token:
            raise RuntimeError("API_TOKEN must be set before startup")
        store = None if clinic else GoogleStore(settings)
        traces = TraceStore(settings.traces_path)
        app.state.clinic = clinic or Clinic(settings.clinic, store)
        app.state.traces = traces
        try:
            yield
        finally:
            traces.close()
            if store:
                store.close()

    app = FastAPI(title="ClinicLine API", version="0.1.0", lifespan=lifespan)
    bearer = HTTPBearer(auto_error=False)

    def authorized(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
        if not credentials or not compare_digest(credentials.credentials.encode(), settings.api_token.encode()):
            raise HTTPException(401, "Valid bearer token required", headers={"WWW-Authenticate": "Bearer"})

    def service():
        return app.state.clinic

    @app.exception_handler(GoogleError)
    async def google_error(_, exc):
        status = 409 if exc.status in (409, 412) else 503
        return JSONResponse(status_code=status, content={"detail": str(exc)})

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.exception_handler(SQLAlchemyError)
    async def database_error(_, exc):
        return JSONResponse(status_code=503, content={"detail": "Trace storage unavailable; retry the same revision"})

    @app.exception_handler(OverflowError)
    async def date_out_of_range(_, exc):
        return JSONResponse(status_code=422, content={"detail": "Date is outside the supported range"})

    traces_router = APIRouter(prefix="/api/traces", tags=["traces"], dependencies=[Depends(authorized)])

    @traces_router.post("")
    def save_trace(body: Trace):
        return app.state.traces.save(body)

    @traces_router.get("")
    def list_traces(limit: Annotated[int, Query(ge=1, le=200)] = 50,
                    offset: Annotated[int, Query(ge=0)] = 0):
        return app.state.traces.list(limit, offset)

    @traces_router.get("/{call_id}")
    def trace_detail(call_id: UUID):
        return app.state.traces.read(call_id)

    app.include_router(traces_router)

    availability_router, patients_router, appointments_router, callbacks_router = [
        APIRouter(prefix="/api", tags=[tag], dependencies=[Depends(authorized)])
        for tag in ("availability", "patients", "appointments", "callbacks")
    ]

    @availability_router.get("/availability")
    def availability(date: Date, window: Window = "any"):
        return service().availability(date, window)

    @availability_router.post("/availability")
    def availability_tool(body: AvailabilityQuery):
        # JSON tool counterpart; GET remains the documented dashboard interface.
        return service().availability(body.date, body.window)

    @patients_router.get("/patients")
    def patient(phone: Phone):
        return service().patient(phone)

    @patients_router.post("/patients")
    def save_patient(body: Patient):
        return service().save_patient(body)

    @patients_router.post("/patients/lookup")
    def lookup_patient(body: Caller):
        return service().patient(body.phone)

    @appointments_router.get("/appointments")
    def appointments(date: Date | None = None, days: Annotated[int, Query(ge=1, le=366)] = 2, phone: Phone | None = None):
        day = date or datetime.now(ZoneInfo(settings.clinic["timezone"])).date()
        return service().appointments(day, days, phone)

    @appointments_router.post("/appointments")
    def book(body: Booking):
        return service().book(body)

    @appointments_router.post("/appointments/search")
    def search_appointments(body: AppointmentSearch):
        return service().appointments(body.date, body.days, body.phone)

    @appointments_router.patch("/appointments/{event_id}")
    def reschedule(event_id: str, body: TimeChange):
        return service().reschedule(event_id, body)

    @appointments_router.delete("/appointments/{event_id}")
    def cancel(event_id: str, body: Caller):
        return service().cancel(event_id, body.phone)

    @callbacks_router.get("/callbacks")
    def callbacks():
        return service().callbacks()

    @callbacks_router.post("/callbacks")
    def callback(body: Callback):
        return service().callback(body)

    @callbacks_router.patch("/callbacks/{callback_id}")
    def complete_callback(callback_id: str, body: CallbackUpdate):
        return service().complete_callback(callback_id)

    for router in (availability_router, patients_router, appointments_router, callbacks_router):
        app.include_router(router)
    return app


app = create_app()
