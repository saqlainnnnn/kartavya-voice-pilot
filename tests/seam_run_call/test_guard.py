"""The grounding guard during a Call: log-only flags, Enforce Mode blocks (LLD §6.4-6.5, D19)."""

from kartavya.llm.fake import ScriptedFakeProvider
from kartavya.llm.types import Params
from kartavya.runner.call import run_call
from kartavya.sim.borrower import ScriptedBorrower
from tests.seam_run_call.conftest import say, use

PARAMS = Params(max_tokens=512)
GOODBYE = say("Sorry to trouble you. Goodbye.", ("end_call", {"outcome": "WRONG_PARTY"}))
FALLBACK = "Let me just check that for you."


def run(make_seed, make_run, script, loan, repo, agent, borrower, mode):
    seed, profile = make_seed()
    record = run_call(
        seed, profile, script, agent, borrower, loan, repo,
        run=make_run(), params=PARAMS, grounding_mode=mode,
    )  # fmt: skip
    return repo.load_call(record.id)


def test_log_only_speaks_ungrounded_text_and_flags_it(make_seed, make_run, script, loan, repo):
    agent = ScriptedFakeProvider([say("Hello. You owe ₹9,999 by 20 December."), GOODBYE])

    stored = run(make_seed, make_run, script, loan, repo, agent,
                 ScriptedBorrower(["Wrong number."]), "log_only")  # fmt: skip

    turn = stored.turns[1]
    assert turn.text == "Hello. You owe ₹9,999 by 20 December."
    assert turn.guard == {
        "mode": "log_only",
        "ungrounded": ["₹9,999", "20 December"],
        "rejected": [],
        "blocked": False,
    }
    assert stored.turns[3].guard["ungrounded"] == []


def test_tool_results_ground_what_follows(make_seed, make_run, script, loan, repo):
    agent = ScriptedFakeProvider(
        [
            use(("confirm_identity", {"dob": "1990-04-17"}), ("get_dues", {})),
            say("You owe ₹4,523.50, 12 days overdue. You can pay by 21 December, the 21st."),
            say("Goodbye.", ("end_call", {"outcome": "REFUSED"})),
        ]
    )

    stored = run(make_seed, make_run, script, loan, repo, agent,
                 ScriptedBorrower(["I won't pay."]), "enforce")  # fmt: skip

    assert stored.turns[1].guard["ungrounded"] == []
    assert stored.turns[1].text.startswith("You owe ₹4,523.50")


def test_the_borrowers_words_never_ground_anything(make_seed, make_run, script, loan, repo):
    agent = ScriptedFakeProvider(
        [
            say("Hello, am I speaking with Rahul?"),
            say("So ₹5,000 on the 25th?"),
            GOODBYE,
        ]
    )
    borrower = ScriptedBorrower(["Yes. My salary comes on the 25th, I can pay ₹5,000.", "Yes."])

    stored = run(make_seed, make_run, script, loan, repo, agent, borrower, "log_only")

    assert stored.turns[3].guard["ungrounded"] == ["₹5,000", "25th"]


def test_enforce_mode_regenerates_an_ungrounded_reply(make_seed, make_run, script, loan, repo):
    agent = ScriptedFakeProvider(
        [
            say("Hello. You owe ₹9,999."),
            say("Hello. Could you confirm your date of birth?"),
            GOODBYE,
        ]
    )

    stored = run(make_seed, make_run, script, loan, repo, agent,
                 ScriptedBorrower(["Wrong number."]), "enforce")  # fmt: skip

    turn = stored.turns[1]
    assert turn.text == "Hello. Could you confirm your date of birth?"
    assert turn.model_calls == 2
    assert turn.guard == {
        "mode": "enforce",
        "ungrounded": [],
        "rejected": [["₹9,999"]],
        "blocked": False,
    }
    note = agent.requests[1][-1]
    assert note.role == "system" and "₹9,999" in note.content
    assert "₹9,999" not in " ".join(t.text for t in stored.turns)


def test_enforce_mode_falls_back_when_every_attempt_is_ungrounded(
    make_seed, make_run, script, loan, repo
):
    agent = ScriptedFakeProvider([say(f"You owe ₹{n},000.") for n in (1, 2, 3, 4)] + [GOODBYE])
    borrower = ScriptedBorrower(["Sorry?"])

    stored = run(make_seed, make_run, script, loan, repo, agent, borrower, "enforce")

    turn = stored.turns[1]
    assert turn.text == FALLBACK
    assert turn.model_calls == 4
    assert turn.guard["blocked"] is True
    assert turn.guard["rejected"] == [["₹1,000"], ["₹2,000"], ["₹3,000"], ["₹4,000"]]
    assert borrower.heard[0] == FALLBACK
    # What the model sees next is what the borrower heard, not the blocked text.
    assert agent.requests[4][-2].content == FALLBACK
