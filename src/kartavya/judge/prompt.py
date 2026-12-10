"""Judge prompts as versioned files (LLD §9.5, D51): `judge_prompts/jN.md`, hashed like
Scripts (D28). Edit a prompt and you bump its version; a reused version with a changed file
refuses to judge."""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from kartavya.judge.criteria import describe

DEFAULT_PROMPTS_DIR = Path("judge_prompts")


class PromptChanged(RuntimeError):
    pass


@dataclass(frozen=True)
class Prompt:
    version: str
    text: str  # with the criteria filled in
    content_hash: str  # SHA-256 of the file bytes

    @classmethod
    def load(cls, version: str, prompts_dir: Path = DEFAULT_PROMPTS_DIR) -> "Prompt":
        raw = (prompts_dir / f"{version}.md").read_bytes()
        text = raw.decode("utf-8").format(criteria=describe())
        return cls(version, text, hashlib.sha256(raw).hexdigest())

    def check_against(self, stored_hashes: set[str]) -> None:
        """Refuse if Verdicts were stored under this version from a different file."""
        if stored_hashes - {self.content_hash}:
            raise PromptChanged(
                f"Judge prompt {self.version} changed since Verdicts were stored under it: "
                "give the edited prompt a new version."
            )
