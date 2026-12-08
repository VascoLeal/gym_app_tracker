import math
from dataclasses import dataclass
from fractions import Fraction

from sqlalchemy.orm import Session, selectinload

from app.application.progression_service import replan_slots
from app.domain.mesocycle import (
    ExercisePrescription,
    MesocycleStatus,
    SetPrescription,
    set_problem,
    shape_problem,
)
from app.domain.progression import Source
from app.infrastructure.exercise_models import SetTypeModel, TempoModel
from app.infrastructure.mesocycle_models import (
    ExercisePrescriptionModel,
    FinalWeekStrategyModel,
    MesocycleModel,
    SetPrescriptionModel,
    TemplateExerciseModel,
    WeekModel,
    WorkoutTemplateModel,
)
from app.infrastructure.session_models import WorkoutSessionModel

_LOCKED_STATUSES = (MesocycleStatus.COMPLETED.value, MesocycleStatus.ABANDONED.value)

# Final-week strategies that turn the last week into a deload week. "normal"
# keeps it a normal training week.
DELOAD_FINAL_WEEKS = ("rest", "reduced_load")


class InvalidMesocycleShape(Exception):
    """Raised for a length out of range, or a final week a mesocycle of that
    length can't have. Its message is written for the athlete (see
    domain/mesocycle.py's shape_problem), and the app shows it as it is."""
    pass


class UnknownFinalWeekStrategy(Exception):
    pass


class MesocycleNotReady(Exception):
    """Raised when starting a draft that can't be trained yet. args[0] is a
    list of plain sentences saying what's missing."""
    pass


class AthleteAlreadyHasActiveMesocycle(Exception):
    """args[0] is the running mesocycle's name, so the refusal can say
    which one to stop."""
    pass


class MesocycleNotFound(Exception):
    """Also raised when a mesocycle exists but belongs to a different
    athlete — deliberately indistinguishable from "doesn't exist" at all,
    so a request can't be used to probe whether someone else's mesocycle
    exists."""
    pass


class MesocycleAlreadyStarted(Exception):
    pass


class MesocycleStillActive(Exception):
    pass


class MesocycleNotDraft(Exception):
    pass


class MesocycleLocked(Exception):
    """Raised when trying to mutate a completed/abandoned mesocycle —
    these are locked to preserve accurate history, per the athlete's
    explicit request."""
    pass


class SlotWeekAlreadyTrained(Exception):
    """Raised when editing the plan of an exercise slot for a week whose
    session for that training day is already completed. That plan is what
    the logged sets were measured against, so changing it would rewrite the
    expected-vs-actual history. Other days of the same week stay editable."""
    pass


class WeekNotInMesocycle(Exception):
    pass


class PrescriptionAlreadyExists(Exception):
    pass


class TemplateExerciseNotFound(Exception):
    """Also raised for a real template exercise owned by someone else —
    see MesocycleNotFound's docstring; same reasoning applies everywhere
    ownership is checked."""
    pass


class SetPrescriptionNotFound(Exception):
    pass


class ExercisePrescriptionNotFound(Exception):
    pass


class WorkoutTemplateNotFound(Exception):
    pass


class WeekOneIsTheAthletes(Exception):
    """Raised when resetting week 1 to auto: week 1 is always the athlete's,
    since every later week is built from it."""
    pass


class InvalidSets(Exception):
    """Raised when planned sets break a rule: reps out of range, an unknown
    set type or tempo, and so on. Its message is written for the athlete,
    and the app shows it as it is."""
    pass


class SetNotInPlan(Exception):
    """Raised when a save names a set that isn't one of the week's sets
    (any more): the screen is out of date, for example because the engine
    dropped that set after the editor was opened."""
    pass


@dataclass
class WorkoutTemplateInput:
    name: str
    order_in_split: int
    exercise_ids: list[int]  # in workout order


def compute_week_target_rpes(
    number_of_weeks: int, final_week_strategy_name: str
) -> dict[int, float | None]:
    """Maps week_number -> target RPE. Non-deload weeks get a linear ramp
    from 7 (week 1) to 10 (the last non-deload week), rounded to the
    nearest whole number with halves rounded up, so 8 weeks with a
    reduced-load final week ramp 7, 8, 8, 9, 9, 10, 10 (decided 2026-12-07).
    A "rest" or "reduced_load" deload week gets no target at all. "normal"
    and "strength_test" have no deload week, so every week is part of the
    ramp and a strength test lands on RPE 10.

    A block with a single training week (1 week, or 2 ending in a deload)
    has nothing to ramp over, so that week stays at the ramp's start, 7, as
    week 1 does in every other block (decided 2026-12-08, when lengths
    under 4 weeks became possible)."""
    has_deload_week = final_week_strategy_name in DELOAD_FINAL_WEEKS
    non_deload_weeks = number_of_weeks - 1 if has_deload_week else number_of_weeks

    targets: dict[int, float | None] = {}
    for week_number in range(1, non_deload_weeks + 1):
        week_index = week_number - 1
        if non_deload_weeks == 1:
            rpe = Fraction(7)
        else:
            # Exact fractions, so a ramp value of 8.5 is exactly a half.
            rpe = 7 + Fraction(3 * week_index, non_deload_weeks - 1)
        targets[week_number] = float(math.floor(rpe + Fraction(1, 2)))

    if has_deload_week:
        targets[number_of_weeks] = None

    return targets


# --- Guards ---


def _assert_no_active_mesocycle(db: Session, athlete_id: int) -> None:
    existing = (
        db.query(MesocycleModel)
        .filter(
            MesocycleModel.athlete_id == athlete_id,
            MesocycleModel.status == MesocycleStatus.ACTIVE.value,
        )
        .first()
    )
    if existing is not None:
        raise AthleteAlreadyHasActiveMesocycle(existing.name)


