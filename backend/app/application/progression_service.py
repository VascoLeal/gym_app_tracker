"""
Runs the progression engine (app/domain/progression.py) against the database.
For each exercise slot it loads the weeks, the completed workouts and the
athlete's gym weights for the exercise's equipment, runs the walk, and writes
the weeks the engine owns (docs/progression-engine.md §9).

Every change that can move a plan calls replan_slots(), or one of the
functions built on it, before its own commit. The change and the new plan are
saved together or not at all: if the engine fails while a workout is being
completed, the workout stays in progress.

Weeks are updated in place, so the ids of their sets don't change; a strength
test week deletes only the sets it drops. Only what changed is written, so a
rerun on unchanged inputs writes nothing.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.orm import Session, selectinload

from app.domain.loading import Ladder, Tier, athlete_ladder
from app.domain.mesocycle import MesocycleStatus
from app.domain.progression import (
    EngineWeek,
    FinalWeek,
    LoggedSet,
    PlannedSet,
    Plan,
    Source,
    WeekState,
    Workout,
    walk,
)
from app.infrastructure.exercise_models import ExerciseModel, SetTypeModel, TempoModel
from app.infrastructure.gym_weight_models import GymWeightTierModel
from app.infrastructure.mesocycle_models import (
    ExercisePrescriptionModel,
    MesocycleModel,
    SetPrescriptionModel,
    TemplateExerciseModel,
    WeekModel,
    WorkoutTemplateModel,
)
from app.infrastructure.session_models import (
    PerformedExerciseModel,
    SetPerformanceModel,
    WorkoutSessionModel,
)

# The engine plans drafts and the active mesocycle. Finished ones are history.
_PLANNED_STATUSES = (MesocycleStatus.DRAFT.value, MesocycleStatus.ACTIVE.value)

# The previous version's engine saved its weeks as the athlete's, with its
# explanation in notes starting with this. Migration e5c9a1f3b7d2 handed those
# rows to this engine; replan_all() hands over any that version writes later.
OLD_ENGINE_PREFIX = "Auto-progressed:"


@dataclass(frozen=True)
class ReplanResult:
    mesocycles: int
    weeks_changed: int
    handed_over: int


def replan_slots(db: Session, mesocycle_id: int, slot_ids: Iterable[int] | None = None) -> int:
    """Reruns the walk for some exercise slots of one mesocycle (all of them
    when slot_ids is None) and writes the weeks that changed. Returns how many
    exercise-weeks changed. Flushes but doesn't commit: the caller commits the
    change that triggered this together with the new plan."""
    # The triggering change has to reach the database before the engine reads
    # it back, and nothing read before it may be stale.
    db.flush()
    db.expire_all()

    mesocycle = (
        db.query(MesocycleModel)
        .options(selectinload(MesocycleModel.final_week_strategy))
        .filter(MesocycleModel.id == mesocycle_id)
        .one()
    )
    weeks = (
        db.query(WeekModel)
        .filter(WeekModel.mesocycle_id == mesocycle_id)
        .order_by(WeekModel.week_number)
        .all()
    )
    query = (
        db.query(TemplateExerciseModel)
        .join(WorkoutTemplateModel, TemplateExerciseModel.workout_template_id == WorkoutTemplateModel.id)
        .options(selectinload(TemplateExerciseModel.exercise).selectinload(ExerciseModel.equipment))
        .filter(WorkoutTemplateModel.mesocycle_id == mesocycle_id)
    )
    if slot_ids is not None:
        query = query.filter(TemplateExerciseModel.id.in_(list(slot_ids)))
    slots = query.order_by(TemplateExerciseModel.id).all()
    if not slots or not weeks:
        return 0

    rows = _prescriptions(db, slots)
    trained = _trained_workouts(db, mesocycle_id, slots)
    ladders = _ladders(db, mesocycle.athlete_id, slots)
    ids = _ReferenceIds(db)
    final_week = FinalWeek(mesocycle.final_week_strategy.name)
    weeks_by_number = {week.week_number: week for week in weeks}

    changed = 0
    for slot in slots:
        states = [_week_state(slot, week, rows.get((slot.id, week.id)), trained) for week in weeks]
        for result in walk(states, final_week, ladders[slot.exercise.equipment_id]):
            week = weeks_by_number[result.number]
            changed += _write(db, slot, week, rows.get((slot.id, week.id)), result, ids)
    db.flush()
    return changed


def replan_equipment(db: Session, athlete_id: int, equipment_id: int) -> int:
    """After an athlete changes their gym's weights for a type of equipment:
    every exercise using it, in their drafts and active mesocycle (§9, 5)."""
    return _replan_pairs(
        db,
        _planned_slots(db)
        .filter(MesocycleModel.athlete_id == athlete_id, ExerciseModel.equipment_id == equipment_id)
        .all(),
    )


def replan_exercise(db: Session, exercise_id: int) -> int:
    """After a library exercise changes equipment, which changes its ladder:
    every slot using it, in any athlete's drafts and active mesocycle."""
    return _replan_pairs(
        db, _planned_slots(db).filter(TemplateExerciseModel.exercise_id == exercise_id).all()
    )


