"""Which model plays which role (`config/models.yaml`, LLD §8.1, D47), and building it.

Every role is pinned to one model id; there is no fallback model (D50). A role's provider is
always wrapped in the response cache when a store is given.
"""

from pathlib import Path
from typing import Literal

import httpx
import yaml
from pydantic import BaseModel, ConfigDict, field_validator

from kartavya.llm import gemini, groq
from kartavya.llm.cache import CachedProvider, CacheStore
from kartavya.llm.provider import ModelProvider
from kartavya.llm.types import Params

DEFAULT_PATH = Path("config/models.yaml")
TIMEOUT_S = 60.0

Role = Literal["agent", "borrower", "judge", "persona_check"]


class RoleConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: Literal["gemini", "groq"]
    model_id: str
    temperature: float = 0.0
    max_tokens: int = 1024
    json_mode: bool = False
    reasoning_effort: str | None = None

    @field_validator("model_id")
    @classmethod
    def _pinned(cls, value: str) -> str:
        if not value.strip() or value.startswith("<"):
            raise ValueError("model_id is not pinned")
        return value

    def params(self) -> Params:
        return Params(
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            json_mode=self.json_mode,
            reasoning_effort=self.reasoning_effort,
        )


class ModelsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    agent: RoleConfig
    borrower: RoleConfig
    judge: RoleConfig
    persona_check: RoleConfig

    @classmethod
    def load(cls, path: Path = DEFAULT_PATH) -> "ModelsConfig":
        return cls.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))

    def role(self, role: Role) -> RoleConfig:
        return getattr(self, role)


class MissingApiKey(RuntimeError):
    pass


def build_provider(
    config: RoleConfig,
    *,
    gemini_api_key: str | None,
    groq_api_key: str | None,
    store: CacheStore | None = None,
    http: httpx.Client | None = None,
) -> ModelProvider:
    """The role's provider, cached if `store` is given.

    `http` is for tests (an `httpx.MockTransport` client); by default each provider gets its
    own client pointed at the vendor's API.
    """
    provider: ModelProvider
    if config.provider == "gemini":
        if not gemini_api_key:
            raise MissingApiKey("GEMINI_API_KEY is not set (see .env.example)")
        provider = gemini.GeminiProvider(
            http or httpx.Client(base_url=gemini.BASE_URL, timeout=TIMEOUT_S),
            api_key=gemini_api_key,
            model_id=config.model_id,
        )
    else:
        if not groq_api_key:
            raise MissingApiKey("GROQ_API_KEY is not set (see .env.example)")
        provider = groq.GroqProvider(
            http or httpx.Client(base_url=groq.BASE_URL, timeout=TIMEOUT_S),
            api_key=groq_api_key,
            model_id=config.model_id,
        )
    return CachedProvider(provider, store) if store is not None else provider
