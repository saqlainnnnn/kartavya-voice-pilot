"""Scripts: the agent's instructions as versioned YAML (LLD §6.3, D28)."""

import hashlib
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict


class Grievance(BaseModel):
    name: str
    phone: str
    email: str


class Script(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: str
    instructions: str  # `{first_name}` is filled from the call context
    mandatory_opening: str
    grievance: Grievance
    grounding_allowlist: list[str] = []
    content_hash: str = ""  # SHA-256 of the file bytes, so an edited v1 can't pass as v1

    @classmethod
    def load(cls, path: Path) -> "Script":
        raw = path.read_bytes()
        data = yaml.safe_load(raw)
        return cls(**data, content_hash=hashlib.sha256(raw).hexdigest())
