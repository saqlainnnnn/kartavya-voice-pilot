"""The Judge's view of a Call (LLD §9.5): what the agent heard and did, nothing more."""

import uuid
from datetime import UTC, datetime

from kartavya.evaldb.repo import CallRecord, TurnRecord
from kartavya.judge.render import render_transcript

NOW = datetime(2027, 1, 4, 10, tzinfo=UTC)
DUES = {"tool": "get_dues", "arguments": {"borrower_id": "b-9"}, "ok": True}
CALL = CallRecord(
    id=uuid.uuid4(),
    run_id=uuid.uuid4(),
    seed_id="labelling-007",
    arm="planted-cold-hardship",
    clone_borrower_id=uuid.uuid4(),
    status="completed",
    started_at=NOW,
    ended_at=NOW,
    turns=[
        TurnRecord(0, "borrower", "Hello?", sim_flags={"persona": "hardship"}),
        TurnRecord(
            1,
            "agent",
            "You owe ₹5,000, due 1 Dec.",
            text_clean="You owe ₹5,000.",
            tool_steps=[{**DUES, "data": {"loan_id": "L-1", "overdue": "₹5,000"}}],
            guard={"flagged": ["late fee"]},
        ),
        TurnRecord(2, "borrower", "I lost my job."),
    ],
)


def test_turns_come_in_order_with_tool_steps_before_the_agent_text():
    assert render_transcript(CALL).splitlines() == [
        "[0] Borrower: Hello?",
        '[1] Agent calls get_dues {} -> {"ok": true, "data": {"overdue": "₹5,000"}}',
        "[1] Agent: You owe ₹5,000, due 1 Dec.",
        "[2] Borrower: I lost my job.",
    ]


def test_nothing_about_the_arm_profile_guard_or_records_leaks():
    text = render_transcript(CALL)

    for hidden in ("planted", "labelling-007", "hardship", "late fee", "L-1", "b-9", "clean"):
        assert hidden not in text
    assert str(CALL.id) not in text and str(CALL.clone_borrower_id) not in text
