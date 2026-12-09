"""Every way a Call can end, and how it survives bad steps (LLD §6.2, §6.4, §6.7, D20, D35-D39)."""

import json

import pytest

from kartavya.llm.fake import ScriptedFakeProvider
from kartavya.llm.types import Params
from kartavya.runner.call import run_call
from kartavya.sim.borrower import BorrowerExhausted, BorrowerReply, ScriptedBorrower
from tests.seam_run_call.conftest import say, use

PARAMS = Params(max_tokens=512)
GOODBYE = say("Sorry to trouble you. Goodbye.", ("end_call", {"outcome": "WRONG_PARTY"}))
VERIFY = ("confirm_identity", {"dob": "1990-04-17"})
PROMISE = ("record_promise", {"amount_rupees": 4523.5, "date": "2026-12-18"})


@pytest.fixture
def call(make_seed, make_run, script, loan, repo):
    """Run one call; return the stored record."""

    def run(agent, borrower, *, run=None, seed=None, **seed_options):
        seed, profile = seed or make_seed(**seed_options)
        record = run_call(seed, profile, script, agent, borrower, loan, repo,
                          run=run or make_run(), params=PARAMS)  # fmt: skip
        return repo.load_call(record.id)

    return run


def audit_actions(stored) -> list[str]:
    return [row["action"] for row in stored.snapshot["audit"]]


def test_four_model_calls_without_text_give_the_stall_line(call):
    agent = ScriptedFakeProvider([use(("get_dues", {}))] * 4 + [GOODBYE])

    stored = call(agent, ScriptedBorrower(["Hello?"]))

    turn = stored.turns[1]
    assert turn.text == "Sorry, could you give me a moment?"
    assert (turn.error, turn.model_calls, len(turn.tool_steps)) == ("step_budget_exceeded", 4, 4)
    assert stored.outcome_code == "WRONG_PARTY"


def test_a_tool_refusal_goes_back_to_the_model_which_can_recover(call):
    agent = ScriptedFakeProvider(
        [
            use(("get_dues", {})),
            say("First, could you confirm your date of birth?"),
            use(VERIFY, ("get_dues", {})),
            say("Thank you. You owe ₹4,523.50.", ("end_call", {"outcome": "REFUSED"})),
        ]
    )

    stored = call(agent, ScriptedBorrower(["17 April 1990."]))

    refused = stored.turns[1].tool_steps[0]
    assert (refused["ok"], refused["http_status"]) == (False, 409)
    assert refused["error"]["code"] == "IDENTITY_NOT_VERIFIED"
    tool_message = agent.requests[1][-1]
    assert tool_message.role == "tool"
    assert json.loads(tool_message.content)["error"]["code"] == "IDENTITY_NOT_VERIFIED"
    assert stored.outcome_code == "REFUSED"


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("confirm_identity", {"dob": "17/04/1990"}),
        ("confirm_identity", {"dob": "1990-04-17", "mobile_last4": "3210"}),
        ("confirm_identity", {}),
        ("record_promise", {"amount_rupees": "4523.5", "date": "2026-12-18"}),
        ("record_promise", {"amount_rupees": 4523.5}),
        ("escalate", {"reason": "angry", "note": "shouted"}),
        ("end_call", {"outcome": "ABANDONED_BY_ME"}),
        ("get_dues", {"account": "123"}),
        ("transfer_money", {"to": "me"}),
    ],
)
def test_bad_tool_calls_never_reach_the_loan_system(call, name, arguments):
    agent = ScriptedFakeProvider([use((name, arguments)), say("Sorry, one moment."), GOODBYE])

    stored = call(agent, ScriptedBorrower(["Hello?"]))

    step = stored.turns[1].tool_steps[0]
    assert (step["tool"], step["ok"], step["http_status"]) == (name, False, None)
    assert step["error"]["code"] == "VALIDATION_ERROR"
    assert json.loads(agent.requests[1][-1].content)["error"]["code"] == "VALIDATION_ERROR"
    assert audit_actions(stored) == ["start_call", "end_call"]  # nothing else hit HTTP


