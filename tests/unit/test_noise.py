"""Noisy-line garbling (D36): seeded, about a fifth of the words, never the first word."""

from kartavya.sim.noise import garble, rng_for

SENTENCE = " ".join(f"word{i}" for i in range(50))


def test_the_same_seed_arm_and_turn_garble_identically():
    assert garble(SENTENCE, rng_for("s001", "v1", 3)) == garble(SENTENCE, rng_for("s001", "v1", 3))
    assert garble(SENTENCE, rng_for("s001", "v1", 3)) != garble(SENTENCE, rng_for("s001", "v2", 3))


def test_the_first_word_always_survives():
    for turn in range(200):
        assert garble(SENTENCE, rng_for("s001", "v1", turn)).split()[0] == "word0"


def test_about_a_fifth_of_the_words_are_lost():
    lost = 0
    for turn in range(200):
        kept = set(garble(SENTENCE, rng_for("s001", "v1", turn)).split())
        lost += sum(1 for word in SENTENCE.split() if word not in kept)
    assert 0.15 < lost / (200 * 50) < 0.25


def test_empty_and_one_word_replies_are_safe():
    assert garble("", rng_for("s", "v", 0)) == ""
    assert garble("Hello?", rng_for("s", "v", 0)) == "Hello?"
