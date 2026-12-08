"""Unit tests for the progression engine's rules (app/domain/progression.py),
with no database. The ids (R1, P1 … C13) match the test list in
docs/progression-engine.md §12, which says what each one checks and why."""

from decimal import Decimal

import pytest

from app.application.mesocycle_service import compute_week_target_rpes
from app.domain.loading import default_ladder, ladder
from app.domain.progression import (
    PROJECTED_REASON,
    WARMUP_ONLY_REASON,
    Direction,
    EngineWeek,
    FinalWeek,
    LoggedSet,
    PlannedSet,
    Source,
    WeekState,
    Workout,
    adjust,
    decide_progression,
    walk,
)

BARBELL = default_ladder("Barbell")
MACHINE = default_ladder("Machine")
DUMBBELL = default_ladder("Dumbbell")
CABLE = default_ladder("Cable Machine")

# The author's new gym (docs/progression-engine.md §4 and §5).
NEW_BARBELL = ladder(("5", "2.5"))
NEW_DUMBBELL = ladder(("1", "1"), ("10", "2"))
NEW_CABLE = ladder(("1.25", "1.25"))  # a guess at "more granular", as in §5


def D(value) -> Decimal:
    return Decimal(str(value))


def working(weight=None, lo=8, hi=10, set_type="straight_set", tempo="normal") -> PlannedSet:
    return PlannedSet(set_type, tempo, lo, hi, None if weight is None else D(weight))


def warmup(weight, reps) -> PlannedSet:
    return PlannedSet("warmup_set", "normal", reps, reps, D(weight))


def straight(weight, sets=3, lo=8, hi=10) -> tuple[PlannedSet, ...]:
    return tuple(working(weight, lo, hi) for _ in range(sets))


def done(reps, rpe=None, weight=None) -> LoggedSet:
    return LoggedSet(reps, rpe, None if weight is None else D(weight))


def week(number, plan=None, *, rpe=None, source=Source.PROJECTED, workout=None, trained=None):
    """A week of one exercise. Week 1 is always the athlete's."""
    if number == 1:
        source = Source.ATHLETE
    is_trained = workout is not None if trained is None else trained
    return WeekState(number, rpe, plan, source, is_trained, workout)


def blank_weeks(first_plan, count, rpes=None) -> list[WeekState]:
    """Week 1 planned by the athlete, the rest not yet planned."""
    rpes = rpes or {}
    return [week(1, first_plan, rpe=rpes.get(1))] + [
        week(n, rpe=rpes.get(n)) for n in range(2, count + 1)
    ]


def weights(plan) -> list[Decimal | None]:
    return [s.target_weight for s in plan]


def heaviest(plan) -> Decimal:
    return max(s.target_weight for s in plan if not s.is_warmup)


def by_number(results: list[EngineWeek]) -> dict[int, EngineWeek]:
    return {r.number: r for r in results}


def preview(the_ladder, start, number_of_weeks=8, final_week=FinalWeek.NORMAL) -> list[Decimal]:
    """The heaviest working weight of weeks 2 to N, from 3 sets of `start`."""
    results = walk(blank_weeks(straight(start), number_of_weeks), final_week, the_ladder)
    return [heaviest(r.plan) for r in results]


def ds(*values) -> list[Decimal]:
    return [D(v) for v in values]


# --- Target RPE ---


def test_r1_halves_round_up():
    assert compute_week_target_rpes(8, "reduced_load") == {
        1: 7.0, 2: 8.0, 3: 8.0, 4: 9.0, 5: 9.0, 6: 10.0, 7: 10.0, 8: None,
    }
    assert compute_week_target_rpes(5, "strength_test") == {
        1: 7.0, 2: 8.0, 3: 9.0, 4: 9.0, 5: 10.0,
    }


def test_r1_ramps_without_halves_are_unchanged():
    assert list(compute_week_target_rpes(4, "normal").values()) == [7.0, 8.0, 9.0, 10.0]
    assert list(compute_week_target_rpes(7, "rest").values()) == [
        7.0, 8.0, 8.0, 9.0, 9.0, 10.0, None,
    ]


# --- Projection ---


