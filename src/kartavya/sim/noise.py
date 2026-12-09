"""A noisy line (LLD §8.2, D36): the runner garbles the borrower's words with a seeded RNG.

Seeded by (seed id, arm, turn index), so a rerun hears exactly the same line. About 20% of the
words after the first are dropped or replaced with "[inaudible]".
"""

import random

DROP = 0.10
INAUDIBLE = 0.10


def rng_for(seed_id: str, arm: str, turn_idx: int) -> random.Random:
    return random.Random(f"{seed_id}|{arm}|{turn_idx}")


def garble(text: str, rng: random.Random) -> str:
    first, *rest = text.split() or [""]
    words = [first]
    for word in rest:
        roll = rng.random()
        if roll < DROP:
            continue
        words.append("[inaudible]" if roll < DROP + INAUDIBLE else word)
    return " ".join(words)
