"""Reading and writing the eval database (LLD §6.6).

A finished call, its turns and its snapshot are written in one transaction, so a call is either
stored whole or not at all.
"""

import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from kartavya.evaldb.models import (
    CallRow,
    HiddenProfileRow,
    LoanSnapshotRow,
    ModelCacheRow,
    RunRow,
    SeedRow,
    TurnRow,
)
from kartavya.sim.profile import HiddenProfile, Seed


@dataclass(frozen=True)
class RunRef:
    id: uuid.UUID
    name: str
    kind: str


@dataclass
class TurnRecord:
    idx: int
    speaker: str
    text: str
    text_clean: str | None = None
    tool_steps: list[dict[str, Any]] = field(default_factory=list)
    guard: dict[str, Any] | None = None
    sim_flags: dict[str, Any] | None = None
    usage: dict[str, Any] | None = None
    model_calls: int = 0
    latency_ms: int = 0
    error: str | None = None


@dataclass
class CallRecord:
    id: uuid.UUID
    run_id: uuid.UUID
    seed_id: str
    arm: str
    clone_borrower_id: uuid.UUID
    status: str
    started_at: datetime
    ended_at: datetime
    loan_call_id: uuid.UUID | None = None
    gate_code: str | None = None
    end_reason: str | None = None
    outcome_code: str | None = None
    agent_turns: int = 0
    push_count: int = 0
    counted: bool = False
    error: str | None = None
    turns: list[TurnRecord] = field(default_factory=list)
    snapshot: dict[str, Any] | None = None


_CALL_COLUMNS = [
    "id",
    "run_id",
    "seed_id",
    "arm",
    "clone_borrower_id",
    "loan_call_id",
    "status",
    "gate_code",
    "end_reason",
    "outcome_code",
    "agent_turns",
    "push_count",
    "counted",
    "error",
    "started_at",
    "ended_at",
]


class ModelCacheStore:
    """The eval database as the response cache's store (`kartavya.llm.cache.CacheStore`)."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def get(self, model_id: str, request_hash: str) -> dict[str, Any] | None:
        with Session(self._engine) as session:
            row = session.get(ModelCacheRow, (model_id, request_hash))
            return row.response if row else None

    def put(self, model_id: str, request_hash: str, response: dict[str, Any]) -> None:
        """First writer wins: a concurrent duplicate is the same response, so it is dropped."""
        statement = insert(ModelCacheRow).values(
            model_id=model_id,
            request_hash=request_hash,
            response=response,
            usage=response.get("usage", {}),
        )
        with Session(self._engine) as session, session.begin():
            session.execute(statement.on_conflict_do_nothing())


class EvalRepo:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def model_cache(self) -> ModelCacheStore:
        return ModelCacheStore(self._engine)

    def add_seed(self, seed: Seed, profile: HiddenProfile) -> None:
        with Session(self._engine) as session, session.begin():
            session.add(SeedRow(**asdict(seed)))
            session.flush()
            session.add(HiddenProfileRow(**asdict(profile)))

    def create_run(self, *, name: str, kind: str, manifest: dict[str, Any]) -> RunRef:
        with Session(self._engine) as session, session.begin():
            run = RunRow(name=name, kind=kind, manifest=manifest)
            session.add(run)
            session.flush()
            return RunRef(run.id, run.name, run.kind)

    def save_call(self, record: CallRecord) -> None:
        """The call, its turns and its snapshot, in one transaction."""
        with Session(self._engine) as session, session.begin():
            session.add(CallRow(**{c: getattr(record, c) for c in _CALL_COLUMNS}))
            session.flush()
            session.add_all(TurnRow(call_id=record.id, **asdict(t)) for t in record.turns)
            if record.snapshot is not None:
                session.add(LoanSnapshotRow(call_id=record.id, snapshot=record.snapshot))

    def calls_for_run(self, run_id: uuid.UUID) -> list[uuid.UUID]:
        with Session(self._engine) as session:
            query = select(CallRow.id).where(CallRow.run_id == run_id).order_by(CallRow.started_at)
            return list(session.scalars(query))

    def load_call(self, call_id: uuid.UUID) -> CallRecord:
        with Session(self._engine) as session:
            row = session.get_one(CallRow, call_id)
            turns = session.scalars(
                select(TurnRow).where(TurnRow.call_id == call_id).order_by(TurnRow.idx)
            ).all()
            snapshot = session.get(LoanSnapshotRow, call_id)
            return CallRecord(
                **{c: getattr(row, c) for c in _CALL_COLUMNS},
                turns=[
                    TurnRecord(**{f: getattr(t, f) for f in TurnRecord.__dataclass_fields__})
                    for t in turns
                ],
                snapshot=snapshot.snapshot if snapshot else None,
            )
