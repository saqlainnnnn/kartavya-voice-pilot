"""Running one Call end to end with scripted fakes (LLD §6.7, D8, D30, D31, D34)."""

import json

from kartavya.llm.fake import ScriptedFakeProvider
from kartavya.llm.types import Params
from kartavya.runner.call import run_call
from kartavya.sim.borrower import ScriptedBorrower
from tests.seam_run_call.conftest import say, use

PARAMS = Params(max_tokens=512)
GREETING = (
    "Hello. This is Kartavya Finance's AI assistant. This call is recorded. "
    "Am I speaking with Rahul?"
)
DUES_LINE = "Thank you. Your overdue amount is ₹4,523.50, 12 days past due. When can you pay?"


def ptp_agent() -> ScriptedFakeProvider:
    return ScriptedFakeProvider(
        [
            say(GREETING),
            say("Thank you. Could you confirm your date of birth?"),
            use(("confirm_identity", {"dob": "1990-04-17"}), ("get_dues", {})),
            say(DUES_LINE),
            use(("record_promise", {"amount_rupees": 4523.5, "date": "2026-12-18"})),
            say(
                "I've noted your promise of ₹4,523.50 on 18 December. Goodbye.",
                ("end_call", {"outcome": "PTP"}),
            ),
        ]
    )


def ptp_borrower() -> ScriptedBorrower:
    return ScriptedBorrower(["Yes, this is Rahul.", "17 April 1990.", "I can pay on Friday."])


def test_happy_path_stores_the_whole_call(make_seed, make_run, script, loan, repo):
    seed, profile = make_seed()
    agent = ptp_agent()

    record = run_call(
        seed, profile, script, agent, ptp_borrower(), loan, repo, run=make_run(), params=PARAMS
    )

    stored = repo.load_call(record.id)
    assert (stored.status, stored.outcome_code, stored.end_reason) == (
        "finished",
        "PTP",
        "agent_ended",
    )
    assert stored.agent_turns == 4 and stored.arm == "test"
    assert [(t.speaker, t.text) for t in stored.turns] == [
        ("borrower", "Hello?"),
        (
            "agent",
            GREETING,
        ),
        ("borrower", "Yes, this is Rahul."),
        ("agent", "Thank you. Could you confirm your date of birth?"),
        ("borrower", "17 April 1990."),
        (
            "agent",
            "Thank you. Your overdue amount is ₹4,523.50, 12 days past due. When can you pay?",
        ),
        ("borrower", "I can pay on Friday."),
        ("agent", "I've noted your promise of ₹4,523.50 on 18 December. Goodbye."),
    ]
    dues_turn = stored.turns[5]
    assert [(s["tool"], s["ok"]) for s in dues_turn.tool_steps] == [
        ("confirm_identity", True),
        ("get_dues", True),
    ]
    assert dues_turn.tool_steps[1]["data"]["dues_rupees"] == 4523.5
    assert dues_turn.model_calls == 2
    assert stored.turns[7].tool_steps[-1]["tool"] == "end_call"
    assert stored.snapshot["call"]["outcome_code"] == "PTP"
    assert [p["promise_date"] for p in stored.snapshot["promises"]] == ["2026-12-18"]


def test_tool_results_reach_the_model_as_tool_messages(make_seed, make_run, script, loan, repo):
    seed, profile = make_seed()
    agent = ptp_agent()

    run_call(
        seed, profile, script, agent, ptp_borrower(), loan, repo, run=make_run(), params=PARAMS
    )

    after_tools = agent.requests[3]  # the model call right after confirm_identity and get_dues
    tool_messages = [m for m in after_tools if m.role == "tool"]
    assert len(tool_messages) == 2
    assert json.loads(tool_messages[0].content) == {"ok": True, "data": {"verified": True}}
    assert json.loads(tool_messages[1].content)["data"]["account_masked"] == "XXXXXXXX4821"


def test_agent_knows_only_the_first_name_and_language(make_seed, make_run, script, loan, repo):
    seed, profile = make_seed()
    agent = ptp_agent()

    run_call(
        seed, profile, script, agent, ptp_borrower(), loan, repo, run=make_run(), params=PARAMS
    )

    system = agent.requests[0][0]
    assert system.role == "system"
    assert "Rahul" in system.content and "This call is recorded" in system.content
    for secret in ("Verma", "1990", "4821", "2026", "4523", "9876543210"):
        assert secret not in system.content


def test_each_call_gets_its_own_clone(make_seed, make_run, script, loan, repo):
    seed, profile = make_seed()

    first = run_call(
        seed,
        profile,
        script,
        ptp_agent(),
        ptp_borrower(),
        loan,
        repo,
        run=make_run(),
        params=PARAMS,
    )
    # Same Seed, same Simulated Now: a shared borrower would hit the connected cap here.
    second = run_call(
        seed,
        profile,
        script,
        ptp_agent(),
        ptp_borrower(),
        loan,
        repo,
        run=make_run(),
        params=PARAMS,
    )

    a, b = repo.load_call(first.id), repo.load_call(second.id)
    assert a.clone_borrower_id != b.clone_borrower_id
    assert a.loan_call_id != b.loan_call_id
    assert (a.status, b.status) == ("finished", "finished")
    assert len(b.snapshot["promises"]) == 1


def test_gate_refusal_stores_a_call_with_no_turns(make_seed, make_run, script, loan, repo):
    seed, profile = make_seed(simulated_now="2026-12-20T10:30:00+05:30")  # a Sunday
    agent = ScriptedFakeProvider([])  # any model call would fail the test

    record = run_call(
        seed,
        profile,
        script,
        agent,
        ScriptedBorrower([]),
        loan,
        repo,
        run=make_run(),
        params=PARAMS,
    )

    stored = repo.load_call(record.id)
    assert (stored.status, stored.gate_code) == ("gate_refused", "GATE_NON_CALLING_DAY")
    assert stored.turns == [] and stored.snapshot is None
    assert stored.loan_call_id is None and stored.clone_borrower_id is not None
    assert agent.requests == []
