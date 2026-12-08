"""
Domain model for Mesocycle down through Set Prescription. No Program layer
— mesocycles belong directly to the athlete (decided 2026-08-29, see
docs/project-brief.md decisions log).

"Week" here is NOT a calendar concept. It's derived from how many training
days the athlete has actually completed since the mesocycle started
(sessions_completed), divided by how many training days per week this
mesocycle has (the number of workout templates). Skipping a day just
delays the derived week boundary — it doesn't create a gap. See
mesocycle_service.current_position() for the actual math.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class MesocycleStatus(str, Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    COMPLETED = "completed"
    ABANDONED = "abandoned"


@dataclass
class Mesocycle:
    id: int | None
    athlete_id: int
    name: str
    number_of_weeks: int  # MIN_WEEKS to MAX_WEEKS, see shape_problem
    # What the last week does: "normal" | "reduced_load" | "rest" |
    # "strength_test" (table-backed, see infra). Only reduced_load and rest
    # make it a deload week.
    final_week_strategy: str
    status: MesocycleStatus
    sessions_completed: int = 0


@dataclass
class Week:
    id: int | None
    mesocycle_id: int
    week_number: int
    is_deload: bool
    target_rpe: float | None  # computed at creation, not entered — see mesocycle_service


@dataclass
class WorkoutTemplate:
    id: int | None
    mesocycle_id: int
    name: str
    order_in_split: int


@dataclass
class TemplateExercise:
    """One exercise slot within a WorkoutTemplate — the SHAPE (which
    exercise, what order), reused unchanged across every week."""

    id: int | None
    workout_template_id: int
    exercise_id: int
    exercise_name: str
    order_in_workout: int


@dataclass
class SetPrescription:
    """One planned set. set_type and tempo live HERE, per-set, not on the
    exercise prescription as a whole. target_rpe is NOT stored here — it's
    computed at the Week level (every exercise that week shares the same
    target) and surfaced onto each set only when assembling an API
    response, for convenience."""

    id: int | None
    set_number: int
    set_type: str
    tempo: str
    rep_range_min: int
    rep_range_max: int
    target_rpe: float | None = None
    # A suggestion, not a mandate — the athlete still enters whatever
    # weight they actually used. None where nothing has a weight, such as
    # bodyweight work.
    target_weight: float | None = None


@dataclass
class ExercisePrescription:
    """The week-specific NUMBERS for one TemplateExercise slot. source says
    who owns them (the athlete, or the progression engine's projection or
    adjustment) and reason is the engine's explanation, None for the
    athlete's own weeks."""

    id: int | None
    template_exercise_id: int
    week_id: int
    notes: str
    source: str = "athlete"
    reason: str | None = None
    sets: list[SetPrescription] = field(default_factory=list)
    # True once this training day's workout for this week is completed: the
    # plan is then history and can't change (the M3 lock).
    trained: bool = False


# The limits a planned or logged set must stay within (logged sets: see
# domain/performance.py). They catch typing slips, such as 812 for 8-12,
# rather than encode any training rule.
MAX_REPS = 100
MAX_WEIGHT = 1000


def set_problem(rep_range_min: int, rep_range_max: int, target_weight: float | None) -> str | None:
    """What's wrong with one planned set, in words for the athlete, or None
    if nothing is."""
    if rep_range_min < 1 or rep_range_max < 1:
        return "Reps must be at least 1."
    if rep_range_min > MAX_REPS or rep_range_max > MAX_REPS:
        return f"Reps can be at most {MAX_REPS}."
    if rep_range_min > rep_range_max:
        return "A rep range's lower number can't be above its upper one."
    if target_weight is not None and not 0 <= target_weight <= MAX_WEIGHT:
        return f"A weight must be between 0 and {MAX_WEIGHT} kg."
    return None


# How long a mesocycle can be, in weeks: anything up to a year (decided
# 2026-12-08, replacing 4 to 12). Like the set limits, these catch slips
# rather than encode a training rule.
MIN_WEEKS = 1
MAX_WEEKS = 52


def shape_problem(number_of_weeks: int, final_week_strategy: str) -> str | None:
    """What's wrong with a mesocycle's length and final week, in words for
    the athlete, or None if nothing is. A 1-week mesocycle can only end with
    a normal week: its only week is week 1, which the athlete plans, so
    there's no separate last week to deload or test in."""
    if not MIN_WEEKS <= number_of_weeks <= MAX_WEEKS:
        return f"A mesocycle can be {MIN_WEEKS} to {MAX_WEEKS} weeks long."
    if number_of_weeks == 1 and final_week_strategy != "normal":
        return "A 1-week mesocycle has no separate final week, so its final week can only be Normal."
    return None
