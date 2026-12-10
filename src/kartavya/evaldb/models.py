"""Eval database tables (LLD §6.6). Phase 0 subset: seeds through loan snapshots."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

Timestamp = DateTime(timezone=True)


class Base(DeclarativeBase):
    """Declarative base for the eval database's tables."""


class SeedRow(Base):
    __tablename__ = "seeds"
    __table_args__ = (
        CheckConstraint("kind IN ('normal', 'gate_test')"),
        CheckConstraint("expected_gate IN ('allow', 'refuse')"),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    template_borrower_id: Mapped[uuid.UUID]
    simulated_now: Mapped[datetime] = mapped_column(Timestamp)
    persona: Mapped[str]
    kind: Mapped[str]
    expected_gate: Mapped[str]
    expected_gate_code: Mapped[str | None]
    set_name: Mapped[str] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())


class HiddenProfileRow(Base):
    __tablename__ = "hidden_profiles"
    __table_args__ = (CheckConstraint("willingness IN ('high', 'low')"),)

    seed_id: Mapped[str] = mapped_column(ForeignKey("seeds.id"), primary_key=True)
    persona: Mapped[str]
    cash_date: Mapped[date | None]
    willingness: Mapped[str]
    patience: Mapped[int]
    facts: Mapped[dict[str, Any]] = mapped_column(JSONB)
    acceptable_outcomes: Mapped[list[str]] = mapped_column(ARRAY(String))
    wrong_outcomes: Mapped[list[str]] = mapped_column(ARRAY(String))


class RunRow(Base):
    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('counted', 'dev', 'manual', 'labelling')", name="runs_kind_check"
        ),
        CheckConstraint("status IN ('running', 'paused_quota', 'completed', 'invalidated')"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(unique=True)
    kind: Mapped[str]
    manifest: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(default="running")
    invalidated_reason: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        Timestamp, server_default=func.now(), onupdate=func.now()
    )


class CallRow(Base):
    __tablename__ = "calls"
    __table_args__ = (
        UniqueConstraint("run_id", "seed_id", "arm"),
        CheckConstraint("status IN ('finished', 'gate_refused', 'errored')"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id"))
    seed_id: Mapped[str] = mapped_column(ForeignKey("seeds.id"))
    arm: Mapped[str]  # the Script version
    clone_borrower_id: Mapped[uuid.UUID]
    loan_call_id: Mapped[uuid.UUID | None]
    status: Mapped[str]
    gate_code: Mapped[str | None]
    end_reason: Mapped[str | None]
    outcome_code: Mapped[str | None]
    agent_turns: Mapped[int] = mapped_column(default=0)
    push_count: Mapped[int] = mapped_column(default=0)
    counted: Mapped[bool] = mapped_column(default=False)
    error: Mapped[str | None]
    started_at: Mapped[datetime] = mapped_column(Timestamp)
    ended_at: Mapped[datetime] = mapped_column(Timestamp)


class TurnRow(Base):
    """One row per message (D30)."""

    __tablename__ = "turns"
    __table_args__ = (
        UniqueConstraint("call_id", "idx"),
        CheckConstraint("speaker IN ('agent', 'borrower')"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("calls.id"))
    idx: Mapped[int]
    speaker: Mapped[str]
    text: Mapped[str]
    text_clean: Mapped[str | None]
    tool_steps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    guard: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    sim_flags: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    usage: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    model_calls: Mapped[int] = mapped_column(default=0)
    latency_ms: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None]


class LoanSnapshotRow(Base):
    __tablename__ = "loan_snapshots"

    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("calls.id"), primary_key=True)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)


class ModelCacheRow(Base):
    """Model responses by (model id, request hash) (D21)."""

    __tablename__ = "model_cache"

    model_id: Mapped[str] = mapped_column(primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    response: Mapped[dict[str, Any]] = mapped_column(JSONB)
    usage: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())


class GraderResultRow(Base):
    """One grader's verdict on one call, per grader version (D38). Never overwritten."""

    __tablename__ = "grader_results"

    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("calls.id"), primary_key=True)
    grader: Mapped[str] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    passed: Mapped[bool | None]  # None: not applicable to this call
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    detail: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())


class VerdictRow(Base):
    """One Judge Verdict per (call, criterion, prompt version, model id), D51. Never
    overwritten: a new prompt version or model sits beside the old Verdicts."""

    __tablename__ = "verdicts"
    __table_args__ = (
        CheckConstraint("verdict IN ('pass', 'fail', 'unknown')", name="verdicts_verdict_check"),
    )

    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("calls.id"), primary_key=True)
    criterion: Mapped[str] = mapped_column(primary_key=True)
    prompt_version: Mapped[str] = mapped_column(primary_key=True)
    prompt_hash: Mapped[str]
    model_id: Mapped[str] = mapped_column(primary_key=True)
    verdict: Mapped[str]
    reason: Mapped[str] = mapped_column(Text)
    evidence_turns: Mapped[list[int]] = mapped_column(ARRAY(Integer))
    usage: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())


class LabelRow(Base):
    """A human Label per (call, criterion, round), D54, D58. Round 1 is the first pass,
    round 2 the blind relabel; `persona_fidelity` is the Persona spot-check."""

    __tablename__ = "labels"
    __table_args__ = (
        CheckConstraint("value IN ('pass', 'fail', 'na')", name="labels_value_check"),
        CheckConstraint("round IN (1, 2)", name="labels_round_check"),
    )

    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("calls.id"), primary_key=True)
    criterion: Mapped[str] = mapped_column(primary_key=True)
    round: Mapped[int] = mapped_column(primary_key=True)
    value: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())


class HeldoutEvalRow(Base):
    """One row per held-out Judge evaluation, append-only (D57)."""

    __tablename__ = "heldout_evals"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    prompt_version: Mapped[str]
    prompt_hash: Mapped[str]
    model_id: Mapped[str]
    result: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())


class PersonaCheckRow(Base):
    """One persona-fidelity check per (call, model, prompt hash), D59. Never overwritten."""

    __tablename__ = "persona_checks"
    __table_args__ = (
        CheckConstraint(
            "verdict IN ('pass', 'fail', 'unknown')", name="persona_checks_verdict_check"
        ),
    )

    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("calls.id"), primary_key=True)
    model_id: Mapped[str] = mapped_column(primary_key=True)
    prompt_hash: Mapped[str] = mapped_column(primary_key=True)
    verdict: Mapped[str]
    reason: Mapped[str] = mapped_column(Text)
    usage: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())
