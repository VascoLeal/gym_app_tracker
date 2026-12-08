"""
The progression engine's rules, on plain data: no database and no web server,
so every rule is unit-tested on its own (constitution §3). The design, with
the reasoning behind each rule, is docs/progression-engine.md; the section
numbers below point into it.

For one exercise, walk() goes through weeks 2 to N in order. Each week is
either kept or computed from the week before it (§3):

- kept: weeks already trained, and weeks the athlete owns (typed or edited);
- adjusted from the week before's workout, if that week was trained (§6);
- projected from the week before's plan, if it wasn't (§5);
- the final week follows its own rule instead (§7).

The service reruns the walk after every change, so the result never depends
on the order things happened in, and running it twice changes nothing.

Every weight the engine works out is one the athlete's gym has: it lies on
their ladder for the exercise's equipment (domain/loading.py, §4). Warm-up
sets are copied exactly as written, except in a reduced-load week, which
halves every set.

None of the numbers here are physiology (constitution §4): the 5% preview
rate, one step a week, and the RPE tolerances are heuristics the author chose.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from enum import Enum

from app.domain.loading import Ladder
from app.domain.set_types import is_warmup

# Heuristics, not physiology (constitution §4). Tune freely.
PROJECTION_RATE = Decimal("0.05")  # a preview grows by 5% of its starting weight a week
RPE_INCREASE_TOLERANCE = 1.0  # an increase allows RPE up to this far above the target
RPE_DECREASE_THRESHOLD = 2.0  # RPE alone decreases only this far above it, on every rated set

PROJECTED_REASON = (
    "Projected: about 5% a week, in weights your gym has. "
    "A preview; it updates after your workouts."
)
WARMUP_ONLY_REASON = "Copied: only warm-up sets, so there's nothing to progress."
NO_WEIGHTS_REASON = "Copied: these sets have no weights to progress."


class Source(str, Enum):
    """Who owns an exercise-week's plan (§8)."""

    ATHLETE = "athlete"  # typed or edited by the athlete; the engine never changes it
    PROJECTED = "projected"  # the engine's preview, before there's a workout to go on
    ADJUSTED = "adjusted"  # the engine's answer to a completed workout


class FinalWeek(str, Enum):
    """What a mesocycle's last week does (§7)."""

    NORMAL = "normal"
    REDUCED_LOAD = "reduced_load"
    REST = "rest"
    STRENGTH_TEST = "strength_test"


class Direction(str, Enum):
    INCREASE = "increase"
    HOLD = "hold"
    DECREASE = "decrease"


@dataclass(frozen=True)
class PlannedSet:
    set_type: str
    tempo: str
    rep_range_min: int
    rep_range_max: int
    target_weight: Decimal | None = None

    @property
    def is_warmup(self) -> bool:
        return is_warmup(self.set_type)


Plan = tuple[PlannedSet, ...]


@dataclass(frozen=True)
class LoggedSet:
    """What the athlete logged against one planned set."""

    reps: float | None = None
    rpe: float | None = None
    weight: Decimal | None = None


@dataclass(frozen=True)
class Workout:
    """One completed workout of one exercise. `logged` has an entry for each
    set of that week's plan, in order, and None where a set wasn't logged.
    Sets logged beyond the plan aren't included: the engine ignores them."""

    logged: tuple[LoggedSet | None, ...]
    swapped_for: str | None = None  # the exercise done instead of the planned one


@dataclass(frozen=True)
class WeekState:
    """One week of one exercise, as the walk sees it."""

    number: int
    target_rpe: float | None
    plan: Plan | None  # None: nothing planned that week
    source: Source = Source.ATHLETE
    trained: bool = False  # this exercise's workout for the week is completed
    workout: Workout | None = None  # what was logged, for a trained week


@dataclass(frozen=True)
class Decision:
    direction: Direction
    reason: str


@dataclass(frozen=True)
class EngineWeek:
    """A week the engine owns, as the walk worked it out."""

    number: int
    plan: Plan | None  # None: no plan that week (a rest week, or nothing to build from)
    source: Source
    reason: str | None
    # Each set's position in the week it was built from, so the service can
    # update rows in place and, when a strength test drops sets, delete only
    # the ones it drops.
    origins: tuple[int, ...] = ()


# --- The walk (§3) ---


