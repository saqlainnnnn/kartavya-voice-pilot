"""The phase 2 budget and its cut order (LLD §9.12)."""

from kartavya.reports.budget import plan_budget


def kept(rows):
    return [(r.step.split(" (")[0].split(":")[0], r.calls) for r in rows if r.kept]


def test_everything_fits_with_enough_days():
    rows = plan_budget(calls_per_day=20, days=20)  # 400 ≥ 304

    assert kept(rows) == [
        ("A/B", 180),
        ("Labels", 44),
        ("v3 holdout", 60),
        ("Enforce Mode subset", 20),
    ]
    assert rows[0].days == 9.0


def test_the_bottom_is_cut_first():
    assert kept(plan_budget(20, 14)) == [("A/B", 180), ("Labels", 44)]  # 280: v3 and Enforce out
    assert kept(plan_budget(20, 10)) == [("A/B", 180)]  # 200


def test_the_ab_shrinks_only_after_everything_else_is_cut_and_never_below_60_pairs():
    rows = plan_budget(20, 7)  # 140 calls: 70 pairs

    assert kept(rows) == [("A/B", 140)] and rows[0].step == "A/B (70 pairs)"
    assert kept(plan_budget(20, 5)) == []  # 100 calls: 50 pairs, not worth running