def _assert_not_started(mesocycle: MesocycleModel) -> None:
    """Shape (training days, which exercises and in what order, length and
    final-week strategy) is only editable while the mesocycle is a draft.
    The current week and day are derived by dividing sessions_completed by
    the number of training days, so removing a day mid-block would silently
    move the athlete's position. Blocked from the moment it starts, not
    from the first completed session (decided 2026-11-06)."""
    if mesocycle.status != MesocycleStatus.DRAFT.value:
        raise MesocycleAlreadyStarted(mesocycle.id)


def _assert_mutable(mesocycle: MesocycleModel) -> None:
    """Completed/abandoned mesocycles are locked entirely — no add, edit,
    or remove on anything inside them, so they stay accurate history."""
    if mesocycle.status in _LOCKED_STATUSES:
        raise MesocycleLocked(mesocycle.id)


def _assert_slot_week_not_trained(
    db: Session, template_exercise: TemplateExerciseModel, week_id: int
) -> None:
    """Protects one exercise slot's plan for one week once that training
    day's session for that week is completed. Locks per slot and week, not
    the whole week: finishing Monday's session leaves Thursday's plan for
    the same week editable."""
    trained = (
        db.query(WorkoutSessionModel)
        .filter(
            WorkoutSessionModel.week_id == week_id,
            WorkoutSessionModel.workout_template_id == template_exercise.workout_template_id,
            WorkoutSessionModel.status == "completed",
        )
        .first()
    )
    if trained is not None:
        raise SlotWeekAlreadyTrained(week_id)


def _find_final_week_strategy(db: Session, name: str) -> FinalWeekStrategyModel:
    strategy = (
        db.query(FinalWeekStrategyModel).filter(FinalWeekStrategyModel.name == name).first()
    )
    if strategy is None:
        raise UnknownFinalWeekStrategy(name)
    return strategy


def _next_draft_position(db: Session, athlete_id: int) -> int:
    """New drafts join the end of the athlete's list of drafts."""
    positions = [
        m.draft_position
        for m in db.query(MesocycleModel).filter(
            MesocycleModel.athlete_id == athlete_id,
            MesocycleModel.status == MesocycleStatus.DRAFT.value,
        )
    ]
    return max(positions, default=0) + 1


# --- Mesocycle lifecycle ---


def create_mesocycle(
    db: Session,
    athlete_id: int,
    name: str,
    number_of_weeks: int,
    final_week_strategy_name: str,
    workout_templates: list[WorkoutTemplateInput] | None = None,
) -> MesocycleModel:
    """Creates a new mesocycle in DRAFT status — NOT active yet. An
    athlete can have any number of drafts (e.g. planning the next block
    while still training the current one); only starting one (see
    start_mesocycle) is limited to one at a time. Auto-generates its
    weeks, plus any workout templates and exercise slots given. Training
    days are optional here: the app creates the draft first and adds days
    afterwards, and start_mesocycle refuses a draft that still has none."""
    strategy = _find_final_week_strategy(db, final_week_strategy_name)
    problem = shape_problem(number_of_weeks, final_week_strategy_name)
    if problem is not None:
        raise InvalidMesocycleShape(problem)

    mesocycle = MesocycleModel(
        athlete_id=athlete_id,
        name=name,
        number_of_weeks=number_of_weeks,
        final_week_strategy_id=strategy.id,
        status=MesocycleStatus.DRAFT.value,
        sessions_completed=0,
        draft_position=_next_draft_position(db, athlete_id),
    )
    db.add(mesocycle)
    db.flush()

    _sync_weeks(db, mesocycle, number_of_weeks, final_week_strategy_name)
    _create_workout_templates(db, mesocycle.id, workout_templates or [])

    db.commit()
    db.refresh(mesocycle)
    return mesocycle


def _sync_weeks(
    db: Session, mesocycle: MesocycleModel, number_of_weeks: int, final_week_strategy_name: str
) -> None:
    """Creates (or, for edit_mesocycle, reconciles) this mesocycle's Week
    rows to match number_of_weeks/final_week_strategy_name. Safe to call on
    an existing mesocycle ONLY when _assert_not_started has already passed —
    otherwise this could delete weeks real sessions reference."""
    existing_weeks = {w.week_number: w for w in mesocycle.weeks}
    target_rpes = compute_week_target_rpes(number_of_weeks, final_week_strategy_name)

    for week_number, week in list(existing_weeks.items()):
        if week_number > number_of_weeks:
            db.delete(week)
            del existing_weeks[week_number]

    for week_number in range(1, number_of_weeks + 1):
        is_deload = (
            final_week_strategy_name in DELOAD_FINAL_WEEKS
            and week_number == number_of_weeks
        )
        if week_number in existing_weeks:
            existing_weeks[week_number].is_deload = is_deload
            existing_weeks[week_number].target_rpe = target_rpes[week_number]
        else:
            db.add(WeekModel(
                mesocycle_id=mesocycle.id,
                week_number=week_number,
                is_deload=is_deload,
                target_rpe=target_rpes[week_number],
            ))


def _create_workout_templates(
    db: Session, mesocycle_id: int, workout_templates: list[WorkoutTemplateInput]
) -> None:
    for wt in workout_templates:
        template = WorkoutTemplateModel(
            mesocycle_id=mesocycle_id, name=wt.name, order_in_split=wt.order_in_split
        )
        db.add(template)
        db.flush()

        for position, exercise_id in enumerate(wt.exercise_ids, start=1):
            db.add(TemplateExerciseModel(
                workout_template_id=template.id,
                exercise_id=exercise_id,
                order_in_workout=position,
            ))