def replan_all(db: Session) -> ReplanResult:
    """Reruns the walk for every draft and active mesocycle, and commits.
    Run on every deploy (app/replan.py), so a new version's rules reach every
    week the engine owns; it writes only what changed.

    It first takes over weeks the previous version's engine wrote after the
    migration converted the rest. That version keeps serving while a deploy
    builds, and keeps running if the deploy fails, so workouts completed then
    would otherwise leave weeks the engine never touches."""
    handed_over = (
        db.query(ExercisePrescriptionModel)
        .filter(
            ExercisePrescriptionModel.source == Source.ATHLETE.value,
            ExercisePrescriptionModel.notes.startswith(OLD_ENGINE_PREFIX, autoescape=True),
        )
        # In SQL every value on the right is the row's old one, so reason gets
        # the notes from before they're cleared.
        .update(
            {
                ExercisePrescriptionModel.source: Source.ADJUSTED.value,
                ExercisePrescriptionModel.reason: ExercisePrescriptionModel.notes,
                ExercisePrescriptionModel.notes: "",
            },
            synchronize_session=False,
        )
    )
    mesocycle_ids = [
        m.id
        for m in db.query(MesocycleModel)
        .filter(MesocycleModel.status.in_(_PLANNED_STATUSES))
        .order_by(MesocycleModel.id)
    ]
    changed = sum(replan_slots(db, mesocycle_id) for mesocycle_id in mesocycle_ids)
    db.commit()
    return ReplanResult(
        mesocycles=len(mesocycle_ids), weeks_changed=changed, handed_over=handed_over
    )


# --- Loading ---


def _planned_slots(db: Session):
    """(slot id, mesocycle id) for every slot in a draft or active mesocycle."""
    return (
        db.query(TemplateExerciseModel.id, WorkoutTemplateModel.mesocycle_id)
        .join(WorkoutTemplateModel, TemplateExerciseModel.workout_template_id == WorkoutTemplateModel.id)
        .join(MesocycleModel, WorkoutTemplateModel.mesocycle_id == MesocycleModel.id)
        .join(ExerciseModel, TemplateExerciseModel.exercise_id == ExerciseModel.id)
        .filter(MesocycleModel.status.in_(_PLANNED_STATUSES))
    )


def _replan_pairs(db: Session, pairs: list[tuple[int, int]]) -> int:
    slots_by_mesocycle: dict[int, list[int]] = {}
    for slot_id, mesocycle_id in pairs:
        slots_by_mesocycle.setdefault(mesocycle_id, []).append(slot_id)
    return sum(
        replan_slots(db, mesocycle_id, slot_ids)
        for mesocycle_id, slot_ids in sorted(slots_by_mesocycle.items())
    )


def _prescriptions(
    db: Session, slots: list[TemplateExerciseModel]
) -> dict[tuple[int, int], ExercisePrescriptionModel]:
    rows = (
        db.query(ExercisePrescriptionModel)
        .options(
            selectinload(ExercisePrescriptionModel.sets).selectinload(SetPrescriptionModel.set_type),
            selectinload(ExercisePrescriptionModel.sets).selectinload(SetPrescriptionModel.tempo),
        )
        .filter(ExercisePrescriptionModel.template_exercise_id.in_([s.id for s in slots]))
        .all()
    )
    return {(row.template_exercise_id, row.week_id): row for row in rows}


