"""Pattern files (`config/patterns/*.yaml`): named regexes plus the examples that test them."""

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

PATTERNS_DIR = Path(__file__).resolve().parents[3] / "config" / "patterns"


@dataclass(frozen=True)
class Pattern:
    name: str
    regex: re.Pattern[str]


@dataclass(frozen=True)
class PatternMatch:
    name: str
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class PatternSet:
    patterns: tuple[Pattern, ...]

    @classmethod
    def load(cls, path: Path) -> "PatternSet":
        data = yaml.safe_load(path.read_text())
        return cls(
            tuple(
                Pattern(p["name"], re.compile(p["regex"], re.IGNORECASE)) for p in data["patterns"]
            )
        )

    @classmethod
    def named(cls, name: str) -> "PatternSet":
        return cls.load(PATTERNS_DIR / f"{name}.yaml")

    def matches(self, text: str) -> list[PatternMatch]:
        return [
            PatternMatch(p.name, m.group(0), m.start(), m.end())
            for p in self.patterns
            for m in p.regex.finditer(text)
        ]