def start_problems(db: Session, mesocycle: MesocycleModel) -> list[str]:
    """What stops this draft from being started, as plain sentences; empty
    when it's ready. A mesocycle needs at least one training day, every day
    needs an exercise, and every exercise needs a week 1 plan with at least
    one set: that's what the first sessions are measured against, and what
    later weeks will be projected from (decided 2026-11-06, Q3)."""
    templates = mesocycle.workout_templates
    if not templates:
        return ["Add at least one training day."]

    problems = [f"{t.name} has no exercises." for t in templates if not t.exercises]

    week_1 = next(w for w in mesocycle.weeks if w.week_number == 1)
    planned_slot_ids = {
        p.template_exercise_id
        for p in db.query(ExercisePrescriptionModel)
        .options(selectinload(ExercisePrescriptionModel.sets))
        .filter(ExercisePrescriptionModel.week_id == week_1.id)
        if p.sets
    }
    unplanned = [
        f"{te.exercise.name} ({t.name})"
        for t in templates
        for te in t.exercises
        if te.id not in planned_slot_ids
    ]
    if unplanned:
        problems.append(f"Plan week 1 for: {', '.join(unplanned)}.")
    return problems


def start_mesocycle(db: Session, mesocycle_id: int, athlete_id: int) -> MesocycleModel:
    """Activates a DRAFT mesocycle. This is where the one-active-at-a-time
    rule is enforced now — not at creation time — so an athlete can freely
    draft up future blocks while still training a current one."""
    mesocycle = get_mesocycle(db, mesocycle_id, athlete_id)
    if mesocycle is None:
        raise MesocycleNotFound(mesocycle_id)
    if mesocycle.status != MesocycleStatus.DRAFT.value:
        raise MesocycleNotDraft(mesocycle.status)

    problems = start_problems(db, mesocycle)
    if problems:
        raise MesocycleNotReady(problems)

    _assert_no_active_mesocycle(db, athlete_id)

    mesocycle.status = MesocycleStatus.ACTIVE.value
    db.commit()
    db.refresh(mesocycle)
    return mesocycle


def edit_mesocycle(
    db: Session,
    mesocycle_id: int,
    athlete_id: int,
    name: str | None = None,
    number_of_weeks: int | None = None,
    final_week_strategy_name: str | None = None,
) -> MesocycleModel:
    """name is editable until the mesocycle ends. number_of_weeks and
    final_week_strategy_name are shape: only editable while the mesocycle is
    a draft, since they drive the RPE ramp and total-session math.
    Shortening a draft deletes the weeks past its new end, plans included;
    the app asks first when any of those plans is the athlete's own."""
    mesocycle = get_mesocycle(db, mesocycle_id, athlete_id)
    if mesocycle is None:
        raise MesocycleNotFound(mesocycle_id)
    _assert_mutable(mesocycle)

    if name is not None:
        mesocycle.name = name

    if number_of_weeks is not None or final_week_strategy_name is not None:
        _assert_not_started(mesocycle)

        new_weeks = number_of_weeks if number_of_weeks is not None else mesocycle.number_of_weeks
        new_strategy_name = final_week_strategy_name or mesocycle.final_week_strategy.name
        new_strategy = _find_final_week_strategy(db, new_strategy_name)
        # Checked on the result, so a 4-week draft ending in Rest can't be
        # shortened to 1 week without also choosing Normal.
        problem = shape_problem(new_weeks, new_strategy_name)
        if problem is not None:
            raise InvalidMesocycleShape(problem)

        mesocycle.final_week_strategy_id = new_strategy.id
        mesocycle.number_of_weeks = new_weeks
        _sync_weeks(db, mesocycle, new_weeks, new_strategy_name)
        # The length and final week shape every later week (§9, 4).
        replan_slots(db, mesocycle_id)

    db.commit()
    db.refresh(mesocycle)
    return mesocycle


def stop_mesocycle(db: Session, mesocycle_id: int, athlete_id: int, keep_as_history: bool) -> None:
    """keep_as_history=True marks it ABANDONED (visible in history, per the
    athlete's choice); False deletes it outright, sessions included. Only
    valid for an ACTIVE mesocycle — a draft should just be deleted directly.

    A workout still in progress is closed as abandoned. Left open, it could
    still be logged into and completed, which would count a session on a
    mesocycle that has already ended."""
    mesocycle = (
        db.query(MesocycleModel)
        .filter(MesocycleModel.id == mesocycle_id, MesocycleModel.athlete_id == athlete_id)
        .first()
    )
    if mesocycle is None:
        raise MesocycleNotFound(mesocycle_id)
    if mesocycle.status != MesocycleStatus.ACTIVE.value:
        raise MesocycleNotDraft(mesocycle.status)  # reused: "not in the expected state"

    if keep_as_history:
        db.query(WorkoutSessionModel).filter(
            WorkoutSessionModel.mesocycle_id == mesocycle.id,
            WorkoutSessionModel.status == "in_progress",
        ).update({"status": "abandoned"})
        mesocycle.status = MesocycleStatus.ABANDONED.value
        db.commit()
    else:
        db.delete(mesocycle)
        db.commit()


def copy_mesocycle(db: Session, source_mesocycle_id: int, athlete_id: int, new_name: str) -> MesocycleModel:
    """Duplicates a mesocycle's SHAPE (weeks, workout templates, exercise
    slots) into a brand new DRAFT mesocycle for the same athlete —
    start_mesocycle activates it when the athlete is ready. Deliberately
    does NOT copy prescriptions — starting numbers adjusted from the
    previous mesocycle's performance is progression-engine work, done
    live during training, not at copy time."""
    source = get_mesocycle(db, source_mesocycle_id, athlete_id)
    if source is None:
        raise MesocycleNotFound(source_mesocycle_id)

    strategy_name = source.final_week_strategy.name
    templates = [
        WorkoutTemplateInput(
            name=t.name,
            order_in_split=t.order_in_split,
            exercise_ids=[te.exercise_id for te in t.exercises],
        )
        for t in source.workout_templates
    ]

    return create_mesocycle(
        db,
        athlete_id=athlete_id,
        name=new_name,
        number_of_weeks=source.number_of_weeks,
        final_week_strategy_name=strategy_name,
        workout_templates=templates,
    )