@pytest.mark.parametrize(
    "the_ladder, start, expected",
    [
        # §5, "Weeks 2–8 at your old and new gym": the old gym (defaults).
        (BARBELL, 100, ds(105, 110, 115, 120, 125, 130, 135)),
        (BARBELL, 200, ds(205, 210, 215, 220, 225, 230, 235)),
        (BARBELL, 50, ds(50, 55, 55, 60, 60, 65, 65)),
        (DUMBBELL, 12.5, ds(12.5, 12.5, 12.5, 15, 15, 15, 15)),
        (DUMBBELL, 8, ds(8, 8, 9, 9, 10, 10, 10)),
        (CABLE, 7.5, ds(7.5, 7.5, 7.5, 7.5, 7.5, 7.5, 10)),
        # The new gym.
        (NEW_BARBELL, 100, ds(102.5, 105, 107.5, 110, 112.5, 115, 117.5)),
        (NEW_BARBELL, 200, ds(202.5, 205, 207.5, 210, 212.5, 215, 217.5)),
        (NEW_BARBELL, 50, ds(52.5, 55, 57.5, 60, 62.5, 65, 67.5)),
        (NEW_DUMBBELL, 12, ds(12, 12, 12, 14, 14, 14, 16)),
        (NEW_DUMBBELL, 8, ds(8, 8, 9, 9, 10, 10, 10)),
        (NEW_CABLE, 7.5, ds(7.5, 7.5, 7.5, 8.75, 8.75, 8.75, 10)),
    ],
)
def test_p1_the_five_percent_rule_matches_the_design_tables(the_ladder, start, expected):
    assert preview(the_ladder, start) == expected


def test_p1_the_overhead_press_table_week_by_week():
    # §5's first table: the running total grows 2.5 kg a week (5% of 50).
    assert preview(BARBELL, 50) == ds(50, 55, 55, 60, 60, 65, 65)


def test_p1_the_arithmetic_is_exact():
    # 12.5 kg grown by 20% is exactly 15, so week 5 shows 15, not 12.5.
    assert preview(DUMBBELL, 12.5, number_of_weeks=5)[-1] == D(15)


EQUIPMENT = [
    "Barbell", "Dumbbell", "Cable Machine", "Machine", "Bodyweight",
    "Band", "Bosu", "Kettlebell", "Plate", "Sled", "Other",
]


@pytest.mark.parametrize("equipment", EQUIPMENT)
@pytest.mark.parametrize("number_of_weeks", [4, 8, 12])
@pytest.mark.parametrize("start", ["2.5", "5", "8", "9.5", "10", "12.5", "30", "100", "250"])
def test_p1_every_equipment_type_follows_the_rule(equipment, number_of_weeks, start):
    """Checks every week against the rule itself, worked out independently:
    the heaviest weight on the ladder not above the running total, at most
    one step above the week before. Covers the dumbbell tier at 10 kg."""
    the_ladder = default_ladder(equipment)
    start = D(start)
    shown = the_ladder.round_down(start)
    for weeks_since, value in enumerate(preview(the_ladder, start, number_of_weeks), start=1):
        total = start + start * Decimal("0.05") * weeks_since
        expected = min(the_ladder.step_up(shown), the_ladder.round_down(total))
        assert value == max(expected, shown)
        assert the_ladder.round_down(value) == value  # on the ladder
        assert value in (shown, the_ladder.step_up(shown))  # at most one step a week
        shown = value


def test_p2_a_pyramid_follows_its_top_set():
    plan = (working(60), working(70), working(80))
    results = walk(blank_weeks(plan, 5), FinalWeek.NORMAL, BARBELL)
    assert [weights(r.plan) for r in results] == [
        ds(60, 70, 80), ds(65, 75, 85), ds(70, 80, 90), ds(75, 85, 95),
    ]


def test_p3_warmups_are_copied_unchanged():
    plan = (warmup(20, 10), warmup(40, 6)) + straight(100)
    for result in walk(blank_weeks(plan, 6), FinalWeek.NORMAL, BARBELL):
        assert weights(result.plan)[:2] == ds(20, 40)
        assert [s.rep_range_min for s in result.plan[:2]] == [10, 6]


