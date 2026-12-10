"""`--seeds <set>:<n>` picks the first n seeds of a stored set, in order."""

from pathlib import Path

import pytest

from kartavya.frozen import Frozen
from kartavya.seeds.generate import generate_set
from kartavya.seeds.select import SeedSelectionError, select_seeds
from kartavya.seeds.store import store_set

FROZEN = Frozen.load(Path(__file__).parents[2] / "config" / "frozen.yaml").seeds


def test_the_first_n_in_order_from_the_named_set_only(loan, repo):
    store_set(generate_set("pilot", 12, 1, FROZEN), loan, repo)
    store_set(generate_set("other", 3, 1, FROZEN), loan, repo)

    assert select_seeds(repo, "pilot:3") == ["pilot-001", "pilot-002", "pilot-003"]
    assert len(select_seeds(repo, "pilot:12")) == 12


@pytest.mark.parametrize(
    ("spec", "message"),
    [("pilot", "<set>:<n>"), ("pilot:0", "<set>:<n>"), ("pilot:13", "fewer than 13")],
)
def test_bad_specs_are_refused(loan, repo, spec, message):
    store_set(generate_set("pilot", 12, 1, FROZEN), loan, repo)

    with pytest.raises(SeedSelectionError, match=message):
        select_seeds(repo, spec)