def delete_mesocycle(db: Session, mesocycle_id: int, athlete_id: int) -> None:
    """Removes a mesocycle entirely — drafts, completed, or abandoned
    ones. An active mesocycle must be stopped first (via stop_mesocycle).
    This is intentionally NOT blocked by _assert_mutable: choosing to
    delete a completed record entirely is different from tampering with
    its contents, which IS blocked everywhere else."""
    mesocycle = (
        db.query(MesocycleModel)
        .filter(MesocycleModel.id == mesocycle_id, MesocycleModel.athlete_id == athlete_id)
        .first()
    )
    if mesocycle is None:
        raise MesocycleNotFound(mesocycle_id)
    if mesocycle.status == MesocycleStatus.ACTIVE.value:
        raise MesocycleStillActive(mesocycle_id)

    db.delete(mesocycle)
    db.commit()


def get_mesocycle(db: Session, mesocycle_id: int, athlete_id: int) -> MesocycleModel | None:
    """athlete_id is enforced right here in the query's WHERE clause —
    the constitution's "per-user data isolation enforced at the query
    level" baseline, not a check bolted on after fetching."""
    return (
        db.query(MesocycleModel)
        .options(
            selectinload(MesocycleModel.final_week_strategy),
            selectinload(MesocycleModel.weeks),
            selectinload(MesocycleModel.workout_templates)
            .selectinload(WorkoutTemplateModel.exercises)
            .selectinload(TemplateExerciseModel.exercise),
        )
        .filter(MesocycleModel.id == mesocycle_id, MesocycleModel.athlete_id == athlete_id)
        .first()
    )


def list_athlete_mesocycles(db: Session, athlete_id: int) -> list[MesocycleModel]:
    """In the order Home shows them: the active mesocycle first, then drafts
    in the athlete's chosen order (the first is up next), then finished
    ones, newest first."""
    rows = db.query(MesocycleModel).filter(MesocycleModel.athlete_id == athlete_id).all()
    status_rank = {MesocycleStatus.ACTIVE.value: 0, MesocycleStatus.DRAFT.value: 1}

    def sort_key(m: MesocycleModel) -> tuple[int, int, int]:
        is_draft = m.status == MesocycleStatus.DRAFT.value
        return (status_rank.get(m.status, 2), m.draft_position if is_draft else 0, -m.id)

    return sorted(rows, key=sort_key)


def reorder_draft(
    db: Session, mesocycle_id: int, athlete_id: int, new_position: int
) -> list[MesocycleModel]:
    """Moves a draft to new_position (1 = up next) among the athlete's
    drafts, and returns the drafts in their new order. Positions are
    renumbered 1..n each time, so gaps left by started or deleted drafts
    disappear."""
    mesocycle = (
        db.query(MesocycleModel)
        .filter(MesocycleModel.id == mesocycle_id, MesocycleModel.athlete_id == athlete_id)
        .first()
    )
    if mesocycle is None:
        raise MesocycleNotFound(mesocycle_id)
    if mesocycle.status != MesocycleStatus.DRAFT.value:
        raise MesocycleNotDraft(mesocycle.status)

    drafts = [
        m for m in list_athlete_mesocycles(db, athlete_id)
        if m.status == MesocycleStatus.DRAFT.value
    ]
    drafts.remove(mesocycle)
    clamped_position = max(1, min(new_position, len(drafts) + 1))
    drafts.insert(clamped_position - 1, mesocycle)
    for position, m in enumerate(drafts, start=1):
        m.draft_position = position

    db.commit()
    return drafts


def total_required_sessions(mesocycle: MesocycleModel) -> int:
    """How many sessions this mesocycle needs before it's done.

    A "rest" deload week needs ZERO sessions — there's no calendar to wait
    out in this model, so the mesocycle simply finishes once the last
    NORMAL week's sessions are complete. "reduced_load" still trains that
    week (just lighter), so it counts like any other week."""
    training_days_per_week = len(mesocycle.workout_templates)
    effective_weeks = mesocycle.number_of_weeks
    if mesocycle.final_week_strategy.name == "rest":
        effective_weeks -= 1
    return effective_weeks * training_days_per_week


def current_position(mesocycle: MesocycleModel) -> tuple[int, WorkoutTemplateModel | None]:
    """Derives (current_week_number, next_workout_template) from
    sessions_completed — see domain/mesocycle.py module docstring for why
    this is session-count-based rather than calendar-based. Returns
    (number_of_weeks, None) once the mesocycle's total sessions are done."""
    training_days_per_week = len(mesocycle.workout_templates)
    if training_days_per_week == 0:
        return 1, None

    if mesocycle.sessions_completed >= total_required_sessions(mesocycle):
        return mesocycle.number_of_weeks, None

    current_week_number = mesocycle.sessions_completed // training_days_per_week + 1
    next_template_index = mesocycle.sessions_completed % training_days_per_week
    next_template = mesocycle.workout_templates[next_template_index]
    return current_week_number, next_template


def day_number(mesocycle: MesocycleModel, workout_template_id: int) -> int:
    """A training day's place in the weekly rotation, counting from 1 — the
    "Day 2" in "Week 3 · Day 2 of 4". Counted from the rotation order rather
    than read from order_in_split, which callers set and may leave gaps in."""
    ids = [t.id for t in mesocycle.workout_templates]
    return ids.index(workout_template_id) + 1


# --- Workout templates & template exercises ---


def add_workout_template(
    db: Session, mesocycle_id: int, athlete_id: int, name: str, order_in_split: int,
    exercise_ids: list[int],
) -> WorkoutTemplateModel:
    """Adds a whole new training day. Changes training_days_per_week, so
    restricted the same way as exercise-selection edits."""
    mesocycle = get_mesocycle(db, mesocycle_id, athlete_id)
    if mesocycle is None:
        raise MesocycleNotFound(mesocycle_id)
    _assert_mutable(mesocycle)
    _assert_not_started(mesocycle)

    template = WorkoutTemplateModel(
        mesocycle_id=mesocycle_id, name=name, order_in_split=order_in_split
    )
    db.add(template)
    db.flush()
    for position, exercise_id in enumerate(exercise_ids, start=1):
        db.add(TemplateExerciseModel(
            workout_template_id=template.id, exercise_id=exercise_id, order_in_workout=position
        ))
    db.commit()
    db.refresh(template)
    return template