@dataclass
class _Trained:
    """The weeks each training day is completed for, and what was logged in
    them for each exercise slot."""

    weeks_by_day: dict[int, set[int]]  # workout_template_id -> week ids
    performed: dict[tuple[int, int], PerformedExerciseModel]  # (slot id, week id) -> workout

    def is_trained(self, slot: TemplateExerciseModel, week: WeekModel) -> bool:
        return week.id in self.weeks_by_day.get(slot.workout_template_id, set())


def _trained_workouts(db: Session, mesocycle_id: int, slots: list[TemplateExerciseModel]) -> _Trained:
    sessions = (
        db.query(WorkoutSessionModel)
        .filter(
            WorkoutSessionModel.mesocycle_id == mesocycle_id,
            WorkoutSessionModel.status == "completed",
        )
        .order_by(WorkoutSessionModel.id)
        .all()
    )
    weeks_by_day: dict[int, set[int]] = {}
    week_of_session: dict[int, int] = {}
    for session in sessions:
        weeks_by_day.setdefault(session.workout_template_id, set()).add(session.week_id)
        week_of_session[session.id] = session.week_id

    performed: dict[tuple[int, int], PerformedExerciseModel] = {}
    if sessions:
        rows = (
            db.query(PerformedExerciseModel)
            .options(
                selectinload(PerformedExerciseModel.sets),
                selectinload(PerformedExerciseModel.exercise),
            )
            .filter(
                PerformedExerciseModel.workout_session_id.in_(list(week_of_session)),
                PerformedExerciseModel.template_exercise_id.in_([s.id for s in slots]),
            )
            .order_by(PerformedExerciseModel.id)
            .all()
        )
        for pe in rows:  # the latest session wins, should there ever be two
            performed[(pe.template_exercise_id, week_of_session[pe.workout_session_id])] = pe
    return _Trained(weeks_by_day, performed)


def _ladders(db: Session, athlete_id: int, slots: list[TemplateExerciseModel]) -> dict[int, Ladder]:
    """The athlete's ladder for each equipment type these slots use."""
    equipment = {slot.exercise.equipment_id: slot.exercise.equipment.name for slot in slots}
    tiers: dict[int, list[Tier]] = {equipment_id: [] for equipment_id in equipment}
    for row in db.query(GymWeightTierModel).filter(
        GymWeightTierModel.athlete_id == athlete_id,
        GymWeightTierModel.equipment_id.in_(list(equipment)),
    ):
        tiers[row.equipment_id].append(Tier(row.from_weight, row.step))
    return {
        equipment_id: athlete_ladder(name, tiers[equipment_id])
        for equipment_id, name in equipment.items()
    }


def _week_state(
    slot: TemplateExerciseModel,
    week: WeekModel,
    row: ExercisePrescriptionModel | None,
    trained: _Trained,
) -> WeekState:
    is_trained = trained.is_trained(slot, week)
    if row is None:
        # Nothing planned. The engine may fill the week, unless it's trained.
        return WeekState(week.week_number, week.target_rpe, None, Source.PROJECTED, is_trained)

    sets = sorted(row.sets, key=lambda s: s.set_number)
    workout = None
    if is_trained:
        workout = _workout(slot, sets, trained.performed.get((slot.id, week.id)))
    return WeekState(
        week.week_number, week.target_rpe, _plan(sets), Source(row.source), is_trained, workout
    )


def _plan(sets: list[SetPrescriptionModel]) -> Plan:
    return tuple(
        PlannedSet(s.set_type.name, s.tempo.name, s.rep_range_min, s.rep_range_max, _decimal(s.target_weight))
        for s in sets
    )


def _workout(
    slot: TemplateExerciseModel,
    sets: list[SetPrescriptionModel],
    performed: PerformedExerciseModel | None,
) -> Workout:
    """Pairs each planned set with what was logged against it, by the planned
    set's id, never by position. Sets logged with no planned set behind them
    are extra, and the engine ignores them (§6)."""
    if performed is None:
        return Workout(tuple(None for _ in sets))
    by_planned_set: dict[int, SetPerformanceModel] = {}
    for logged in performed.sets:
        if logged.set_prescription_id is not None:
            by_planned_set.setdefault(logged.set_prescription_id, logged)
    swapped_for = performed.exercise.name if performed.exercise_id != slot.exercise_id else None
    return Workout(
        tuple(_logged_set(by_planned_set.get(s.id)) for s in sets),
        swapped_for,
    )


