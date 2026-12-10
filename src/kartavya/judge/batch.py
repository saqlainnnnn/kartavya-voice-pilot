"""A Judge pass over a Run (LLD §9.5): `kartavya judge --run <id> --prompt jN`.

Skips Calls with no turns (gate-refused) and Calls already judged under this prompt version
and model. A Call whose reply stays invalid is reported and left for the next pass. The
daily quota running out stops the pass, and the next invocation resumes. A reply from any
model but the configured one stops the pass with nothing stored for that Call (D47, D50).
"""

import uuid
from dataclasses import dataclass, field

from kartavya.evaldb.repo import EvalRepo, VerdictKey
from kartavya.judge.judge import JudgeError, judge_call
from kartavya.judge.prompt import Prompt
from kartavya.llm.errors import ModelChanged, QuotaExhausted
from kartavya.llm.provider import ModelProvider
from kartavya.llm.types import Params


@dataclass
class JudgeSummary:
    judged: int = 0
    skipped: int = 0  # already judged, or no turns
    failed: list[tuple[uuid.UUID, str]] = field(default_factory=list)  # (call id, error)
    stopped: str | None = None  # quota or model_changed
    reason: str | None = None


def judge_run(
    run_id: uuid.UUID,
    *,
    repo: EvalRepo,
    provider: ModelProvider,
    prompt: Prompt,
    model_id: str,
    params: Params,
) -> JudgeSummary:
    prompt.check_against(repo.verdict_prompt_hashes(prompt.version))
    key = VerdictKey(prompt.version, prompt.content_hash, model_id)
    summary = JudgeSummary()
    for call_id in repo.calls_for_run(run_id):
        call = repo.load_call(call_id)
        if not call.turns or repo.verdicts(call_id, prompt.version, model_id):
            summary.skipped += 1
            continue
        try:
            judged = judge_call(call, provider, prompt, params)
        except JudgeError as exc:
            summary.failed.append((call_id, str(exc)))
            continue
        except QuotaExhausted as exc:
            summary.stopped, summary.reason = "quota", str(exc)
            return summary
        except ModelChanged as exc:
            summary.stopped, summary.reason = "model_changed", str(exc)
            return summary
        if judged.model_id != model_id:
            summary.stopped = "model_changed"
            summary.reason = f"the Judge answered as {judged.model_id}, not {model_id}"
            return summary
        repo.save_verdicts(call_id, key, judged.verdicts, judged.usage.model_dump())
        summary.judged += 1
    return summary