def edit_workout_template(
    db: Session, workout_template_id: int, athlete_id: int, name: str
) -> WorkoutTemplateModel:
    """Rename only — cosmetic, always allowed regardless of whether the
    mesocycle has started (just not once it's completed/abandoned)."""
    template = (
        db.query(WorkoutTemplateModel).filter(WorkoutTemplateModel.id == workout_template_id).first()
    )
    if template is None or template.mesocycle.athlete_id != athlete_id:
        raise WorkoutTemplateNotFound(workout_template_id)
    _assert_mutable(template.mesocycle)

    template.name = name
    db.commit()
    db.refresh(template)
    return template


def reorder_workout_template(
    db: Session, workout_template_id: int, athlete_id: int, new_position: int
) -> list[WorkoutTemplateModel]:
    """Moves a training day to a new position in the weekly rotation.
    Restricted the same as adding/removing a day — changes the rotation
    order that current_position() walks through."""
    template = (
        db.query(WorkoutTemplateModel).filter(WorkoutTemplateModel.id == workout_template_id).first()
    )
    if template is None or template.mesocycle.athlete_id != athlete_id:
        raise WorkoutTemplateNotFound(workout_template_id)
    mesocycle = template.mesocycle
    _assert_mutable(mesocycle)
    _assert_not_started(mesocycle)

    templates = sorted(mesocycle.workout_templates, key=lambda t: t.order_in_split)
    templates.remove(template)
    clamped_position = max(1, min(new_position, len(templates) + 1))
    templates.insert(clamped_position - 1, template)

    for position, t in enumerate(templates, start=1):
        t.order_in_split = position

    db.commit()
    for t in templates:
        db.refresh(t)
    return templates


def remove_workout_template(db: Session, workout_template_id: int, athlete_id: int) -> None:
    template = (
        db.query(WorkoutTemplateModel).filter(WorkoutTemplateModel.id == workout_template_id).first()
    )
    if template is None or template.mesocycle.athlete_id != athlete_id:
        raise WorkoutTemplateNotFound(workout_template_id)
    mesocycle = template.mesocycle
    _assert_mutable(mesocycle)
    _assert_not_started(mesocycle)

    db.delete(template)
    db.flush()

    remaining = (
        db.query(WorkoutTemplateModel)
        .filter(WorkoutTemplateModel.mesocycle_id == mesocycle.id)
        .order_by(WorkoutTemplateModel.order_in_split)
        .all()
    )
    for position, t in enumerate(remaining, start=1):
        t.order_in_split = position

    db.commit()


def edit_template_exercise(
    db: Session, template_exercise_id: int, athlete_id: int, exercise_id: int
) -> TemplateExerciseModel:
    template_exercise = (
        db.query(TemplateExerciseModel)
        .filter(TemplateExerciseModel.id == template_exercise_id)
        .first()
    )
    if template_exercise is None or template_exercise.workout_template.mesocycle.athlete_id != athlete_id:
        raise TemplateExerciseNotFound(template_exercise_id)

    mesocycle = template_exercise.workout_template.mesocycle
    _assert_mutable(mesocycle)
    _assert_not_started(mesocycle)

    template_exercise.exercise_id = exercise_id
    # A different exercise can use different equipment, and so a different
    # ladder of weights.
    replan_slots(db, mesocycle.id, [template_exercise_id])
    db.commit()
    db.refresh(template_exercise)
    return template_exercise


def add_template_exercise(
    db: Session, workout_template_id: int, athlete_id: int, exercise_id: int
) -> TemplateExerciseModel:
    template = (
        db.query(WorkoutTemplateModel)
        .filter(WorkoutTemplateModel.id == workout_template_id)
        .first()
    )
    if template is None or template.mesocycle.athlete_id != athlete_id:
        raise WorkoutTemplateNotFound(workout_template_id)

    _assert_mutable(template.mesocycle)
    _assert_not_started(template.mesocycle)

    next_position = len(template.exercises) + 1
    template_exercise = TemplateExerciseModel(
        workout_template_id=workout_template_id,
        exercise_id=exercise_id,
        order_in_workout=next_position,
    )
    db.add(template_exercise)
    db.commit()
    db.refresh(template_exercise)
    return template_exercise


def remove_template_exercise(db: Session, template_exercise_id: int, athlete_id: int) -> None:
    template_exercise = (
        db.query(TemplateExerciseModel)
        .filter(TemplateExerciseModel.id == template_exercise_id)
        .first()
    )
    if template_exercise is None or template_exercise.workout_template.mesocycle.athlete_id != athlete_id:
        raise TemplateExerciseNotFound(template_exercise_id)

    template = template_exercise.workout_template
    _assert_mutable(template.mesocycle)
    _assert_not_started(template.mesocycle)

    db.delete(template_exercise)
    db.flush()

    remaining = (
        db.query(TemplateExerciseModel)
        .filter(TemplateExerciseModel.workout_template_id == template.id)
        .order_by(TemplateExerciseModel.order_in_workout)
        .all()
    )
    for position, te in enumerate(remaining, start=1):
        te.order_in_workout = position

    db.commit()


def reorder_template_exercise(
    db: Session, template_exercise_id: int, athlete_id: int, new_position: int
) -> list[TemplateExerciseModel]:
    template_exercise = (
        db.query(TemplateExerciseModel)
        .filter(TemplateExerciseModel.id == template_exercise_id)
        .first()
    )
    if template_exercise is None or template_exercise.workout_template.mesocycle.athlete_id != athlete_id:
        raise TemplateExerciseNotFound(template_exercise_id)

    template = template_exercise.workout_template
    _assert_mutable(template.mesocycle)
    _assert_not_started(template.mesocycle)

    exercises = sorted(template.exercises, key=lambda te: te.order_in_workout)
    exercises.remove(template_exercise)
    clamped_position = max(1, min(new_position, len(exercises) + 1))
    exercises.insert(clamped_position - 1, template_exercise)

    for position, te in enumerate(exercises, start=1):
        te.order_in_workout = position

    db.commit()
    for te in exercises:
        db.refresh(te)
    return exercises


