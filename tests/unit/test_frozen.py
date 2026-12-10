"""`config/frozen.yaml` loads, and refuses values that can't be probabilities."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from kartavya.frozen import Frozen

REPO_FILE = Path(__file__).parents[2] / "config" / "frozen.yaml"


def test_the_repo_file_holds_the_spec_values():
    params = Frozen.load(REPO_FILE).promise_kept

    assert (params.before_cash_date, params.high_willingness, params.low_willingness) == (
        0.20,
        0.90,
        0.60,
    )
    assert params.push_factor == 0.85


def test_a_value_outside_0_to_1_is_refused(tmp_path):
    path = tmp_path / "frozen.yaml"
    path.write_text(REPO_FILE.read_text().replace("push_factor: 0.85", "push_factor: 1.5"))

    with pytest.raises(ValidationError, match="push_factor"):
        Frozen.load(path)
