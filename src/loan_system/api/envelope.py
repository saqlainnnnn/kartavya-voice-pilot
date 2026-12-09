from typing import Any


def ok(data: Any) -> dict[str, Any]:
    """The success envelope every Loan System route returns (LLD D17)."""
    return {"ok": True, "data": data}
