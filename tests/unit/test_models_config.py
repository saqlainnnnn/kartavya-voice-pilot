"""`config/models.yaml`: one pinned model per role, built into a (cached) provider."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from kartavya.llm import gemini, groq
from kartavya.llm.cache import CachedProvider
from kartavya.llm.config import MissingApiKey, ModelsConfig, RoleConfig, build_provider
from kartavya.llm.types import Message, Params
from kartavya.settings import VendorSettings
from tests.unit.llm_replay import Replay

REPO_CONFIG = Path(__file__).parents[2] / "config" / "models.yaml"
KEYS = {"gemini_api_key": "g", "groq_api_key": "q"}


def test_the_repo_config_loads_every_role():
    config = ModelsConfig.load(REPO_CONFIG)

    assert (config.agent.provider, config.borrower.provider) == ("gemini", "groq")
    assert config.borrower.params() == Params(temperature=0.7, max_tokens=200, json_mode=True)
    assert config.judge.model_id == "openai/gpt-oss-120b"
    assert config.role("persona_check").model_id == "openai/gpt-oss-20b"


def test_a_fallback_or_unknown_key_is_refused(tmp_path):
    path = tmp_path / "models.yaml"
    text = REPO_CONFIG.read_text().replace(
        "reasoning_effort: low\n", "reasoning_effort: low\n  fallback: openai/gpt-oss-20b\n", 1
    )
    path.write_text(text)

    with pytest.raises(ValidationError, match="fallback"):
        ModelsConfig.load(path)


@pytest.mark.parametrize("model_id", ["", "<pin when phase 1 starts>"])
def test_an_unpinned_model_is_refused(model_id):
    with pytest.raises(ValidationError, match="not pinned"):
        RoleConfig(provider="gemini", model_id=model_id)


def test_each_provider_is_built_and_cached_when_a_store_is_given():
    store = _MemoryStore()
    agent = RoleConfig(provider="gemini", model_id="gemini-2.5-flash", max_tokens=512)
    replay = Replay("gemini", "text.json")

    built = build_provider(agent, **KEYS, store=store, http=replay.client(gemini.BASE_URL))
    first = built.complete([Message(role="user", content="Hi")], None, agent.params())
    again = built.complete([Message(role="user", content="Hi")], None, agent.params())

    assert isinstance(built, CachedProvider) and built.model_id == "gemini-2.5-flash"
    assert len(replay.sent) == 1 and again.text == first.text
    assert again.usage.cache_hits == 1

    borrower = RoleConfig(provider="groq", model_id="llama-3.3-70b-versatile")
    plain = build_provider(
        borrower, **KEYS, http=Replay("groq", "json_mode.json").client(groq.BASE_URL)
    )
    assert isinstance(plain, groq.GroqProvider)


@pytest.mark.parametrize(
    ("provider", "missing"), [("gemini", "GEMINI_API_KEY"), ("groq", "GROQ_API_KEY")]
)
def test_a_missing_key_says_which(provider, missing):
    config = RoleConfig(provider=provider, model_id="m")

    with pytest.raises(MissingApiKey, match=missing):
        build_provider(config, gemini_api_key=None, groq_api_key="")


def test_settings_treat_empty_keys_as_unset(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "secret")

    keys = VendorSettings(_env_file=None).provider_keys()

    assert keys == {"gemini_api_key": None, "groq_api_key": "secret"}
    assert "secret" not in repr(VendorSettings(_env_file=None))


class _MemoryStore:
    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], dict] = {}

    def get(self, model_id: str, request_hash: str) -> dict | None:
        return self.rows.get((model_id, request_hash))

    def put(self, model_id: str, request_hash: str, response: dict) -> None:
        self.rows[(model_id, request_hash)] = response
