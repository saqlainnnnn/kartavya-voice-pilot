"""`--seeds <set>:<n>`: the first n seeds of a stored set (LLD §8.3)."""

import re

from kartavya.evaldb.repo import EvalRepo

SPEC = re.compile(r"^(?P<set>[a-z0-9_]+):(?P<n>[1-9]\d*)$")


class SeedSelectionError(ValueError):
    pass


def select_seeds(repo: EvalRepo, spec: str) -> list[str]:
    match = SPEC.match(spec)
    if match is None:
        raise SeedSelectionError(f"--seeds takes <set>:<n>, e.g. pilot:20, not {spec!r}")
    set_name, n = match["set"], int(match["n"])
    ids = repo.seed_ids_in_set(set_name)
    if len(ids) < n:
        raise SeedSelectionError(
            f"Set {set_name!r} has {len(ids)} seeds, fewer than {n}: "
            f"run `kartavya seed --set {set_name} --count {n}` first."
        )
    return ids[:n]
