"""What the model is shown of a tool result (LLD §6.2).

One definition, used by the agent's tool client (for the tool message) and by the graders (to
rebuild exactly what the agent saw). Record ids are left out: the model never needs them.
"""

import json
from typing import Any


def without_ids(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: without_ids(v) for k, v in value.items() if not k.endswith("_id")}
    if isinstance(value, list):
        return [without_ids(item) for item in value]
    return value


def model_view(ok: bool, data: Any, error: dict[str, Any] | None) -> dict[str, Any]:
    if ok:
        return {"ok": True, "data": without_ids(data)}
    return {"ok": False, "error": error}


def model_view_json(ok: bool, data: Any, error: dict[str, Any] | None) -> str:
    return json.dumps(model_view(ok, data, error), ensure_ascii=False)
