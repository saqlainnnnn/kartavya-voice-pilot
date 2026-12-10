"""One POST to a provider, with transport failures and bad bodies turned into `ProviderError`."""

from collections.abc import Callable
from typing import Any

import httpx

from kartavya.llm.errors import ModelError, ProviderError


def post_json(
    http: httpx.Client,
    path: str,
    body: dict[str, Any],
    headers: dict[str, str],
    *,
    vendor: str,
    on_error: Callable[[httpx.Response, dict[str, Any]], ModelError],
) -> dict[str, Any]:
    try:
        response = http.post(path, json=body, headers=headers)
    except httpx.HTTPError as exc:
        raise ProviderError(f"{vendor}: {type(exc).__name__}: {exc}") from exc
    payload = _json_or_none(response)
    if response.status_code >= 400:
        raise on_error(response, payload if isinstance(payload, dict) else {})
    if not isinstance(payload, dict):
        raise ProviderError(f"{vendor}: response is not a JSON object", status=response.status_code)
    return payload


def error_message(payload: dict[str, Any], response: httpx.Response) -> str:
    error = payload.get("error")
    if isinstance(error, dict) and isinstance(error.get("message"), str):
        return error["message"]
    return response.text[:500] or response.reason_phrase


def _json_or_none(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return None
