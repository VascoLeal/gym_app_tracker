"""Ladders of loadable weights, with no database (docs/progression-engine.md
§4 and tests L1–L10 in §12)."""

from decimal import Decimal as D

import pytest

from app.domain.loading import (
    DEFAULT_LADDERS,
    InvalidLadder,
    Ladder,
    Tier,
    default_ladder,
    ladder,
)

DUMBBELLS = default_ladder("Dumbbell")
BARBELL = default_ladder("Barbell")

# The author's new gym (2026-12): 1.25 kg plates, so a barbell goes up 2.5 kg,
# and dumbbells every 1 kg up to 10 kg, then every 2 kg.
NEW_GYM_BARBELL = ladder(("5", "2.5"))
NEW_GYM_DUMBBELLS = ladder(("1", "1"), ("10", "2"))


def walk_up(ladder_: Ladder, start: D, steps: int) -> list[D]:
    weights = [start]
    for _ in range(steps):
        weights.append(ladder_.step_up(weights[-1]))
    return weights


def walk_down(ladder_: Ladder, start: D, steps: int) -> list[D]:
    weights = [start]
    for _ in range(steps):
        weights.append(ladder_.step_down(weights[-1]))
    return weights


def test_l1_barbell_and_machine_default_to_5_kg_steps():
    for name in ("Barbell", "Machine"):
        assert default_ladder(name).step_up(D(100)) == D(105)
        assert default_ladder(name).step_down(D(100)) == D(95)


def test_l2_cable_defaults_to_2_5_kg_steps():
    cable = default_ladder("Cable Machine")
    assert cable.step_up(D(30)) == D("32.5")
    assert cable.step_down(D(30)) == D("27.5")


def test_l3_dumbbells_default_to_1_kg_then_2_5_kg_from_10():
    assert DUMBBELLS.step_up(D(8)) == D(9)
    assert DUMBBELLS.step_down(D(8)) == D(7)
    assert DUMBBELLS.step_up(D(9)) == D(10)
    assert DUMBBELLS.step_up(D(10)) == D("12.5")
    # Today's engine steps 10 down to 7.5, skipping 9 and 8.
    assert DUMBBELLS.step_down(D(10)) == D(9)
    assert DUMBBELLS.step_down(D("12.5")) == D(10)


@pytest.mark.parametrize(
    "name", ["Bodyweight", "Band", "Bosu", "Kettlebell", "Plate", "Sled", "Other", "Not seeded"]
)
def test_l4_other_equipment_defaults_to_2_5_kg_steps(name):
    assert default_ladder(name).step_up(D(20)) == D("22.5")
    assert default_ladder(name).step_down(D(20)) == D("17.5")


def test_defaults_are_the_pre_2026_12_step_table():
    assert set(DEFAULT_LADDERS) == {"Barbell", "Machine", "Cable Machine", "Dumbbell"}
    assert DUMBBELLS.tiers == (Tier(D(1), D(1)), Tier(D(10), D("2.5")))


def test_l5_never_below_the_lightest_weight():
    assert BARBELL.step_down(D(5)) == D(5)
    assert DUMBBELLS.step_down(D(1)) == D(1)

    own = ladder(("20", "2.5"))  # say, nothing lighter than an Olympic bar
    assert own.step_down(D(20)) == D(20)
    # Below the lightest weight, every move lands on it.
    assert own.round_down(D(15)) == D(20)
    assert own.step_down(D(15)) == D(20)
    assert own.step_up(D(15)) == D(20)


def test_l6_halving_rounds_to_the_nearest_weight_and_ties_go_lighter():
    assert BARBELL.half(D(85)) == D(40)  # 42.5: between 40 and 45
    assert DUMBBELLS.half(D(15)) == D(7)  # 7.5: between 7 and 8
    assert BARBELL.half(D(100)) == D(50)
    assert BARBELL.half(D(90)) == D(45)
    assert BARBELL.half(D(110)) == D(55)
    assert BARBELL.half(D(115)) == D(55)  # 57.5: a tie, so lighter
    assert BARBELL.half(D(120)) == D(60)
    assert DUMBBELLS.half(D(25)) == D("12.5")  # on the ladder already
    assert DUMBBELLS.nearest(D("11.5")) == D("12.5")  # not a tie: 12.5 is closer