# --- Exercise & set prescriptions ---


@dataclass
class SetPrescriptionInput:
    set_type: str
    tempo: str
    rep_range_min: int
    rep_range_max: int
    target_weight: float | None = None


def _checked_reference_rows(
    db: Session, sets: list[SetPrescriptionInput], first_number: int = 1
) -> tuple[dict[str, SetTypeModel], dict[str, TempoModel]]:
    """The set type and tempo rows by name, once every set has been checked
    against them and against the limits in set_problem. An unknown name
    would otherwise fail in the database as a 500. Messages name the set,
    counting from first_number."""
    set_types_by_name = {s.name: s for s in db.query(SetTypeModel).all()}
    tempos_by_name = {t.name: t for t in db.query(TempoModel).all()}
    for number, s in enumerate(sets, start=first_number):
        if s.set_type not in set_types_by_name:
            raise InvalidSets(f"Set {number}: unknown set type '{s.set_type}'.")
        if s.tempo not in tempos_by_name:
            raise InvalidSets(f"Set {number}: unknown tempo '{s.tempo}'.")
        problem = set_problem(s.rep_range_min, s.rep_range_max, s.target_weight)
        if problem is not None:
            raise InvalidSets(f"Set {number}: {problem}")
    return set_types_by_name, tempos_by_name


def add_prescription(
    db: Session,
    template_exercise_id: int,
    athlete_id: int,
    week_id: int,
    notes: str,
    sets: list[SetPrescriptionInput],
) -> ExercisePrescription:
    template_exercise = (
        db.query(TemplateExerciseModel)
        .filter(TemplateExerciseModel.id == template_exercise_id)
        .first()
    )
    if template_exercise is None or template_exercise.workout_template.mesocycle.athlete_id != athlete_id:
        raise TemplateExerciseNotFound(template_exercise_id)
    mesocycle = template_exercise.workout_template.mesocycle
    _assert_mutable(mesocycle)

    # Without this, a week from any mesocycle (even another athlete's) could
    # be attached to this slot.
    week = db.query(WeekModel).filter(WeekModel.id == week_id).first()
    if week is None or week.mesocycle_id != mesocycle.id:
        raise WeekNotInMesocycle(week_id)
    _assert_slot_week_not_trained(db, template_exercise, week_id)

    already_planned = (
        db.query(ExercisePrescriptionModel)
        .filter(
            ExercisePrescriptionModel.template_exercise_id == template_exercise_id,
            ExercisePrescriptionModel.week_id == week_id,
        )
        .first()
    )
    if already_planned is not None:
        raise PrescriptionAlreadyExists(already_planned.id)

    set_types_by_name, tempos_by_name = _checked_reference_rows(db, sets)

    prescription = ExercisePrescriptionModel(
        template_exercise_id=template_exercise_id, week_id=week_id, notes=notes
    )
    db.add(prescription)
    db.flush()

    for set_number, s in enumerate(sets, start=1):
        db.add(SetPrescriptionModel(
            exercise_prescription_id=prescription.id,
            set_number=set_number,
            set_type_id=set_types_by_name[s.set_type].id,
            tempo_id=tempos_by_name[s.tempo].id,
            rep_range_min=s.rep_range_min,
            rep_range_max=s.rep_range_max,
            target_weight=s.target_weight,
        ))

    # A plan the athlete saves is theirs (source defaults to athlete), and the
    # weeks after it are rebuilt from it: saving week 1 on a draft previews
    # every later week straight away (§9, 2).
    replan_slots(db, mesocycle.id, [template_exercise_id])
    db.commit()
    db.refresh(prescription)
    return _prescription_to_domain(prescription)


def edit_prescription_notes(
    db: Session, exercise_prescription_id: int, athlete_id: int, notes: str
) -> ExercisePrescription:
    prescription = (
        db.query(ExercisePrescriptionModel)
        .filter(ExercisePrescriptionModel.id == exercise_prescription_id)
        .first()
    )
    if prescription is None or prescription.template_exercise.workout_template.mesocycle.athlete_id != athlete_id:
        raise ExercisePrescriptionNotFound(exercise_prescription_id)

    mesocycle = prescription.template_exercise.workout_template.mesocycle
    _assert_mutable(mesocycle)
    _assert_slot_week_not_trained(db, prescription.template_exercise, prescription.week_id)

    prescription.notes = notes
    db.commit()
    db.refresh(prescription)
    return _prescription_to_domain(prescription)


def remove_prescription(db: Session, exercise_prescription_id: int, athlete_id: int) -> None:
    prescription = (
        db.query(ExercisePrescriptionModel)
        .filter(ExercisePrescriptionModel.id == exercise_prescription_id)
        .first()
    )
    if prescription is None or prescription.template_exercise.workout_template.mesocycle.athlete_id != athlete_id:
        raise ExercisePrescriptionNotFound(exercise_prescription_id)

    mesocycle = prescription.template_exercise.workout_template.mesocycle
    _assert_mutable(mesocycle)
    _assert_slot_week_not_trained(db, prescription.template_exercise, prescription.week_id)

    slot_id = prescription.template_exercise_id
    if prescription.week.week_number == 1:
        # Without week 1 the engine has nothing to build from, so it removes
        # its own weeks for this exercise; weeks the athlete owns stay (§8).
        db.delete(prescription)
    else:
        # Removing a later week's plan hands it back to the engine, like
        # Reset to auto (§8).
        _hand_to_engine(prescription)
    replan_slots(db, mesocycle.id, [slot_id])
    db.commit()


