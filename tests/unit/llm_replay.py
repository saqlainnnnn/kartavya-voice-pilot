"""Replay a recorded provider body through `httpx.MockTransport`, keeping what was sent."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

FIXTURES = Path(__file__).parent.parent / "fixtures" / "llm"


@dataclass
class Replay:
    vendor: str
    fixture: str
    status: int = 200
    headers: dict[str, str] = field(default_factory=dict)
    sent: list[httpx.Request] = field(default_factory=list)

    def client(self, base_url: str) -> httpx.Client:
        body = (FIXTURES / self.vendor / self.fixture).read_bytes()

        def handle(request: httpx.Request) -> httpx.Response:
            self.sent.append(request)
            return httpx.Response(
                self.status,
                content=body,
                headers={"content-type": "application/json", **self.headers},
            )

        return httpx.Client(transport=httpx.MockTransport(handle), base_url=base_url)

    @property
    def body(self) -> dict[str, Any]:
        """The JSON body of the one request sent."""
        assert len(self.sent) == 1
        return json.loads(self.sent[0].content)


def failing_client(base_url: str, exc: Exception) -> httpx.Client:
    def handle(request: httpx.Request) -> httpx.Response:
        raise exc

    return httpx.Client(transport=httpx.MockTransport(handle), base_url=base_url)
