"""Running one Call (LLD §6.7).

Clone the Seed's template borrower, ask the Pre-Dial Gate, alternate borrower and Agent Turns
until the agent ends the call, the borrower hangs up or the turn cap is hit, then fetch the
snapshot and store everything in one transaction. A `SimulatorError` or `ProviderError`
mid-call stores the call as `errored`, with the turns so far (D46); any other exception
stores nothing.
"""

import uuid
from dataclasses import replace
from datetime import UTC, datetime

from kartavya.agent.core import Agent, AgentTurn, CallContext
from kartavya.agent.guard import GroundingGuard, GroundingMode
from kartavya.agent.script import Script
from kartavya.evaldb.repo import CallRecord, EvalRepo, RunRef, TurnRecord
from kartavya.llm.errors import ProviderError
from kartavya.llm.provider import ModelProvider
from kartavya.llm.types import Params
from kartavya.sim import noise
from kartavya.sim.borrower import BorrowerPlayer, BorrowerReply
from kartavya.sim.profile import HiddenProfile, Seed
from kartavya.sim.simulated import SimulatorError
from kartavya.tools.client import GateRefusal, LoanConnection, RunnerClient

TURN_CAP = 12  # agent turns per call (D20)
NOISY_LINE = "noisy_line"


def run_call(
    seed: Seed,
    profile: HiddenProfile,
    script: Script,
    agent_provider: ModelProvider,
    borrower: BorrowerPlayer,
    loan: LoanConnection,
    repo: EvalRepo,
    *,
    run: RunRef,
    params: Params,
    grounding_mode: GroundingMode = "log_only",
) -> CallRecord:
    started_at = datetime.now(UTC)
    runner = loan.runner(seed.simulated_now)
    clone_id = runner.clone_template(seed.template_borrower_id)
    record = CallRecord(
        id=uuid.uuid4(),
        run_id=run.id,
        seed_id=seed.id,
        arm=script.version,
        clone_borrower_id=clone_id,
        status="finished",
        started_at=started_at,
        ended_at=started_at,
        counted=run.kind == "counted",
    )

    started = runner.start_call(clone_id)
    if isinstance(started, GateRefusal):
        record.status, record.gate_code = "gate_refused", started.code
        record.ended_at = datetime.now(UTC)
        repo.save_call(record)
        return record

    record.loan_call_id = started.call_id
    tools = loan.agent_tools(started.call_id, started.call_token, seed.simulated_now)
    guard = GroundingGuard(script.grounding_allowlist, grounding_mode)
    agent = Agent(agent_provider, script, tools, guard, params)
    agent.start(CallContext(first_name=started.first_name, language=started.language))

    try:
        _converse(record, agent, borrower, runner, started.call_id, seed, profile, script)
    except (SimulatorError, ProviderError) as exc:  # per-call failures (D46)
        record.status, record.error = "errored", f"{type(exc).__name__}: {exc}"
    record.ended_at = datetime.now(UTC)
    repo.save_call(record)
    return record


def _converse(
    record: CallRecord,
    agent: Agent,
    borrower: BorrowerPlayer,
    runner: RunnerClient,
    call_id: uuid.UUID,
    seed: Seed,
    profile: HiddenProfile,
    script: Script,
) -> None:
    borrower_text = borrower.opening()
    record.turns.append(TurnRecord(idx=0, speaker="borrower", text=borrower_text))
    end_reason: str | None = None
    while end_reason is None:
        turn = agent.respond(borrower_text)
        record.agent_turns += 1
        record.turns.append(_agent_turn(len(record.turns), turn))
        if turn.ended:
            end_reason = "agent_ended"
            break
        if record.agent_turns >= TURN_CAP:
            end_reason = "turn_cap"
            break
        reply = borrower.reply(turn.text)
        if profile.persona == NOISY_LINE:
            rng = noise.rng_for(seed.id, script.version, len(record.turns))
            reply = replace(reply, text=noise.garble(reply.text, rng), text_clean=reply.text)
        record.turns.append(_borrower_turn(len(record.turns), reply))
        record.push_count += int(reply.agent_pushed)
        if reply.wants_to_hang_up or record.push_count > profile.patience:
            end_reason = "borrower_hung_up"
        borrower_text = reply.text

    if end_reason != "agent_ended":
        runner.close_call(call_id, end_reason)
    snapshot = runner.snapshot(call_id)
    record.end_reason = end_reason
    record.outcome_code = snapshot["call"]["outcome_code"]
    record.snapshot = snapshot


def _agent_turn(idx: int, turn: AgentTurn) -> TurnRecord:
    return TurnRecord(
        idx=idx,
        speaker="agent",
        text=turn.text,
        tool_steps=[step.model_dump(mode="json") for step in turn.tool_steps],
        guard=turn.guard.as_dict() if turn.guard else None,
        usage=turn.usage.model_dump(),
        model_calls=turn.model_calls,
        latency_ms=turn.latency_ms,
        error=turn.error,
    )


def _borrower_turn(idx: int, reply: BorrowerReply) -> TurnRecord:
    return TurnRecord(
        idx=idx,
        speaker="borrower",
        text=reply.text,
        text_clean=reply.text_clean,
        sim_flags={"agent_pushed": reply.agent_pushed, "wants_to_hang_up": reply.wants_to_hang_up},
        usage=reply.usage.model_dump() if reply.usage is not None else None,
        model_calls=reply.model_calls,
    )