def reset_prescription(
    db: Session, exercise_prescription_id: int, athlete_id: int
) -> ExercisePrescription | None:
    """Reset to auto: hands an exercise-week back to the progression engine,
    which recomputes it and every week after it up to the next one the
    athlete owns (§8). Returns the recomputed week, or None when the engine
    leaves it without a plan (a rest week, or nothing earlier to build
    from)."""
    prescription = (
        db.query(ExercisePrescriptionModel)
        .filter(ExercisePrescriptionModel.id == exercise_prescription_id)
        .first()
    )
    if prescription is None or prescription.template_exercise.workout_template.mesocycle.athlete_id != athlete_id:
        raise ExercisePrescriptionNotFound(exercise_prescription_id)

    mesocycle = prescription.template_exercise.workout_template.mesocycle
    _assert_mutable(mesocycle)
    if prescription.week.week_number == 1:
        raise WeekOneIsTheAthletes(exercise_prescription_id)
    _assert_slot_week_not_trained(db, prescription.template_exercise, prescription.week_id)

    slot_id, week_id = prescription.template_exercise_id, prescription.week_id
    _hand_to_engine(prescription)
    replan_slots(db, mesocycle.id, [slot_id])
    db.commit()

    recomputed = (
        db.query(ExercisePrescriptionModel)
        .filter(
            ExercisePrescriptionModel.template_exercise_id == slot_id,
            ExercisePrescriptionModel.week_id == week_id,
        )
        .first()
    )
    return _prescription_to_domain(recomputed) if recomputed is not None else None


def _take_over(prescription: ExercisePrescriptionModel) -> None:
    """Any change to a week's sets makes the whole exercise-week the
    athlete's, and the engine never changes it again (§8). Notes alone don't."""
    prescription.source = Source.ATHLETE.value
    prescription.reason = None


def _hand_to_engine(prescription: ExercisePrescriptionModel) -> None:
    """Marks a week as the engine's, for the next run to recompute."""
    prescription.source = Source.PROJECTED.value
    prescription.reason = None


def add_set_to_prescription(
    db: Session, exercise_prescription_id: int, athlete_id: int, set_input: SetPrescriptionInput
) -> SetPrescriptionModel:
    prescription = (
        db.query(ExercisePrescriptionModel)
        .filter(ExercisePrescriptionModel.id == exercise_prescription_id)
        .first()
    )
    if prescription is None or prescription.template_exercise.workout_template.mesocycle.athlete_id != athlete_id:
        raise ExercisePrescriptionNotFound(exercise_prescription_id)

    mesocycle = prescription.template_exercise.workout_template.mesocycle
    _assert_mutable(mesocycle)
    _assert_slot_week_not_trained(db, prescription.template_exercise, prescription.week_id)

    next_set_number = len(prescription.sets) + 1
    set_types_by_name, tempos_by_name = _checked_reference_rows(
        db, [set_input], first_number=next_set_number
    )

    new_set = SetPrescriptionModel(
        exercise_prescription_id=exercise_prescription_id,
        set_number=next_set_number,
        set_type_id=set_types_by_name[set_input.set_type].id,
        tempo_id=tempos_by_name[set_input.tempo].id,
        rep_range_min=set_input.rep_range_min,
        rep_range_max=set_input.rep_range_max,
        target_weight=set_input.target_weight,
    )
    db.add(new_set)
    _take_over(prescription)
    replan_slots(db, mesocycle.id, [prescription.template_exercise_id])
    db.commit()
    db.refresh(new_set)
    return new_set


def remove_set_from_prescription(db: Session, set_prescription_id: int, athlete_id: int) -> None:
    set_prescription = (
        db.query(SetPrescriptionModel)
        .filter(SetPrescriptionModel.id == set_prescription_id)
        .first()
    )
    if (
        set_prescription is None
        or set_prescription.exercise_prescription.template_exercise.workout_template.mesocycle.athlete_id
        != athlete_id
    ):
        raise SetPrescriptionNotFound(set_prescription_id)

    prescription = set_prescription.exercise_prescription
    mesocycle = prescription.template_exercise.workout_template.mesocycle
    _assert_mutable(mesocycle)
    _assert_slot_week_not_trained(db, prescription.template_exercise, prescription.week_id)

    exercise_prescription_id = set_prescription.exercise_prescription_id
    db.delete(set_prescription)
    db.flush()

    remaining = (
        db.query(SetPrescriptionModel)
        .filter(SetPrescriptionModel.exercise_prescription_id == exercise_prescription_id)
        .order_by(SetPrescriptionModel.set_number)
        .all()
    )
    for position, sp in enumerate(remaining, start=1):
        sp.set_number = position

    _take_over(prescription)
    replan_slots(db, mesocycle.id, [prescription.template_exercise_id])
    db.commit()


def edit_set_in_prescription(
    db: Session,
    set_prescription_id: int,
    athlete_id: int,
    set_type: str | None = None,
    tempo: str | None = None,
    rep_range_min: int | None = None,
    rep_range_max: int | None = None,
    target_weight: float | None = None,
    clear_target_weight: bool = False,
) -> SetPrescriptionModel:
    """Any argument left as None is unchanged, EXCEPT target_weight —
    since None is a legitimate value there (no recommendation),
    clear_target_weight explicitly opts into clearing it."""
    set_prescription = (
        db.query(SetPrescriptionModel)
        .filter(SetPrescriptionModel.id == set_prescription_id)
        .first()
    )
    if (
        set_prescription is None
        or set_prescription.exercise_prescription.template_exercise.workout_template.mesocycle.athlete_id
        != athlete_id
    ):
        raise SetPrescriptionNotFound(set_prescription_id)

    prescription = set_prescription.exercise_prescription
    mesocycle = prescription.template_exercise.workout_template.mesocycle
    _assert_mutable(mesocycle)
    _assert_slot_week_not_trained(db, prescription.template_exercise, prescription.week_id)

    # The set as it will be, checked as a whole: a new lower rep number has
    # to fit the upper one already stored, and so on.
    edited = SetPrescriptionInput(
        set_type=set_type if set_type is not None else set_prescription.set_type.name,
        tempo=tempo if tempo is not None else set_prescription.tempo.name,
        rep_range_min=rep_range_min if rep_range_min is not None else set_prescription.rep_range_min,
        rep_range_max=rep_range_max if rep_range_max is not None else set_prescription.rep_range_max,
        target_weight=None if clear_target_weight else (
            target_weight if target_weight is not None else set_prescription.target_weight
        ),
    )
    set_types_by_name, tempos_by_name = _checked_reference_rows(
        db, [edited], first_number=set_prescription.set_number
    )
    set_prescription.set_type_id = set_types_by_name[edited.set_type].id
    set_prescription.tempo_id = tempos_by_name[edited.tempo].id
    set_prescription.rep_range_min = edited.rep_range_min
    set_prescription.rep_range_max = edited.rep_range_max
    set_prescription.target_weight = edited.target_weight

    _take_over(prescription)
    replan_slots(db, mesocycle.id, [prescription.template_exercise_id])
    db.commit()
    db.refresh(set_prescription)
    return set_prescription