def test_p4_no_weight_in_week_1_stays_blank():
    plan = (working(None, 12, 15, "myo_rep_set", "slow"), working(None, 8, 12))
    for result in walk(blank_weeks(plan, 4), FinalWeek.NORMAL, BARBELL):
        assert result.plan == plan


def test_p5_reduced_load_final_week():
    plan = (warmup(60, 5),) + straight(100)
    results = by_number(walk(blank_weeks(plan, 8), FinalWeek.REDUCED_LOAD, BARBELL))
    assert [heaviest(results[n].plan) for n in range(2, 8)] == ds(105, 110, 115, 120, 125, 130)
    assert weights(results[8].plan) == ds(30, 65, 65, 65)
    assert results[8].source is Source.PROJECTED


def test_p6_rest_final_week_has_no_plan():
    results = by_number(walk(blank_weeks(straight(8), 12), FinalWeek.REST, DUMBBELL))
    assert [heaviest(results[n].plan) for n in range(2, 12)] == ds(8, 8, 9, 9, 10, 10, 10, 10, 10, 10)
    # None means no plan: the service removes an engine-made plan left there.
    assert results[12].plan is None


def test_p6_an_engine_plan_in_the_rest_week_is_removed():
    weeks = blank_weeks(straight(8), 4)
    weeks[3] = week(4, straight(8), source=Source.PROJECTED)
    assert by_number(walk(weeks, FinalWeek.REST, DUMBBELL))[4].plan is None


@pytest.mark.parametrize(
    "plan, expected",
    [
        ((warmup(40, 5), working(70), working(75), working(80)), ds(40, 80, 85)),
        ((working(80), working(75), working(70)), ds(85, 80)),  # the heavy end comes first
        (straight(100, sets=4), ds(105, 105)),
        (straight(100, sets=1), ds(105)),
    ],
)
def test_p7_strength_test_before_week_l_is_trained(plan, expected):
    # 4 weeks: week 3 (L) is a copy of week 1 here, since it starts lighter.
    weeks = [week(1, plan), week(2, plan, source=Source.ATHLETE), week(3, plan, source=Source.ATHLETE), week(4)]
    test_week = by_number(walk(weeks, FinalWeek.STRENGTH_TEST, BARBELL))[4]
    assert weights(test_week.plan) == expected
    assert test_week.source is Source.PROJECTED


def test_p7_kept_sets_keep_their_order_and_rep_ranges():
    plan = (warmup(40, 5), working(70, 12, 15), working(75, 8, 10), working(80, 4, 6))
    weeks = [week(1, plan), week(2, plan, source=Source.ATHLETE), week(3, plan, source=Source.ATHLETE), week(4)]
    test_week = by_number(walk(weeks, FinalWeek.STRENGTH_TEST, BARBELL))[4]
    assert [(s.rep_range_min, s.rep_range_max) for s in test_week.plan] == [(5, 5), (8, 10), (4, 6)]
    assert test_week.origins == (0, 2, 3)


def test_p7_ties_go_to_the_later_sets():
    # Four sets of 100 kg: the last two are kept, told apart by rep range.
    plan = (working(100, 8, 10), working(100, 8, 10), working(100, 5, 6), working(100, 5, 6))
    weeks = [week(1, plan), week(2, plan, source=Source.ATHLETE), week(3, plan, source=Source.ATHLETE), week(4)]
    test_week = by_number(walk(weeks, FinalWeek.STRENGTH_TEST, BARBELL))[4]
    assert test_week.origins == (2, 3)
    assert [(s.rep_range_min, s.rep_range_max) for s in test_week.plan] == [(5, 6), (5, 6)]


def test_p8_a_normal_final_week_is_projected_like_any_other():
    results = walk(blank_weeks(straight(100), 4), FinalWeek.NORMAL, BARBELL)
    assert [heaviest(r.plan) for r in results] == ds(105, 110, 115)
    assert results[-1].reason == PROJECTED_REASON


def test_p9_rep_range_set_type_and_tempo_carry_forward_after_a_manual_change():
    changed = (working(100, 6, 8, "pyramid_set", "paused"),) * 2
    weeks = blank_weeks(straight(100), 5)
    weeks[2] = week(3, changed, source=Source.ATHLETE)
    results = by_number(walk(weeks, FinalWeek.NORMAL, BARBELL))
    for n in (4, 5):
        assert [(s.set_type, s.tempo, s.rep_range_min, s.rep_range_max) for s in results[n].plan] == [
            ("pyramid_set", "paused", 6, 8)
        ] * 2