def walk(weeks: Sequence[WeekState], final_week: FinalWeek, ladder: Ladder) -> list[EngineWeek]:
    """Works out every week the engine owns, given all of one exercise's
    weeks, week 1 first. Weeks it keeps aren't in the result: week 1, trained
    weeks, weeks the athlete owns, and any week before the last trained one.

    A preview's running total (§5) restarts at the last week the engine
    didn't project: week 1, a week the athlete owns, or a week adjusted
    after a workout. `anchor` is that week's heaviest working weight, and
    `weeks_since` counts the projected weeks after it."""
    ordered = sorted(weeks, key=lambda w: w.number)
    final_number = ordered[-1].number
    last_trained = max((w.number for w in ordered if w.trained), default=0)

    results: list[EngineWeek] = []
    previous = ordered[0]
    anchor = _heaviest_working(previous.plan)
    weeks_since = 0
    for week in ordered[1:]:
        if week.trained or week.source is Source.ATHLETE or week.number < last_trained:
            previous = week
            if not week.trained:
                anchor, weeks_since = _heaviest_working(week.plan), 0
            continue

        is_final = week.number == final_number
        computed = _compute(week.number, previous, anchor, weeks_since + 1, final_week, is_final, ladder)
        results.append(computed)
        if computed.source is Source.ADJUSTED:
            anchor, weeks_since = _heaviest_working(computed.plan), 0
        else:
            weeks_since += 1
        previous = WeekState(week.number, week.target_rpe, computed.plan, computed.source)
    return results


def _compute(
    number: int,
    previous: WeekState,
    anchor: Decimal | None,
    weeks_since: int,
    final_week: FinalWeek,
    is_final: bool,
    ladder: Ladder,
) -> EngineWeek:
    plan = previous.plan
    if (is_final and final_week is FinalWeek.REST) or not plan:
        # No workouts in a rest week; and with no sets the week before,
        # there's nothing to build from.
        return EngineWeek(number, None, Source.PROJECTED, None)

    source = Source.ADJUSTED if previous.trained else Source.PROJECTED
    same_sets = tuple(range(len(plan)))

    if is_final and final_week is FinalWeek.REDUCED_LOAD:
        new_plan, reason = reduced_load(previous, ladder)
        return EngineWeek(number, new_plan, source, reason, same_sets)

    if is_final and final_week is FinalWeek.STRENGTH_TEST:
        new_plan, origins, reason = strength_test(previous, ladder)
        return EngineWeek(number, new_plan, source, reason, origins)

    if previous.trained:
        new_plan, reason = adjust(plan, previous.workout, previous.target_rpe, ladder)
        return EngineWeek(number, new_plan, source, reason, same_sets)

    new_plan = project(plan, anchor, weeks_since, ladder)
    return EngineWeek(number, new_plan, source, _projection_reason(new_plan), same_sets)


# --- Before a workout: projection (§5) ---


def project(plan: Plan, anchor: Decimal | None, weeks_since: int, ladder: Ladder) -> Plan:
    """The preview of the week after `plan`, the `weeks_since`-th projected
    week after the anchor. The running total grows by 5% of the anchor each
    week. The heaviest working set shows the heaviest weight on the ladder
    that isn't above the total, but never moves more than one step a week;
    every other working set moves with it, so a pyramid stays a pyramid.
    Warm-ups, rep ranges, set types and tempos are copied."""
    weights = [s.target_weight for s in _working_sets(plan) if s.target_weight is not None]
    if not weights:
        return plan
    if anchor is None:
        anchor = max(weights)

    heaviest = ladder.round_down(max(weights))
    total = anchor * (1 + PROJECTION_RATE * weeks_since)
    moves = min(ladder.step_up(heaviest), ladder.round_down(total)) > heaviest
    move = ladder.step_up if moves else ladder.round_down
    return tuple(
        s if s.is_warmup else replace(s, target_weight=_apply(move, s.target_weight))
        for s in plan
    )


def _projection_reason(plan: Plan) -> str:
    working = _working_sets(plan)
    if not working:
        return WARMUP_ONLY_REASON
    if all(s.target_weight is None for s in working):
        return NO_WEIGHTS_REASON
    return PROJECTED_REASON


# --- After a workout: the decision (§6) ---


