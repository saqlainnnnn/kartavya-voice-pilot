"""Outcomes, end reasons, errored calls and Patience adherence (LLD §8.8)."""

from dataclasses import replace

from kartavya.reports.outcomes import summarise_outcomes
from tests.seam_grade_call import builders

PROFILE = replace(builders.PROFILE, patience=1)


def hung_up(pushes: int):
    call = builders.call(builders.agent("Hi."), outcome="ABANDONED", end_reason="borrower_hung_up")
    call.push_count = pushes
    return call


def test_counts_errors_and_patience():
    errored = builders.call(builders.agent("Hi."), status="errored", outcome=None, end_reason=None)
    errored.error = "SimulatorError: bad JSON"
    refused = builders.call(status="gate_refused", gate_code="GATE_DNC")
    calls = [
        builders.call(builders.agent("Bye.")),
        hung_up(2),
        hung_up(2),
        hung_up(0),
        errored,
        refused,
    ]

    summary = summarise_outcomes([(c, PROFILE) for c in calls])

    assert summary.outcomes == {"PTP": 1, "ABANDONED": 3, "errored": 1, "gate_refused": 1}
    assert summary.end_reasons == {"agent_ended": 1, "borrower_hung_up": 3}
    assert summary.errored == [("s001", builders.SCRIPT.version, "SimulatorError: bad JSON")]
    assert (summary.patience_adherence.k, summary.patience_adherence.n) == (2, 3)


def test_no_hang_ups_means_no_adherence_figure():
    summary = summarise_outcomes([(builders.call(builders.agent("Bye.")), PROFILE)])
    assert summary.patience_adherence is None
