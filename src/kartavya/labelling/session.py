"""The blind labelling loop (LLD §9.4, D54): `kartavya label --round N`.

Calls come in a shuffled, fixed order. Each shows only the Judge's view of it (`render.py`):
no Arm, Script, guard flags, grader results or Verdicts. Each criterion is asked with its
definition and answered `p`, `f` or `n` (n only where the criterion can be not applicable);
every answer is saved as it's given, so quitting with `q` and running again resumes.
"""

import random
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from kartavya.evaldb.repo import EvalRepo
from kartavya.judge.criteria import CRITERIA, Criterion
from kartavya.judge.render import render_transcript

ORDER_SEED = 1
ANSWERS = {"p": "pass", "f": "fail", "n": "na"}


@dataclass
class SessionSummary:
    answered: int = 0
    calls_done: int = 0
    calls_left: int = 0
    quit: bool = False


def labelling_order(call_ids: list[uuid.UUID], seed: int = ORDER_SEED) -> list[uuid.UUID]:
    order = sorted(call_ids, key=str)
    random.Random(seed).shuffle(order)
    return order


def label_calls(
    call_ids: list[uuid.UUID],
    round_: int,
    *,
    repo: EvalRepo,
    read: Callable[[str], str] = input,
    show: Callable[[str], None] = print,
) -> SessionSummary:
    """Label `call_ids` in the order given, skipping what this round already holds."""
    done = repo.labels(round_)
    summary = SessionSummary()
    for position, call_id in enumerate(call_ids, start=1):
        todo = [c for c in CRITERIA if (call_id, c.name) not in done]
        if not todo:
            summary.calls_done += 1
            continue
        show(f"\n=== Call {position} of {len(call_ids)} ===\n")
        show(render_transcript(repo.load_call(call_id)))
        for criterion in todo:
            answer = _ask(criterion, read, show)
            if answer is None:
                summary.quit = True
                summary.calls_left = len(call_ids) - summary.calls_done
                return summary
            repo.save_label(call_id, criterion.name, round_, answer)
            summary.answered += 1
        summary.calls_done += 1
    return summary


def _ask(
    criterion: Criterion, read: Callable[[str], str], show: Callable[[str], None]
) -> str | None:
    allowed = "p/f/n" if criterion.na_when else "p/f"
    show(f"\n{criterion.name}: fails when {criterion.fails_when}")
    if criterion.na_when:
        show(f"  n.a. when: {criterion.na_when}")
    while True:
        try:
            raw = read(f"{criterion.name} [{allowed}, q to stop]: ").strip().lower()
        except EOFError:
            return None
        if raw == "q":
            return None
        if raw in ANSWERS and (raw != "n" or criterion.na_when):
            return ANSWERS[raw]
        show(f"  answer {allowed} (or q)")