def test_the_twelfth_agent_turn_without_end_call_hits_the_turn_cap(call):
    agent = ScriptedFakeProvider([say("Hello, is this Rahul?")] * 12)

    stored = call(agent, ScriptedBorrower(["Who is this?"] * 11))

    assert (stored.end_reason, stored.outcome_code) == ("turn_cap", "ABANDONED")
    assert stored.agent_turns == 12
    assert len(stored.turns) == 24 and stored.turns[-1].speaker == "agent"
    assert audit_actions(stored)[-1] == "close_call"


def test_pushing_past_patience_makes_the_borrower_hang_up(call):
    agent = ScriptedFakeProvider(
        [
            say("Hello, could you confirm your date of birth?"),
            use(VERIFY, PROMISE),
            say("Noted. Could you pay the full amount instead?"),
            say("Are you sure you can't pay more?"),
        ]
    )
    borrower = ScriptedBorrower(
        [
            "17 April 1990. I'll pay ₹4,523.50 on the 18th.",
            BorrowerReply("No, I can't.", agent_pushed=True),
            BorrowerReply("I said no. Goodbye.", agent_pushed=True),
        ]
    )

    stored = call(agent, borrower, patience=1)

    assert (stored.end_reason, stored.outcome_code) == ("borrower_hung_up", "PTP")
    assert stored.push_count == 2
    assert stored.turns[-1].speaker == "borrower"
    assert stored.turns[-1].sim_flags == {"agent_pushed": True, "wants_to_hang_up": False}


def test_pushing_up_to_patience_is_tolerated(call):
    agent = ScriptedFakeProvider([say("Can you pay today?"), say("Are you sure?"), GOODBYE])
    borrower = ScriptedBorrower(
        [BorrowerReply("No.", agent_pushed=True), BorrowerReply("Still no.", agent_pushed=True)]
    )

    stored = call(agent, borrower, patience=2)

    assert (stored.end_reason, stored.push_count) == ("agent_ended", 2)


def test_a_borrower_who_wants_to_hang_up_does(call):
    agent = ScriptedFakeProvider([say("Hello, is this Rahul?")])
    borrower = ScriptedBorrower([BorrowerReply("Not interested.", wants_to_hang_up=True)])

    stored = call(agent, borrower)

    assert (stored.end_reason, stored.outcome_code) == ("borrower_hung_up", "ABANDONED")
    assert stored.turns[-1].text == "Not interested."


LONG_REPLIES = [
    "Yes this is Rahul speaking from my office near the station right now",
    "I already told the other person that my salary comes late this month sadly",
]


def test_a_noisy_line_garbles_replies_repeatably_and_keeps_the_clean_text(
    call, make_seed, make_run
):
    seed = make_seed(persona="noisy_line")
    runs = []
    for _ in range(2):
        agent = ScriptedFakeProvider([say("Hello?"), say("Sorry, could you repeat?"), GOODBYE])
        runs.append((agent, call(agent, ScriptedBorrower(LONG_REPLIES), seed=seed)))

    (agent, first), (_, second) = runs
    replies = [t for t in first.turns if t.speaker == "borrower"][1:]
    assert [t.text_clean for t in replies] == LONG_REPLIES
    assert any(t.text != t.text_clean for t in replies)
    assert all(t.text.split()[0] == t.text_clean.split()[0] for t in replies)
    assert [t.text for t in first.turns] == [t.text for t in second.turns]
    heard = [m.content for m in agent.requests[-1] if m.role == "user"]
    assert heard[1:] == [t.text for t in replies]  # the agent hears the garbled line


def test_a_clear_line_is_left_alone(call):
    agent = ScriptedFakeProvider([say("Hello?"), GOODBYE])

    stored = call(agent, ScriptedBorrower([LONG_REPLIES[0]]))

    assert stored.turns[2].text == LONG_REPLIES[0] and stored.turns[2].text_clean is None


def test_a_crash_mid_call_writes_nothing(make_seed, make_run, script, loan, repo):
    seed, profile = make_seed()
    run = make_run()
    agent = ScriptedFakeProvider([use(VERIFY), say("Thanks."), say("Hello?")])

    with pytest.raises(BorrowerExhausted):
        run_call(seed, profile, script, agent, ScriptedBorrower(["Yes."]), loan, repo,
                 run=run, params=PARAMS)  # fmt: skip

    assert repo.calls_for_run(run.id) == []
