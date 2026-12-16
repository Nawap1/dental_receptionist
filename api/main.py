from contextlib import asynccontextmanager
from tempfile import TemporaryDirectory
from datetime import date as Date, datetime
from secrets import compare_digest
from typing import Annotated, Literal
from zoneinfo import ZoneInfo
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from config import Settings
from models import AppointmentSearch, Input, AvailabilityQuery, Booking, Callback, CallbackUpdate, Caller, Patient, Phone, TimeChange, Window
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
        if settings.demo_mode:
            async with demo_resources(app):
                yield
            return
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

    @asynccontextmanager
    async def demo_resources(app):
        """Synthetic records in throwaway storage. Never opens Google or the configured trace database."""
        from demo.simulator import Simulator
        from demo.store import DemoStore, seed
        with TemporaryDirectory(prefix="clinicline-demo-") as folder:
            store, traces = DemoStore(), TraceStore(folder + "/traces.db")
            simulator = Simulator(traces, settings.demo_sip_host, 5060)
            app.state.clinic, app.state.traces, app.state.simulator = Clinic(settings.clinic, store), traces, simulator
            seed(settings.clinic, store, traces)
            try:
                yield
            finally:
                await simulator.close()
                traces.close()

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

    @app.get("/api/status", tags=["status"], dependencies=[Depends(authorized)])
    def status():
        """The single source of truth for the demo labels in the dashboard."""
        return {"mode": "demo" if settings.demo_mode else "live", "simulator": settings.demo_mode and bool(settings.demo_sip_host)}

    traces_router = APIRouter(prefix="/api/traces", tags=["traces"], dependencies=[Depends(authorized)])

    @traces_router.post("")
    def save_trace(body: Trace):
        if (body.origin == "live") == settings.demo_mode:
            raise HTTPException(409, "Worker and API must both run in demo mode or both use real providers")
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
        return service().callback_offer(body)

    @callbacks_router.post("/callbacks/{callback_id}/schedule")
    def schedule_callback(callback_id: str, body: TimeChange):
        return service().schedule_callback(callback_id, body)

    @callbacks_router.patch("/callbacks/{callback_id}")
    def complete_callback(callback_id: str, body: CallbackUpdate):
        return service().complete_callback(callback_id)

    if settings.demo_mode:
        demo_router = APIRouter(prefix="/api/demo", tags=["demo"], dependencies=[Depends(authorized)])

        class SimulatedCallRequest(Input):
            scenario: Literal["faq", "booking", "escalation"]

        @demo_router.get("/scenarios")
        def scenarios():
            return app.state.simulator.scenarios()

        @demo_router.post("/calls", status_code=202)
        async def start_simulated_call(body: SimulatedCallRequest):
            if not settings.demo_sip_host:
                raise HTTPException(503, "Simulated calls need the local SIP service. Start the full stack with docker compose up.")
            if app.state.simulator.busy():
                raise HTTPException(409, "A simulated call is already running")
            return app.state.simulator.start(body.scenario).public()

        @demo_router.get("/calls/{call_id}")
        async def simulated_call(call_id: UUID):
            if not (call := app.state.simulator.calls.get(str(call_id))):
                raise HTTPException(404, "Simulated call not found")
            return call.public()

        app.include_router(demo_router)

    for router in (availability_router, patients_router, appointments_router, callbacks_router):
        app.include_router(router)
    return app


app = create_app()
