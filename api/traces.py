"""Atomic, revisioned call snapshots; SQLite owns durability and write serialization."""
from datetime import timezone
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import AwareDatetime, Field, JsonValue, field_validator, model_validator
from sqlalchemy import JSON, Column, ForeignKey, Integer, MetaData, String, Table, create_engine, event, select

from models import Input, Phone

NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
RecordID = Annotated[str, Field(min_length=1, max_length=128)]


class TimedRecord(Input):
    id: RecordID
    at: AwareDatetime


class Turn(TimedRecord):
    speaker: Literal["user", "assistant", "system"]
    text: str = Field(max_length=16000)
    agent: str | None = Field(default=None, max_length=64)
    stt_latency_ms: NonNegative | None = None
    llm_ttft_ms: NonNegative | None = None
    tts_first_audio_ms: NonNegative | None = None
    interrupted: bool = False


class ToolCall(TimedRecord):
    name: str = Field(min_length=1, max_length=64)
    args: dict[str, JsonValue]
    duration_ms: NonNegative
    status: Literal["ok", "error", "cancelled"]


class Handoff(TimedRecord):
    from_agent: str = Field(min_length=1, max_length=64)
    to_agent: str = Field(min_length=1, max_length=64)


class Metric(TimedRecord):
    name: Literal["stt_latency_ms", "llm_ttft_ms", "tts_first_audio_ms", "interruption_stop_ms", "greeting_latency_ms"]
    value: NonNegative
    turn_id: RecordID | None = None
    method: Literal["audio_sink_playout"] | None = None


class Usage(Input):
    llm_input_tokens: int = Field(default=0, ge=0)
    llm_output_tokens: int = Field(default=0, ge=0)
    tts_characters: int = Field(default=0, ge=0)
    stt_audio_seconds: NonNegative = 0


class Trace(Input):
    id: UUID
    revision: int = Field(ge=1)
    source: Literal["sip", "browser"]
    # sample: adapted from a measured call for demo mode. simulated: local call with stand-in speech and language models.
    origin: Literal["live", "sample", "simulated"] = "live"
    caller_phone: Phone
    started_at: AwareDatetime
    ended_at: AwareDatetime | None = None
    outcome: Literal["booked", "rescheduled", "cancelled", "callback", "transferred", "faq-only", "failed", "abandoned"] | None = None
    estimated_cost_usd: NonNegative | None = None
    usage: Usage = Field(default_factory=Usage)
    turns: list[Turn] = Field(default_factory=list, max_length=2000)
    tool_calls: list[ToolCall] = Field(default_factory=list, max_length=2000)
    handoffs: list[Handoff] = Field(default_factory=list, max_length=2000)
    metrics: list[Metric] = Field(default_factory=list, max_length=8000)

    @field_validator("started_at", "ended_at")
    @classmethod
    def utc(cls, value):
        return value.astimezone(timezone.utc) if value else None

    @model_validator(mode="after")
    def consistent(self):
        if self.ended_at and (self.ended_at < self.started_at or not self.outcome):
            raise ValueError("A finished call needs an outcome and an end after its start")
        for records in (self.turns, self.tool_calls, self.handoffs, self.metrics):
            if len({r.id for r in records}) != len(records):
                raise ValueError("Record IDs must be unique within each collection")
            if any(r.at < self.started_at or (self.ended_at and r.at > self.ended_at) for r in records):
                raise ValueError("Record timestamps must be within the call")
        turn_ids = {r.id for r in self.turns}
        if any(m.turn_id and m.turn_id not in turn_ids for m in self.metrics):
            raise ValueError("Metric turn_id must reference a turn in the snapshot")
        return self


metadata = MetaData()
calls = Table("calls", metadata, Column("id", String, primary_key=True), Column("revision", Integer, nullable=False),
              Column("payload", JSON, nullable=False))
children = {name: Table(name, metadata,
                       Column("call_id", ForeignKey("calls.id", ondelete="CASCADE"), primary_key=True),
                       Column("ordinal", Integer, primary_key=True), Column("payload", JSON, nullable=False))
            for name in ("turns", "tool_calls", "handoffs", "metrics")}


class TraceStore:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False, "timeout": 20})

        @event.listens_for(self.engine, "connect")
        def sqlite_setup(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA journal_mode=WAL")

        metadata.create_all(self.engine)
        path.chmod(0o600)

    def close(self):
        self.engine.dispose()

    def _read(self, conn, call_id):
        row = conn.execute(select(calls).where(calls.c.id == call_id)).mappings().first()
        if not row:
            raise HTTPException(404, "Call not found")
        result = {"origin": "live", **row["payload"], "id": row["id"], "revision": row["revision"]}
        for name, table in children.items():
            result[name] = list(conn.execute(select(table.c.payload).where(table.c.call_id == call_id)
                                             .order_by(table.c.ordinal)).scalars())
        return result

    def read(self, call_id):
        with self.engine.connect() as conn:
            conn.exec_driver_sql("BEGIN")  # One snapshot across the parent and child SELECTs.
            return self._read(conn, str(call_id))

    def save(self, trace):
        data = trace.model_dump(mode="json")
        call_id = data["id"]
        with self.engine.begin() as conn:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            existing = conn.execute(select(calls.c.id).where(calls.c.id == call_id)).first()
            if existing:
                previous = self._read(conn, call_id)
                if previous == data:
                    return previous
                if previous["ended_at"] or previous["revision"] >= data["revision"]:
                    raise HTTPException(409, "Trace is finalized or its revision is stale")
                if any(previous[k] != data[k] for k in ("source", "caller_phone", "started_at")):
                    raise HTTPException(409, "Call identity cannot change")
                conn.execute(calls.delete().where(calls.c.id == call_id))
            payload = {k: v for k, v in data.items() if k not in {*children, "id", "revision"}}
            conn.execute(calls.insert().values(id=call_id, revision=data["revision"], payload=payload))
            for name, table in children.items():
                if data[name]:
                    conn.execute(table.insert(), [{"call_id": call_id, "ordinal": i, "payload": r}
                                                  for i, r in enumerate(data[name])])
        return data

    def list(self, limit, offset):
        with self.engine.connect() as conn:
            rows = conn.execute(select(calls).order_by(calls.c.payload["started_at"].as_string().desc(), calls.c.id)
                                .limit(limit).offset(offset)).mappings()
            result = []
            for row in rows:
                data = {"origin": "live", **row["payload"], "id": row["id"], "revision": row["revision"]}
                trace = Trace.model_validate(data)
                data["duration_seconds"] = (trace.ended_at - trace.started_at).total_seconds() if trace.ended_at else None
                result.append(data)
            return result
