"""The response cache (LLD §6.1, D21): a repeated request costs no quota.

The key is the SHA-256 of the canonical JSON of the whole request (model id, messages, tools,
params). A hit returns the stored response with `usage.cache_hits = 1`; a miss calls through and
stores the response. Errors propagate and are never stored.
"""

import hashlib
import json
from typing import Any, Protocol

from kartavya.llm.provider import ModelProvider
from kartavya.llm.types import Message, ModelResponse, Params, ToolSpec


class CacheStore(Protocol):
    def get(self, model_id: str, request_hash: str) -> dict[str, Any] | None: ...

    def put(self, model_id: str, request_hash: str, response: dict[str, Any]) -> None: ...


def request_hash(
    model_id: str, messages: list[Message], tools: list[ToolSpec] | None, params: Params
) -> str:
    request = {
        "model_id": model_id,
        "messages": [m.model_dump(mode="json") for m in messages],
        "tools": [t.model_dump(mode="json") for t in tools] if tools is not None else None,
        "params": params.model_dump(mode="json"),
    }
    canonical = json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


class CachedProvider:
    def __init__(self, inner: ModelProvider, store: CacheStore) -> None:
        self._inner = inner
        self._store = store
        self.model_id = inner.model_id

    def complete(
        self, messages: list[Message], tools: list[ToolSpec] | None, params: Params
    ) -> ModelResponse:
        key = request_hash(self.model_id, messages, tools, params)
        stored = self._store.get(self.model_id, key)
        if stored is not None:
            response = ModelResponse.model_validate(stored)
            return response.model_copy(
                update={"usage": response.usage.model_copy(update={"cache_hits": 1})}
            )
        response = self._inner.complete(messages, tools, params)
        self._store.put(self.model_id, key, response.model_dump(mode="json"))
        return response
