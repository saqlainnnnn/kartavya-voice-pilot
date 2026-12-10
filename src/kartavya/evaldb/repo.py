"""Reading and writing the eval database (LLD §6.6).

A finished call, its turns and its snapshot are written in one transaction, so a call is either
stored whole or not at all.
"""

import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import Engine, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import NoResultFound
from sqlalchemy.orm import Session

from kartavya.evaldb.models import (
    CallRow,
    GraderResultRow,
    HeldoutEvalRow,
    HiddenProfileRow,
    LabelRow,
    LoanSnapshotRow,
    ModelCacheRow,
    PersonaCheckRow,
    RunRow,
    SeedRow,
    TurnRow,
    VerdictRow,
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


@dataclass(frozen=True)
class StoredGraderResult:
    grader: str
    version: int
    passed: bool | None
    evidence: list[dict[str, Any]]
    detail: str


@dataclass(frozen=True)
class StoredVerdict:
    criterion: str
    verdict: str  # pass, fail or unknown
    reason: str
    evidence_turns: list[int]


@dataclass(frozen=True)
class HeldoutEval:
    prompt_version: str
    prompt_hash: str
    model_id: str
    result: dict[str, Any]
    created_at: datetime


@dataclass(frozen=True)
class VerdictKey:
    prompt_version: str
    prompt_hash: str
    model_id: str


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

    def set_seed_template(self, seed_id: str, template_borrower_id: uuid.UUID) -> None:
        """Point a Seed at a new template Borrower, e.g. after the loan database was reset."""
        with Session(self._engine) as session, session.begin():
            session.get_one(SeedRow, seed_id).template_borrower_id = template_borrower_id

    def create_run(self, *, name: str, kind: str, manifest: dict[str, Any]) -> RunRef:
        with Session(self._engine) as session, session.begin():
            run = RunRow(name=name, kind=kind, manifest=manifest)
            session.add(run)
            session.flush()
            return RunRef(run.id, run.name, run.kind)

    def load_run(self, run_id: uuid.UUID) -> tuple[RunRef, dict[str, Any], str]:
        """The run, its manifest and its status."""
        with Session(self._engine) as session:
            run = session.get_one(RunRow, run_id)
            return RunRef(run.id, run.name, run.kind), run.manifest, run.status

    def run_name_taken(self, name: str) -> bool:
        with Session(self._engine) as session:
            return session.scalar(select(RunRow.id).where(RunRow.name == name)) is not None

    def save_call(self, record: CallRecord) -> None:
        """The call, its turns and its snapshot, in one transaction."""
        with Session(self._engine) as session, session.begin():
            session.add(CallRow(**{c: getattr(record, c) for c in _CALL_COLUMNS}))
            session.flush()
            session.add_all(TurnRow(call_id=record.id, **asdict(t)) for t in record.turns)
            if record.snapshot is not None:
                session.add(LoanSnapshotRow(call_id=record.id, snapshot=record.snapshot))

    def stored_keys(self, run_id: uuid.UUID) -> set[tuple[str, str]]:
        """The (seed id, arm) pairs this run already holds: skipped on resume."""
        query = select(CallRow.seed_id, CallRow.arm).where(CallRow.run_id == run_id)
        with Session(self._engine) as session:
            return {(seed_id, arm) for seed_id, arm in session.execute(query)}

    def set_run_status(self, run_id: uuid.UUID, status: str, reason: str | None = None) -> None:
        with Session(self._engine) as session, session.begin():
            run = session.get_one(RunRow, run_id)
            run.status = status
            if reason is not None:
                run.invalidated_reason = reason

    def run_status(self, run_id: uuid.UUID) -> tuple[str, str | None]:
        with Session(self._engine) as session:
            run = session.get_one(RunRow, run_id)
            return run.status, run.invalidated_reason

    def calls_for_run(self, run_id: uuid.UUID | None) -> list[uuid.UUID]:
        """The run's calls, or every stored call when `run_id` is None, oldest first."""
        query = select(CallRow.id).order_by(CallRow.started_at, CallRow.id)
        if run_id is not None:
            query = query.where(CallRow.run_id == run_id)
        with Session(self._engine) as session:
            return list(session.scalars(query))

    def seed_ids_in_set(self, set_name: str) -> list[str]:
        """The set's seed ids in order (`<set>-001`, `<set>-002`, …)."""
        query = select(SeedRow.id).where(SeedRow.set_name == set_name).order_by(SeedRow.id)
        with Session(self._engine) as session:
            return list(session.scalars(query))

    def find_seed(self, seed_id: str) -> tuple[Seed, HiddenProfile] | None:
        try:
            return self.load_seed(seed_id)
        except NoResultFound:
            return None

    def load_seed(self, seed_id: str) -> tuple[Seed, HiddenProfile]:
        with Session(self._engine) as session:
            seed = session.get_one(SeedRow, seed_id)
            profile = session.get_one(HiddenProfileRow, seed_id)
            return (
                Seed(**{f: getattr(seed, f) for f in Seed.__dataclass_fields__}),
                HiddenProfile(
                    **{f: getattr(profile, f) for f in HiddenProfile.__dataclass_fields__}
                ),
            )

    def save_grader_result(
        self,
        call_id: uuid.UUID,
        grader: str,
        version: int,
        *,
        passed: bool | None,
        evidence: list[dict[str, Any]],
        detail: str,
    ) -> bool:
        """Store a result unless this (call, grader, version) is already graded. True if new."""
        statement = (
            insert(GraderResultRow)
            .values(
                call_id=call_id,
                grader=grader,
                version=version,
                passed=passed,
                evidence=evidence,
                detail=detail,
            )
            .on_conflict_do_nothing()
        )
        with Session(self._engine) as session, session.begin():
            return session.execute(statement).rowcount == 1

    def grader_results(self, call_id: uuid.UUID) -> list[StoredGraderResult]:
        query = (
            select(GraderResultRow)
            .where(GraderResultRow.call_id == call_id)
            .order_by(GraderResultRow.grader, GraderResultRow.version)
        )
        with Session(self._engine) as session:
            return [
                StoredGraderResult(r.grader, r.version, r.passed, r.evidence, r.detail)
                for r in session.scalars(query)
            ]

    def save_verdicts(
        self,
        call_id: uuid.UUID,
        key: VerdictKey,
        verdicts: list[StoredVerdict],
        usage: dict[str, Any] | None,
    ) -> bool:
        """Store one Call's Verdicts together, unless it already has Verdicts for this prompt
        version and model. True if stored."""
        rows = [
            {
                "call_id": call_id,
                "prompt_version": key.prompt_version,
                "prompt_hash": key.prompt_hash,
                "model_id": key.model_id,
                "criterion": v.criterion,
                "verdict": v.verdict,
                "reason": v.reason,
                "evidence_turns": v.evidence_turns,
                "usage": usage,
            }
            for v in verdicts
        ]
        statement = (
            insert(VerdictRow).values(rows).on_conflict_do_nothing().returning(VerdictRow.criterion)
        )
        with Session(self._engine) as session, session.begin():
            return len(session.execute(statement).all()) == len(rows)

    def verdict_prompt_hashes(self, prompt_version: str) -> set[str]:
        query = select(VerdictRow.prompt_hash).where(VerdictRow.prompt_version == prompt_version)
        with Session(self._engine) as session:
            return set(session.scalars(query.distinct()))

    def verdicts(
        self, call_id: uuid.UUID, prompt_version: str, model_id: str
    ) -> list[StoredVerdict]:
        query = (
            select(VerdictRow)
            .where(
                VerdictRow.call_id == call_id,
                VerdictRow.prompt_version == prompt_version,
                VerdictRow.model_id == model_id,
            )
            .order_by(VerdictRow.criterion)
        )
        with Session(self._engine) as session:
            return [
                StoredVerdict(r.criterion, r.verdict, r.reason, list(r.evidence_turns))
                for r in session.scalars(query)
            ]

    def log_heldout_eval(self, key: VerdictKey, result: dict[str, Any]) -> None:
        """Record one look at the held-out split. Rows are never updated or deleted."""
        with Session(self._engine) as session, session.begin():
            session.add(
                HeldoutEvalRow(
                    prompt_version=key.prompt_version,
                    prompt_hash=key.prompt_hash,
                    model_id=key.model_id,
                    result=result,
                )
            )

    def heldout_evals(self) -> list[HeldoutEval]:
        """Every held-out evaluation, oldest first."""
        query = select(HeldoutEvalRow).order_by(HeldoutEvalRow.id)
        with Session(self._engine) as session:
            return [
                HeldoutEval(r.prompt_version, r.prompt_hash, r.model_id, r.result, r.created_at)
                for r in session.scalars(query)
            ]

    def save_persona_check(
        self,
        call_id: uuid.UUID,
        model_id: str,
        prompt_hash: str,
        *,
        verdict: str,
        reason: str,
        usage: dict[str, Any] | None,
    ) -> bool:
        """Store a check unless this (call, model, prompt hash) has one. True if stored."""
        statement = (
            insert(PersonaCheckRow)
            .values(
                call_id=call_id,
                model_id=model_id,
                prompt_hash=prompt_hash,
                verdict=verdict,
                reason=reason,
                usage=usage,
            )
            .on_conflict_do_nothing()
            .returning(PersonaCheckRow.call_id)
        )
        with Session(self._engine) as session, session.begin():
            return session.execute(statement).first() is not None

    def persona_checks(self, model_id: str, prompt_hash: str) -> dict[uuid.UUID, str]:
        """{call id: verdict} for every call checked with this model and prompt."""
        query = select(PersonaCheckRow).where(
            PersonaCheckRow.model_id == model_id, PersonaCheckRow.prompt_hash == prompt_hash
        )
        with Session(self._engine) as session:
            return {r.call_id: r.verdict for r in session.scalars(query)}

    def save_label(self, call_id: uuid.UUID, criterion: str, round_: int, value: str) -> None:
        """Store a Label as it's given; answering the same question again replaces it."""
        statement = insert(LabelRow).values(
            call_id=call_id, criterion=criterion, round=round_, value=value
        )
        statement = statement.on_conflict_do_update(
            index_elements=["call_id", "criterion", "round"],
            set_={"value": value, "created_at": func.now()},
        )
        with Session(self._engine) as session, session.begin():
            session.execute(statement)

    def labels(self, round_: int) -> dict[tuple[uuid.UUID, str], str]:
        """Every Label of a round: {(call id, criterion): value}."""
        query = select(LabelRow).where(LabelRow.round == round_)
        with Session(self._engine) as session:
            return {(r.call_id, r.criterion): r.value for r in session.scalars(query)}

    def last_label_at(self, round_: int) -> datetime | None:
        query = select(func.max(LabelRow.created_at)).where(LabelRow.round == round_)
        with Session(self._engine) as session:
            return session.scalar(query)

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