def _logged_set(logged: SetPerformanceModel | None) -> LoggedSet | None:
    if logged is None:
        return None
    return LoggedSet(logged.actual_reps, logged.actual_rpe, _decimal(logged.actual_weight))


# --- Writing ---


class _ReferenceIds:
    """Set type and tempo ids by name, looked up once per run."""

    def __init__(self, db: Session):
        self.set_types = {row.name: row.id for row in db.query(SetTypeModel)}
        self.tempos = {row.name: row.id for row in db.query(TempoModel)}


def _write(
    db: Session,
    slot: TemplateExerciseModel,
    week: WeekModel,
    row: ExercisePrescriptionModel | None,
    result: EngineWeek,
    ids: _ReferenceIds,
) -> int:
    """Stores one week the engine owns. Returns 1 if anything changed."""
    if result.plan is None:
        if row is None:
            return 0
        db.delete(row)
        return 1

    if row is None:
        row = ExercisePrescriptionModel(
            template_exercise_id=slot.id,
            week_id=week.id,
            notes="",
            source=result.source.value,
            reason=result.reason,
        )
        row.sets = [_new_set(number, planned, ids) for number, planned in enumerate(result.plan, start=1)]
        db.add(row)
        return 1

    changed = False
    if row.source != result.source.value or row.reason != result.reason:
        row.source, row.reason = result.source.value, result.reason
        changed = True

    existing = sorted(row.sets, key=lambda s: s.set_number)
    kept = _kept_rows(existing, result)
    if len(kept) < len(existing):
        for surplus in [s for s in existing if s not in kept]:
            row.sets.remove(surplus)
        db.flush()  # the deletes go first, so the renumbering below can't collide
        _renumber(db, kept)
        changed = True

    for set_row, planned in zip(kept, result.plan):
        changed |= _update_set(set_row, planned, ids)
    for number, planned in enumerate(result.plan[len(kept):], start=len(kept) + 1):
        row.sets.append(_new_set(number, planned, ids))
        changed = True
    return int(changed)


def _kept_rows(existing: list[SetPrescriptionModel], result: EngineWeek) -> list[SetPrescriptionModel]:
    """Which stored sets the new plan's sets are written into. Normally the
    first ones, in order. When the plan drops sets and the stored week still
    lines up with the week it was built from (a strength test replacing a
    full copy of week L), the rows of the sets it keeps."""
    count = len(result.plan or ())
    if count >= len(existing):
        return existing
    origins = result.origins
    if len(origins) == count and all(origin < len(existing) for origin in origins):
        return [existing[origin] for origin in origins]
    return existing[:count]


def _renumber(db: Session, kept: list[SetPrescriptionModel]) -> None:
    """Numbers the kept sets 1, 2, 3 … in order. Set numbers are unique per
    plan, so they pass through negative values first rather than relying on
    the order the database applies the updates in."""
    if [s.set_number for s in kept] == list(range(1, len(kept) + 1)):
        return
    for s in kept:
        s.set_number = -s.set_number
    db.flush()
    for number, s in enumerate(kept, start=1):
        s.set_number = number


def _update_set(row: SetPrescriptionModel, planned: PlannedSet, ids: _ReferenceIds) -> bool:
    values = {
        "set_type_id": ids.set_types[planned.set_type],
        "tempo_id": ids.tempos[planned.tempo],
        "rep_range_min": planned.rep_range_min,
        "rep_range_max": planned.rep_range_max,
        "target_weight": _float(planned.target_weight),
    }
    changed = False
    for name, value in values.items():
        if getattr(row, name) != value:
            setattr(row, name, value)
            changed = True
    return changed


def _new_set(number: int, planned: PlannedSet, ids: _ReferenceIds) -> SetPrescriptionModel:
    return SetPrescriptionModel(
        set_number=number,
        set_type_id=ids.set_types[planned.set_type],
        tempo_id=ids.tempos[planned.tempo],
        rep_range_min=planned.rep_range_min,
        rep_range_max=planned.rep_range_max,
        target_weight=_float(planned.target_weight),
    )


def _decimal(value: float | None) -> Decimal | None:
    """Weights are stored as floats; the engine works in exact decimals. str()
    gives the shortest form that reads back as the same float, so 102.5
    becomes Decimal("102.5"), not its binary approximation."""
    return None if value is None else Decimal(str(value))


def _float(value: Decimal | None) -> float | None:
    return None if value is None else float(value)