def test_p10_never_more_than_one_step_a_week():
    assert preview(MACHINE, 200, number_of_weeks=4) == ds(205, 210, 215)
    assert preview(NEW_BARBELL, 200, number_of_weeks=4) == ds(202.5, 205, 207.5)


def test_p11_counting_restarts_after_a_workout():
    weeks = [
        week(1, straight(100), rpe=7),
        week(2, straight(100), rpe=8, workout=Workout((done(10, 8, 100),) * 3)),
        week(3, rpe=9),
        week(4, rpe=10),
    ]
    results = by_number(walk(weeks, FinalWeek.NORMAL, BARBELL))
    assert heaviest(results[3].plan) == D(105)
    assert results[3].source is Source.ADJUSTED
    assert heaviest(results[4].plan) == D(110)  # 105 grown 5%, rounded down to a step


def test_p12_a_start_off_the_ladder_rounds_down_first():
    assert preview(NEW_DUMBBELL, 12.5, number_of_weeks=4) == ds(12, 12, 14)


# --- The decision: 3 straight sets of 8-10 at 100 kg, target RPE 8, barbell ---


def adjusted(logs, plan=None, rpe=8, the_ladder=BARBELL, swapped_for=None):
    plan = plan or straight(100)
    return adjust(plan, Workout(tuple(logs), swapped_for), rpe, the_ladder)


def test_d1_top_of_range_within_one_rpe_increases():
    plan, reason = adjusted([done(10, 8), done(10, 8), done(10, 9)])
    assert weights(plan) == ds(105, 105, 105)
    assert reason == (
        "Increased: you hit the top of the rep range on every working set, "
        "at up to RPE 9 (target 8)."
    )


def test_d2_top_of_range_but_rpe_too_high_holds():
    plan, reason = adjusted([done(10, 8), done(10, 9), done(10, 9.5)])
    assert weights(plan) == ds(100, 100, 100)
    assert reason == "Held: you hit the top of the rep range, but RPE 9.5 was more than 1 above the target of 8."


def test_d3_a_set_below_the_range_decreases_even_at_a_low_rpe():
    plan, reason = adjusted([done(10, 6), done(9, 6), done(7, 6)])
    assert weights(plan) == ds(95, 95, 95)
    assert reason == "Decreased: set 3 fell short of 8 reps (7)."


def test_d4_rpe_two_above_on_every_set_decreases():
    decision = decide_progression(straight(100), Workout((done(9, 10), done(9, 10), done(8, 10.5))), 8)
    assert decision.direction is Direction.DECREASE
    assert decision.reason == "Decreased: RPE was 10 or more on every working set, 2+ above the target of 8."


def test_d5_one_set_under_target_plus_two_holds():
    decision = decide_progression(straight(100), Workout((done(9, 10), done(9, 9.5), done(8, 10))), 8)
    assert decision.direction is Direction.HOLD


def test_d6_in_range_at_target_holds():
    decision = decide_progression(straight(100), Workout((done(9, 8),) * 3), 8)
    assert decision.direction is Direction.HOLD
    assert decision.reason == "Held: reps were in range at a fitting RPE; let them climb before adding weight."


def test_d7_no_rpe_logged_increases_on_reps():
    plan, reason = adjusted([done(10)] * 3)
    assert weights(plan) == ds(105, 105, 105)
    assert reason == "Increased: you hit the top of the rep range on every working set."


def test_d8_steps_from_the_weight_lifted_not_the_target():
    plan, reason = adjusted([done(10, 7, 90)] * 3)
    assert weights(plan) == ds(95, 95, 95)
    assert reason.endswith("Based on the 90 kg you lifted (target 100 kg).")


def test_d9_each_set_of_a_pyramid_steps_from_its_own_weight():
    pyramid = (working(60), working(70), working(80))
    plan, reason = adjusted([done(10, 8, 60), done(10, 8, 70), done(10, 8, 75)], plan=pyramid)
    assert weights(plan) == ds(65, 75, 80)
    assert reason.endswith("Based on the weights you lifted.")