def decide_progression(plan: Plan, workout: Workout | None, target_rpe: float | None) -> Decision:
    """Judges one completed workout. Each working set is compared against its
    own rep range, and logged RPE against the week's target (T). The rules
    are checked in order and the first that matches wins. The plan must have
    at least one working set; warm-ups are never judged."""
    working = [i for i, s in enumerate(plan) if not s.is_warmup]
    if workout is not None and workout.swapped_for:
        return Decision(
            Direction.HOLD,
            f"Held: you did {workout.swapped_for} instead, so these numbers stay.",
        )

    logs = [_logged(workout, i) for i in working]
    missing = sum(1 for log in logs if log is None or log.reps is None)
    if missing == len(working):
        return Decision(Direction.HOLD, "Held: no working sets were logged, so there isn't enough to judge.")
    if missing:
        verb = "wasn't" if missing == 1 else "weren't"
        return Decision(
            Direction.HOLD,
            f"Held: {missing} of {len(working)} working sets {verb} logged, "
            "so there isn't enough to judge.",
        )

    done = [(i, log) for i, log in zip(working, logs) if log is not None and log.reps is not None]
    short = [
        f"set {i + 1} fell short of {plan[i].rep_range_min} reps ({_num(log.reps)})"
        for i, log in done
        if log.reps < plan[i].rep_range_min
    ]
    if short:
        return Decision(Direction.DECREASE, f"Decreased: {_join(short)}.")

    rpes = [log.rpe for _, log in done if log.rpe is not None]
    if all(log.reps >= plan[i].rep_range_max for i, log in done):
        if target_rpe is None or all(r <= target_rpe + RPE_INCREASE_TOLERANCE for r in rpes):
            effort = (
                f", at up to RPE {_num(max(rpes))} (target {_num(target_rpe)})"
                if rpes and target_rpe is not None
                else ""
            )
            return Decision(
                Direction.INCREASE,
                f"Increased: you hit the top of the rep range on every working set{effort}.",
            )
        return Decision(
            Direction.HOLD,
            f"Held: you hit the top of the rep range, but RPE {_num(max(rpes))} was more than "
            f"{_num(RPE_INCREASE_TOLERANCE)} above the target of {_num(target_rpe)}.",
        )

    if target_rpe is not None and rpes and all(r >= target_rpe + RPE_DECREASE_THRESHOLD for r in rpes):
        rated = "every working set" if len(rpes) == len(done) else "every working set you rated"
        return Decision(
            Direction.DECREASE,
            f"Decreased: RPE was {_num(target_rpe + RPE_DECREASE_THRESHOLD)} or more on {rated}, "
            f"{_num(RPE_DECREASE_THRESHOLD)}+ above the target of {_num(target_rpe)}.",
        )

    return Decision(
        Direction.HOLD,
        "Held: reps were in range at a fitting RPE; let them climb before adding weight.",
    )


def adjust(
    plan: Plan, workout: Workout | None, target_rpe: float | None, ladder: Ladder
) -> tuple[Plan, str]:
    """The week after a trained week. Each working set steps from the weight
    lifted in it: one step up for an increase, rounded down onto the ladder
    for a hold, one step down for a decrease. Warm-ups and the rest of the
    plan are copied."""
    if not _working_sets(plan):
        return plan, WARMUP_ONLY_REASON

    decision = decide_progression(plan, workout, target_rpe)
    lifted = _lifted(plan, workout)
    move = {
        Direction.INCREASE: ladder.step_up,
        Direction.HOLD: ladder.round_down,
        Direction.DECREASE: ladder.step_down,
    }[decision.direction]
    new_plan = tuple(
        s if s.is_warmup else replace(s, target_weight=_apply(move, lifted[i]))
        for i, s in enumerate(plan)
    )

    reason = decision.reason
    if all(w is None for s, w in zip(plan, lifted) if not s.is_warmup):
        if decision.direction is not Direction.HOLD:
            reason += " These sets have no weights, so the plan stays as it is."
    else:
        reason += _weight_note(plan, workout, ladder)
    return new_plan, reason


def _weight_note(plan: Plan, workout: Workout | None, ladder: Ladder) -> str:
    """Says which weights an adjustment stepped from, when that isn't simply
    the plan: the athlete lifted something else, or something their gym
    doesn't have, which is rounded down onto the ladder first (§4). Only
    weights actually logged are described."""
    if workout is None or workout.swapped_for:
        return ""
    pairs = []
    for i, s in enumerate(plan):
        log = _logged(workout, i)
        if not s.is_warmup and log is not None and log.weight is not None:
            pairs.append((log.weight, s.target_weight))
    weights = {weight for weight, _ in pairs}
    off_ladder = {weight for weight in weights if ladder.round_down(weight) != weight}
    if not off_ladder and all(weight == target for weight, target in pairs):
        return ""

    if len(weights) > 1:
        return " Based on the weights you lifted" + (
            ", rounded down to weights your gym has." if off_ladder else "."
        )

    (weight,) = weights
    note = f" Based on the {_kg(weight)} you lifted"
    rounded = ladder.round_down(weight)
    if rounded > weight:
        return note + f", raised to {_kg(rounded)}, the lightest your gym has."
    if rounded < weight:
        return note + f", rounded down to {_kg(rounded)}, the nearest your gym has below it."
    targets = {target for _, target in pairs}
    if len(targets) == 1 and None not in targets:
        return note + f" (target {_kg(targets.pop())})."
    return note + "."