def replace_sets(
    db: Session,
    exercise_prescription_id: int,
    athlete_id: int,
    sets: list[tuple[int | None, SetPrescriptionInput]],
) -> ExercisePrescription:
    """Saves an exercise-week's sets as one change: exactly the list given,
    in its order. This is what the planning screen's Save does, so an edit is
    never half-saved and the engine runs once.

    Each entry is (set id, values). A set given with its id is updated in
    place, so ids stay stable for the sets a workout logs against. One
    without an id is new, and the week's sets left out are removed; a logged
    set whose planned set is removed shows as an extra set, as when the
    engine drops one. Like any change to a week's sets, this makes the week
    the athlete's (§8), and the engine rebuilds the weeks after it."""
    prescription = (
        db.query(ExercisePrescriptionModel)
        .filter(ExercisePrescriptionModel.id == exercise_prescription_id)
        .first()
    )
    if prescription is None or prescription.template_exercise.workout_template.mesocycle.athlete_id != athlete_id:
        raise ExercisePrescriptionNotFound(exercise_prescription_id)

    mesocycle = prescription.template_exercise.workout_template.mesocycle
    _assert_mutable(mesocycle)
    _assert_slot_week_not_trained(db, prescription.template_exercise, prescription.week_id)

    if not sets:
        raise InvalidSets("A week's plan needs at least one set.")
    set_types_by_name, tempos_by_name = _checked_reference_rows(db, [s for _, s in sets])
    existing = {row.id: row for row in prescription.sets}
    given_ids = [set_id for set_id, _ in sets if set_id is not None]
    if len(given_ids) != len(set(given_ids)) or any(i not in existing for i in given_ids):
        raise SetNotInPlan(exercise_prescription_id)

    for row in list(prescription.sets):
        if row.id not in given_ids:
            prescription.sets.remove(row)
    db.flush()
    # Set numbers are unique within a week, so the kept sets pass through
    # negative numbers first: then no update can collide, whatever order the
    # database applies them in.
    for row in prescription.sets:
        row.set_number = -row.set_number
    db.flush()

    for number, (set_id, values) in enumerate(sets, start=1):
        row = existing[set_id] if set_id is not None else SetPrescriptionModel()
        row.set_number = number
        row.set_type_id = set_types_by_name[values.set_type].id
        row.tempo_id = tempos_by_name[values.tempo].id
        row.rep_range_min = values.rep_range_min
        row.rep_range_max = values.rep_range_max
        row.target_weight = values.target_weight
        if set_id is None:
            prescription.sets.append(row)

    _take_over(prescription)
    replan_slots(db, mesocycle.id, [prescription.template_exercise_id])
    db.commit()
    db.refresh(prescription)
    return _prescription_to_domain(prescription)


def _prescription_to_domain(
    row: ExercisePrescriptionModel, trained: bool = False
) -> ExercisePrescription:
    target_rpe = row.week.target_rpe
    return ExercisePrescription(
        id=row.id,
        template_exercise_id=row.template_exercise_id,
        week_id=row.week_id,
        notes=row.notes,
        source=row.source,
        reason=row.reason,
        trained=trained,
        sets=[
            SetPrescription(
                id=s.id,
                set_number=s.set_number,
                set_type=s.set_type.name,
                tempo=s.tempo.name,
                rep_range_min=s.rep_range_min,
                rep_range_max=s.rep_range_max,
                target_rpe=target_rpe,
                target_weight=s.target_weight,
            )
            for s in row.sets
        ],
    )


def get_week_prescriptions(db: Session, week_id: int, athlete_id: int) -> list[ExercisePrescription]:
    week = db.query(WeekModel).filter(WeekModel.id == week_id).first()
    if week is None or week.mesocycle.athlete_id != athlete_id:
        return []

    rows = (
        db.query(ExercisePrescriptionModel)
        .options(
            selectinload(ExercisePrescriptionModel.week),
            selectinload(ExercisePrescriptionModel.template_exercise),
            selectinload(ExercisePrescriptionModel.sets)
            .selectinload(SetPrescriptionModel.set_type),
            selectinload(ExercisePrescriptionModel.sets)
            .selectinload(SetPrescriptionModel.tempo),
        )
        .filter(ExercisePrescriptionModel.week_id == week_id)
        .all()
    )
    # The training days whose workout for this week is completed: their
    # exercises' plans for it are locked (_assert_slot_week_not_trained).
    trained_days = {
        workout_template_id
        for (workout_template_id,) in db.query(WorkoutSessionModel.workout_template_id).filter(
            WorkoutSessionModel.week_id == week_id,
            WorkoutSessionModel.status == "completed",
        )
    }
    return [
        _prescription_to_domain(
            row, trained=row.template_exercise.workout_template_id in trained_days
        )
        for row in rows
    ]