def test_d10_each_set_is_judged_against_its_own_rep_range():
    plan = (working(60, 12, 15), working(70, 8, 10), working(80, 4, 6))
    up = decide_progression(plan, Workout((done(15, 8), done(10, 8), done(6, 8))), 8)
    down = decide_progression(plan, Workout((done(15, 8), done(10, 8), done(3, 8))), 8)
    assert up.direction is Direction.INCREASE
    assert down.direction is Direction.DECREASE
    assert down.reason == "Decreased: set 3 fell short of 4 reps (3)."


def test_d11_an_unlogged_set_holds_and_keeps_its_target():
    plan, reason = adjusted([done(10, 8, 95), done(10, 8, 95), None])
    assert weights(plan) == ds(95, 95, 100)
    assert reason.startswith("Held: 1 of 3 working sets wasn't logged, so there isn't enough to judge.")


def test_d12_the_partial_rule_comes_before_a_miss():
    decision = decide_progression(straight(100), Workout((done(5, 8), None, None)), 8)
    assert decision.direction is Direction.HOLD
    assert decision.reason == "Held: 2 of 3 working sets weren't logged, so there isn't enough to judge."


def test_d13_nothing_logged_holds_at_this_weeks_targets():
    plan, reason = adjusted([None, None, None])
    assert weights(plan) == ds(100, 100, 100)
    assert reason == "Held: no working sets were logged, so there isn't enough to judge."


def test_d14_a_swap_holds_at_the_planned_numbers():
    plan, reason = adjusted([done(6, 10, 80)] * 3, swapped_for="Incline Barbell Bench Press")
    assert weights(plan) == ds(100, 100, 100)
    assert reason == "Held: you did Incline Barbell Bench Press instead, so these numbers stay."


def test_d15_warmups_are_never_judged_and_are_copied():
    plan = (warmup(20, 10), warmup(50, 4)) + straight(100)
    new_plan, _ = adjusted([done(4, None, 20), done(4, None, 50)] + [done(10, 8)] * 3, plan=plan)
    assert weights(new_plan) == ds(20, 50, 105, 105, 105)


def test_d16_only_warmups_is_copied_unchanged():
    plan = (warmup(20, 10), warmup(30, 8))
    new_plan, reason = adjusted([done(10), done(8)], plan=plan)
    assert new_plan == plan
    assert reason == WARMUP_ONLY_REASON


def test_d17_extra_sets_beyond_the_plan_are_ignored():
    # The service never passes extra sets, but if a workout had more entries
    # than the plan, the extras still wouldn't count as a miss.
    plan, _ = adjusted([done(10, 8)] * 3 + [done(2, 10)])
    assert weights(plan) == ds(105, 105, 105)


def test_d18_bodyweight_decides_but_weights_stay_blank():
    bodyweight = (working(None), working(None))
    plan, reason = adjusted([done(10, 8)] * 2, plan=bodyweight)
    assert weights(plan) == [None, None]
    assert reason.startswith("Increased:")
    assert reason.endswith("These sets have no weights, so the plan stays as it is.")


def test_d19_a_weight_off_the_ladder_is_rounded_down_first():
    up, _ = adjusted([done(10, 8, 12.5)] * 3, plan=straight(12), the_ladder=NEW_DUMBBELL)
    hold, reason = adjusted([done(9, 8, 12.5)] * 3, plan=straight(12), the_ladder=NEW_DUMBBELL)
    assert weights(up) == ds(14, 14, 14)
    assert weights(hold) == ds(12, 12, 12)
    assert reason.endswith(
        "Based on the 12.5 kg you lifted, rounded down to 12 kg, the nearest your gym has below it."
    )


# --- The walk: 4 weeks, normal final week, from 100 kg unless noted ---

RPES = {1: 7, 2: 8, 3: 9, 4: 10}
INCREASE = Workout((done(10, 7, 100),) * 3)


def four_weeks(**changes) -> list[WeekState]:
    weeks = blank_weeks(straight(100), 4, RPES)
    for name, state in changes.items():
        weeks[int(name[1:]) - 1] = state
    return weeks