# --- The final week (§7) ---


def reduced_load(week_l: WeekState, ladder: Ladder) -> tuple[Plan, str]:
    """Every set, warm-ups included, at half of week L: its plan before it's
    trained, and what was lifted in it after (its target where nothing was
    logged). Halves round to the nearest weight on the ladder, ties lighter."""
    plan = week_l.plan or ()
    base = _lifted(plan, week_l.workout) if week_l.trained else [s.target_weight for s in plan]
    new_plan = tuple(
        replace(s, target_weight=_apply(ladder.half, weight)) for s, weight in zip(plan, base)
    )
    if week_l.trained:
        return new_plan, f"Reduced load: half of what you lifted in week {week_l.number}."
    return new_plan, (
        f"Reduced load: half of week {week_l.number}'s plan, in weights your gym has. "
        "A preview; it updates after your workouts."
    )


def strength_test(week_l: WeekState, ladder: Ladder) -> tuple[Plan, tuple[int, ...], str]:
    """Week L's warm-ups, unchanged, then the heavier half of its working
    sets (rounded up). "Heaviest" goes by week L's planned weights, ties go
    to the later sets, and the kept sets stay in their original order with
    their rep ranges. Before week L is trained they're one step above its
    plan. After, they're one step above what was lifted in it, or at what
    was lifted if week L's decision was a decrease (Q5)."""
    plan = week_l.plan or ()
    working = [i for i, s in enumerate(plan) if not s.is_warmup]
    if not working:
        return plan, tuple(range(len(plan))), WARMUP_ONLY_REASON

    keep = math.ceil(len(working) / 2)
    ranked = sorted(working, key=lambda i: (_weight_rank(plan[i].target_weight), i), reverse=True)
    kept = set(ranked[:keep])
    origins = tuple(i for i, s in enumerate(plan) if s.is_warmup or i in kept)
    sets = "heaviest working set" if keep == 1 else f"{keep} heaviest working sets"

    if not week_l.trained:
        base, move = [s.target_weight for s in plan], ladder.step_up
        reason = (
            f"Strength test: your {sets} from week {week_l.number}, one step heavier. "
            "A preview; it updates after your workouts."
        )
    else:
        decision = decide_progression(plan, week_l.workout, week_l.target_rpe)
        base = _lifted(plan, week_l.workout)
        if decision.direction is Direction.DECREASE:
            move = ladder.round_down
            reason = (
                f"Strength test: your {sets} from week {week_l.number}, at the weight you "
                f"lifted, since week {week_l.number} called for a decrease."
            )
        else:
            move = ladder.step_up
            reason = (
                f"Strength test: your {sets} from week {week_l.number}, one step above what "
                "you lifted."
            )

    new_plan = tuple(
        plan[i] if plan[i].is_warmup else replace(plan[i], target_weight=_apply(move, base[i]))
        for i in origins
    )
    return new_plan, origins, reason


# --- Helpers ---


def _working_sets(plan: Plan | None) -> list[PlannedSet]:
    return [s for s in plan or () if not s.is_warmup]


def _heaviest_working(plan: Plan | None) -> Decimal | None:
    weights = [s.target_weight for s in _working_sets(plan) if s.target_weight is not None]
    return max(weights, default=None)


def _logged(workout: Workout | None, index: int) -> LoggedSet | None:
    if workout is None or index >= len(workout.logged):
        return None
    return workout.logged[index]


def _lifted(plan: Plan, workout: Workout | None) -> list[Decimal | None]:
    """The weight each set was lifted at: what was logged, or the set's
    target where no weight was logged. A swapped exercise's weights say
    nothing about the planned one, so a swap counts as nothing logged."""
    if workout is not None and workout.swapped_for:
        workout = None
    lifted = []
    for i, s in enumerate(plan):
        log = _logged(workout, i)
        lifted.append(log.weight if log is not None and log.weight is not None else s.target_weight)
    return lifted


def _apply(move: Callable[[Decimal], Decimal], weight: Decimal | None) -> Decimal | None:
    """No weight stays no weight: bodyweight work progresses in reps, which
    the athlete chooses (§4)."""
    return None if weight is None else move(weight)


def _weight_rank(weight: Decimal | None) -> Decimal:
    return Decimal("-Infinity") if weight is None else weight


def _num(value: float | Decimal) -> str:
    """8.0 -> "8", 8.5 -> "8.5", Decimal("12.50") -> "12.5"."""
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    return f"{value:g}"


def _kg(weight: Decimal) -> str:
    return f"{_num(weight)} kg"


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
