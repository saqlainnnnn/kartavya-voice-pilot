"""The response cache: a repeated model request is answered from the eval database (D21, D39)."""

import pytest

from kartavya.evaldb.repo import ModelCacheStore
from kartavya.llm.cache import CachedProvider
from kartavya.llm.fake import ScriptedFakeProvider
from kartavya.llm.types import Message, ModelResponse, Params, Usage
from kartavya.runner.call import run_call
from tests.seam_run_call.test_run_call import ptp_agent, ptp_borrower

PARAMS = Params(max_tokens=512)


@pytest.fixture
def store(repo) -> ModelCacheStore:
    return repo.model_cache()


def test_a_replayed_call_makes_no_provider_calls_and_matches(
    make_seed, make_run, script, loan, repo, store
):
    seed, profile = make_seed()
    live = ptp_agent()
    first = run_call(seed, profile, script, CachedProvider(live, store), ptp_borrower(),
                     loan, repo, run=make_run(), params=PARAMS)  # fmt: skip
    replay = ScriptedFakeProvider([])  # any call through to it fails the test

    second = run_call(seed, profile, script, CachedProvider(replay, store), ptp_borrower(),
                      loan, repo, run=make_run(), params=PARAMS)  # fmt: skip

    a, b = repo.load_call(first.id), repo.load_call(second.id)
    assert len(live.requests) == 6 and replay.requests == []
    assert [(t.speaker, t.text) for t in a.turns] == [(t.speaker, t.text) for t in b.turns]
    assert (b.status, b.outcome_code) == ("finished", "PTP")
    agent_turns = [t for t in b.turns if t.speaker == "agent"]
    assert sum(t.usage["cache_hits"] for t in agent_turns) == 6
    assert all(t.usage["cache_hits"] == 0 for t in a.turns if t.speaker == "agent")


def test_the_model_never_sees_record_ids(make_seed, make_run, script, loan, repo):
    seed, profile = make_seed()
    agent = ptp_agent()

    stored = repo.load_call(run_call(seed, profile, script, agent, ptp_borrower(), loan, repo,
                                     run=make_run(), params=PARAMS).id)  # fmt: skip

    promise_step = stored.turns[7].tool_steps[0]
    assert promise_step["tool"] == "record_promise" and "promise_id" in promise_step["data"]
    shown = [m.content for m in agent.requests[5] if m.role == "tool"][-1]
    assert "promise_id" not in shown and '"amount_rupees": 4523.5' in shown


# --- The wrapper on its own ---------------------------------------------------------------

HELLO = [Message(role="user", content="Hello?")]


def reply(text: str) -> ModelResponse:
    return ModelResponse(
        text=text, usage=Usage(input_tokens=5, output_tokens=2), model_id="m", finish_reason="stop"
    )


def test_hits_return_the_stored_response_marked_as_cached(store):
    inner = ScriptedFakeProvider([reply("Hi.")], model_id="m")
    cached = CachedProvider(inner, store)

    miss = cached.complete(HELLO, None, PARAMS)
    hit = cached.complete(HELLO, None, PARAMS)

    assert len(inner.requests) == 1
    assert (miss.text, miss.usage.cache_hits) == ("Hi.", 0)
    assert (hit.text, hit.usage.cache_hits) == ("Hi.", 1)
    assert (hit.usage.input_tokens, hit.usage.output_tokens) == (5, 2)


@pytest.mark.parametrize(
    "change",
    [
        {"messages": [Message(role="user", content="Hello? ")]},
        {"params": Params(max_tokens=513)},
        {"params": Params(max_tokens=512, temperature=0.7)},
        {"model_id": "other-model"},
    ],
    ids=["messages", "max-tokens", "temperature", "model"],
)
def test_any_change_to_the_request_is_a_miss(store, change):
    first = ScriptedFakeProvider([reply("One.")], model_id="m")
    CachedProvider(first, store).complete(HELLO, None, PARAMS)
    second = ScriptedFakeProvider([reply("Two.")], model_id=change.get("model_id", "m"))

    response = CachedProvider(second, store).complete(
        change.get("messages", HELLO), None, change.get("params", PARAMS)
    )

    assert response.text == "Two." and len(second.requests) == 1


def test_errors_are_never_cached(store):
    calls = []

    def flaky(messages):
        calls.append(1)
        if len(calls) == 1:
            raise TimeoutError("provider timed out")
        return reply("Recovered.")

    cached = CachedProvider(ScriptedFakeProvider(flaky, model_id="m"), store)

    with pytest.raises(TimeoutError):
        cached.complete(HELLO, None, PARAMS)
    assert cached.complete(HELLO, None, PARAMS).text == "Recovered."
    assert cached.complete(HELLO, None, PARAMS).usage.cache_hits == 1
    assert len(calls) == 2
