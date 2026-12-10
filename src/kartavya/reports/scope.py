"""Which Runs a report metric may read (LLD §9.2, D52).

Labelling Runs hold Planted Failure calls and exist only to be labelled, and manual Runs are
hand-played: no metric ever reads either.
"""

METRIC_KINDS = frozenset({"counted", "dev"})


class NotAMetricRun(ValueError):
    pass


def check_metric_run(name: str, kind: str) -> None:
    if kind not in METRIC_KINDS:
        raise NotAMetricRun(f"Run {name} is a {kind} run: no report metric reads it.")