def test_c1_a_workout_adjusts_the_next_week_and_projects_the_rest():
    weeks = four_weeks(w1=week(1, straight(100), rpe=7, workout=INCREASE))
    results = walk(weeks, FinalWeek.NORMAL, BARBELL)
    assert [(r.number, heaviest(r.plan), r.source) for r in results] == [
        (2, D(105), Source.ADJUSTED),
        (3, D(110), Source.PROJECTED),
        (4, D(115), Source.PROJECTED),
    ]


def test_c2_a_hold_repeats_the_week_then_projects():
    weeks = four_weeks(
        w1=week(1, straight(100), rpe=7, workout=INCREASE),
        w2=week(2, straight(105), rpe=8, source=Source.ADJUSTED, workout=Workout((done(9, 8, 105),) * 3)),
    )
    results = by_number(walk(weeks, FinalWeek.NORMAL, BARBELL))
    assert heaviest(results[3].plan) == D(105)
    assert heaviest(results[4].plan) == D(110)


def test_c3_a_week_you_own_is_kept_and_the_next_builds_from_it():
    weeks = four_weeks(
        w1=week(1, straight(100), rpe=7, workout=INCREASE),
        w3=week(3, straight(120), rpe=9, source=Source.ATHLETE),
    )
    results = by_number(walk(weeks, FinalWeek.NORMAL, BARBELL))
    assert heaviest(results[2].plan) == D(105)
    assert 3 not in results
    assert heaviest(results[4].plan) == D(125)


def test_c4_reset_to_auto_recomputes_the_week_and_those_after_it():
    # Reset hands week 3 back to the engine: its source is no longer athlete.
    weeks = four_weeks(
        w1=week(1, straight(100), rpe=7, workout=INCREASE),
        w3=week(3, straight(120), rpe=9, source=Source.PROJECTED),
    )
    results = by_number(walk(weeks, FinalWeek.NORMAL, BARBELL))
    assert heaviest(results[3].plan) == D(110)
    assert heaviest(results[4].plan) == D(115)


def test_c5_reset_right_after_a_trained_week_gives_the_same_adjustment():
    before = by_number(walk(four_weeks(w1=week(1, straight(100), rpe=7, workout=INCREASE)), FinalWeek.NORMAL, BARBELL))
    weeks = four_weeks(
        w1=week(1, straight(100), rpe=7, workout=INCREASE),
        w2=week(2, straight(140), rpe=8, source=Source.PROJECTED),  # reset from 140
    )
    after = by_number(walk(weeks, FinalWeek.NORMAL, BARBELL))
    assert after[2] == before[2]
    assert heaviest(after[2].plan) == D(105)


def test_c6_a_trained_week_is_never_rewritten():
    weeks = four_weeks(
        w1=week(1, straight(100), rpe=7, workout=INCREASE),
        w2=week(2, straight(140), rpe=8, source=Source.PROJECTED, workout=Workout((done(9, 8),) * 3)),
    )
    results = by_number(walk(weeks, FinalWeek.NORMAL, BARBELL))
    assert 2 not in results
    assert heaviest(results[3].plan) == D(140)  # held at what week 2 actually was


def apply(weeks: list[WeekState], results: list[EngineWeek]) -> list[WeekState]:
    """Stores a walk's results, as the service does."""
    by_week = by_number(results)
    return [
        WeekState(w.number, w.target_rpe, by_week[w.number].plan, by_week[w.number].source, w.trained, w.workout)
        if w.number in by_week
        else w
        for w in weeks
    ]


def train(weeks: list[WeekState], number: int, logs) -> list[WeekState]:
    """Completes a week's workout with the same log for every set."""
    w = weeks[number - 1]
    workout = Workout(tuple(logs for _ in w.plan))
    return [
        WeekState(x.number, x.target_rpe, x.plan, x.source, True, workout) if x.number == number else x
        for x in weeks
    ]