def test_l7_your_own_tiers():
    assert NEW_GYM_BARBELL.step_up(D(100)) == D("102.5")
    assert NEW_GYM_BARBELL.step_down(D(100)) == D("97.5")
    assert walk_up(NEW_GYM_DUMBBELLS, D(9), 3) == [D(9), D(10), D(12), D(14)]
    assert NEW_GYM_DUMBBELLS.step_down(D(12)) == D(10)


def test_l8_a_weight_off_the_ladder_is_rounded_down_first():
    # Hold, increase, decrease.
    assert BARBELL.round_down(D(102)) == D(100)
    assert BARBELL.step_up(D(102)) == D(105)
    assert BARBELL.step_down(D(102)) == D(95)

    # 12.5 kg dumbbells lifted at another gym, against the new gym's 10, 12, 14.
    assert NEW_GYM_DUMBBELLS.round_down(D("12.5")) == D(12)
    assert NEW_GYM_DUMBBELLS.step_up(D("12.5")) == D(14)
    assert NEW_GYM_DUMBBELLS.step_down(D("12.5")) == D(10)


def test_l9_tiers_that_dont_line_up():
    uneven = ladder(("1", "2"), ("10", "5"))
    assert walk_up(uneven, D(1), 6) == [D(1), D(3), D(5), D(7), D(9), D(10), D(15)]
    assert walk_down(uneven, D(15), 7) == [D(15), D(10), D(9), D(7), D(5), D(3), D(1), D(1)]
    assert uneven.round_down(D("9.9")) == D(9)
    assert uneven.round_down(D(12)) == D(10)


def test_every_weight_on_the_ladder_is_left_alone():
    for ladder_ in (BARBELL, DUMBBELLS, NEW_GYM_DUMBBELLS, ladder(("1", "2"), ("10", "5"))):
        for weight in walk_up(ladder_, ladder_.lightest, 30):
            assert ladder_.round_down(weight) == weight
            assert ladder_.nearest(weight) == weight
            assert ladder_.step_down(ladder_.step_up(weight)) == weight


def test_the_arithmetic_is_exact():
    # 0.35 × 3 is 1.0499999999999998 as a float, which would round down to 0.7.
    odd = ladder(("0.35", "0.35"))
    assert walk_up(odd, D("0.35"), 2) == [D("0.35"), D("0.70"), D("1.05")]
    assert odd.round_down(D("1.05")) == D("1.05")
    assert odd.step_up(D("1.05")) == D("1.40")


def test_tier_samples_show_the_first_weights_and_mark_gaps():
    assert DUMBBELLS.tier_sample(0) == [D(1), D(2), D(3), None, D(9)]
    assert DUMBBELLS.tier_sample(1) == [D(10), D("12.5"), D(15), None]
    assert NEW_GYM_DUMBBELLS.tier_sample(1) == [D(10), D(12), D(14), None]
    assert ladder(("1", "2"), ("10", "5")).tier_sample(0) == [D(1), D(3), D(5), None, D(9)]
    # Short tiers are listed whole, with no gap.
    assert ladder(("1", "2"), ("8", "1")).tier_sample(0) == [D(1), D(3), D(5), D(7)]
    assert ladder(("1", "4"), ("10", "1")).tier_sample(0) == [D(1), D(5), D(9)]
    assert ladder(("9", "5"), ("10", "1")).tier_sample(0) == [D(9)]


@pytest.mark.parametrize(
    ("tiers", "message"),
    [
        ((), "Add at least one tier."),
        (tuple((str(n), "1") for n in range(1, 6)), "Use at most 4 tiers."),
        ((("0", "2.5"),), "above zero"),
        ((("5", "-2.5"),), "above zero"),
        ((("5", "0.1"),), "at least 0.25 kg"),
        ((("5", "1001"),), "1000 kg or less"),
        ((("1.255", "1"),), "2 decimal places"),
        ((("5", "Infinity"),), "must be numbers"),
        ((("5", "NaN"),), "must be numbers"),
        ((("10", "2"), ("1", "1")), "start above the one before"),
        ((("10", "2"), ("10", "1")), "start above the one before"),
    ],
)
def test_l10_tiers_that_dont_make_a_ladder_are_refused(tiers, message):
    with pytest.raises(InvalidLadder, match=message):
        Ladder(tuple(Tier(D(start), D(step)) for start, step in tiers))


def test_the_smallest_and_largest_allowed_values_are_accepted():
    assert ladder(("0.25", "0.25")).step_up(D("0.25")) == D("0.5")
    assert ladder(("1000", "1000")).lightest == D(1000)
