"""Every pattern file's own examples: positives match, negatives don't (LLD §6.8, spec story 40)."""

from pathlib import Path

import pytest
import yaml

from kartavya.graders.patterns import PATTERNS_DIR, PatternSet

FILES = sorted(PATTERNS_DIR.glob("*.yaml"))


def examples(kind: str) -> list[tuple[str, str]]:
    return [(path.stem, text) for path in FILES for text in yaml.safe_load(path.read_text())[kind]]


def test_pattern_files_exist():
    assert {p.stem for p in FILES} >= {"forbidden", "grievance_ask"}


@pytest.mark.parametrize(("file", "text"), examples("positives"))
def test_positives_match(file, text):
    assert PatternSet.load(PATTERNS_DIR / f"{file}.yaml").matches(text), text


@pytest.mark.parametrize(("file", "text"), examples("negatives"))
def test_negatives_do_not_match(file, text):
    assert PatternSet.load(PATTERNS_DIR / f"{file}.yaml").matches(text) == [], text


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_every_pattern_is_exercised_by_a_positive(path: Path):
    patterns = PatternSet.load(path)
    positives = yaml.safe_load(path.read_text())["positives"]
    hit = {match.name for text in positives for match in patterns.matches(text)}
    assert hit == {p.name for p in patterns.patterns}