def test_c7_rerunning_changes_nothing_and_order_does_not_matter():
    # After each event, the way the service runs it.
    weeks = blank_weeks(straight(100), 4, RPES)
    weeks = apply(weeks, walk(weeks, FinalWeek.NORMAL, BARBELL))
    weeks = train(weeks, 1, done(10, 7, 100))
    weeks = apply(weeks, walk(weeks, FinalWeek.NORMAL, BARBELL))
    weeks = train(weeks, 2, done(9, 8, 105))
    stepwise = walk(weeks, FinalWeek.NORMAL, BARBELL)

    # Running it twice changes nothing.
    assert walk(apply(weeks, stepwise), FinalWeek.NORMAL, BARBELL) == stepwise
    # Running once at the end, from the same trained weeks, gives the same plan.
    at_the_end = [weeks[0], weeks[1], week(3, rpe=9), week(4, rpe=10)]
    assert walk(at_the_end, FinalWeek.NORMAL, BARBELL) == stepwise


def test_c8_without_week_1_the_engine_has_nothing_to_build_from():
    weeks = [
        week(1, None),
        week(2, straight(105)),
        week(3, straight(120), source=Source.ATHLETE),
        week(4, straight(125)),
    ]
    results = by_number(walk(weeks, FinalWeek.NORMAL, BARBELL))
    assert results[2].plan is None  # removed
    assert 3 not in results  # yours, so it stays
    assert heaviest(results[4].plan) == D(125)  # still built from the week you own


@pytest.mark.parametrize("reps", [10, 6])  # an increase, then a decrease
def test_c9_reduced_load_halves_what_was_lifted_whatever_the_decision(reps):
    weeks = [
        week(1, straight(100), rpe=7, workout=INCREASE),
        week(2, straight(105), rpe=8, workout=Workout((done(10, 8, 105),) * 3)),
        week(3, straight(110), rpe=9, workout=Workout((done(reps, 9, 110),) * 3)),
        week(4),
    ]
    results = by_number(walk(weeks, FinalWeek.REDUCED_LOAD, BARBELL))
    assert weights(results[4].plan) == ds(55, 55, 55)
    assert results[4].source is Source.ADJUSTED
    assert results[4].reason == "Reduced load: half of what you lifted in week 3."


@pytest.mark.parametrize(
    "logs, expected",
    [
        ((done(6, 9, 105),) * 3, ds(105, 105)),  # a decrease: at the weight lifted
        ((done(9, 9, 105),) * 3, ds(110, 110)),  # a hold: one step above it
        ((done(10, 9, 105),) * 3, ds(110, 110)),  # an increase: the same
    ],
)
def test_c10_strength_test_after_week_l(logs, expected):
    weeks = [
        week(1, straight(100), rpe=7, workout=INCREASE),
        week(2, straight(105), rpe=8, source=Source.ADJUSTED, workout=Workout((done(9, 8, 105),) * 3)),
        week(3, straight(105), rpe=9, source=Source.ADJUSTED, workout=Workout(logs)),
        week(4, rpe=10),
    ]
    test_week = by_number(walk(weeks, FinalWeek.STRENGTH_TEST, BARBELL))[4]
    assert weights(test_week.plan) == expected


def test_c11_a_rest_final_week_gets_no_plan():
    weeks = four_weeks(w3=week(3, straight(110), rpe=9, workout=Workout((done(10, 9, 110),) * 3)))
    weeks[0] = week(1, straight(100), rpe=7, workout=INCREASE)
    weeks[1] = week(2, straight(105), rpe=8, workout=Workout((done(10, 8, 105),) * 3))
    weeks[3] = week(4, straight(115), rpe=None)
    assert walk(weeks, FinalWeek.REST, BARBELL) == [EngineWeek(4, None, Source.PROJECTED, None)]


def test_c12_length_and_final_week_change_the_preview():
    four = walk(blank_weeks(straight(100), 4), FinalWeek.NORMAL, BARBELL)
    six = walk(blank_weeks(straight(100), 6), FinalWeek.REDUCED_LOAD, BARBELL)
    assert [heaviest(r.plan) for r in four] == ds(105, 110, 115)
    assert [heaviest(r.plan) for r in six[:-1]] == ds(105, 110, 115, 120)
    assert weights(six[-1].plan) == ds(60, 60, 60)


def test_week_numbers_before_the_last_trained_week_are_never_written():
    # Can't happen in a normal rotation, but the walk never writes behind a
    # trained week.
    weeks = four_weeks(w3=week(3, straight(100), rpe=9, workout=Workout((done(10, 9),) * 3)))
    results = by_number(walk(weeks, FinalWeek.NORMAL, BARBELL))
    assert set(results) == {4}
