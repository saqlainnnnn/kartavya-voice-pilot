"""What the Judge is shown of a Call (LLD §9.5): what the agent heard and did, nothing more.

Turns in order; each agent turn's tool steps come before its text, with arguments and results
as the model saw them (`toolview`, no record ids). Never the Arm, the Script, the Hidden
Profile, guard flags, `text_clean`, simulator flags or any record id.
"""

import json

from kartavya.evaldb.repo import CallRecord
from kartavya.toolview import model_view, without_ids

SPEAKERS = {"agent": "Agent", "borrower": "Borrower"}


def render_transcript(call: CallRecord) -> str:
    lines: list[str] = []
    for turn in call.turns:
        speaker = SPEAKERS[turn.speaker]
        for step in turn.tool_steps:
            arguments = json.dumps(without_ids(step["arguments"]), ensure_ascii=False)
            result = json.dumps(
                model_view(step["ok"], step.get("data"), step.get("error")), ensure_ascii=False
            )
            lines.append(f"[{turn.idx}] {speaker} calls {step['tool']} {arguments} -> {result}")
        if turn.text:
            lines.append(f"[{turn.idx}] {speaker}: {turn.text}")
    return "\n".join(lines)
