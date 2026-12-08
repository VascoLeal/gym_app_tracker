from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from app.application.mesocycle_service import (
    MesocycleNotFound,
    current_position,
    get_mesocycle,
    total_required_sessions,
)
from app.application.progression_service import replan_slots
from app.domain.performance import logged_set_problem
from app.infrastructure.mesocycle_models import (
    ExercisePrescriptionModel,
    MesocycleModel,
    SetPrescriptionModel,
    TemplateExerciseModel,
)
from app.infrastructure.session_models import (
    PerformedExerciseModel,
    SetPerformanceModel,
    WorkoutSessionModel,
)


class MesocycleNotActive(Exception):
    pass


class MesocycleAlreadyComplete(Exception):
    pass


class SessionAlreadyInProgress(Exception):
    """args[0] is the training day of the workout in progress, so the
    refusal can say which one it is."""
    pass


class SessionNotFound(Exception):
    """Also raised for a real session/performed-exercise owned by a
    different athlete — see mesocycle_service's equivalent docstring;
    same "indistinguishable from doesn't exist" reasoning applies here."""
    pass


class InvalidSessionState(Exception):
    pass


class SetPrescriptionMismatch(Exception):
    """Raised when a logged set's set_prescription_id doesn't belong to
    this performed exercise's own template slot + week — e.g. a
    prescription from a different exercise, a different week, or another
    athlete's mesocycle entirely. Prevents an athlete's own performance
    record from being linked to a prescription that isn't actually theirs
    for this slot, even though a wrong-slot id and a cross-athlete id look
    identical from here (both are just "not a valid prescription for this
    performed exercise")."""
    pass


class SetAlreadyLogged(Exception):
    """Each prescribed set is performed once per session. Rejecting a second
    log protects against a double tap now, and against a retried request
    once offline sync arrives."""
    pass


class LoggedSetNotFound(Exception):
    """Also raised for a logged set in another athlete's workout, as with
    SessionNotFound."""
    pass


class SetsLocked(Exception):
    """This workout's sets can't change any more. The message says why, in
    words for the athlete."""
    pass


class InvalidLoggedSet(Exception):
    """A logged value is out of range. The message says which, in words for
    the athlete."""
    pass


def _assert_sets_can_change(workout_session: WorkoutSessionModel) -> None:
    """A workout's sets can be logged, corrected and removed while it's in
    progress, and after it's completed while its mesocycle is still active
    (decided 2026-12-08, reversing M1's "completed workouts are final"). The
    engine builds every week from history, so rerunning it after a correction
    gives what it would have given had the right numbers been logged first.
    An abandoned workout, and every workout of a mesocycle that has ended,
    stay as they are."""
    if workout_session.status == "abandoned":
        raise SetsLocked("This workout was abandoned, so its sets can't be changed.")
    if workout_session.mesocycle.status != "active":
        raise SetsLocked("This mesocycle has ended, so its workouts can't be changed.")


def _replan_if_completed(db: Session, performed_exercise: PerformedExerciseModel) -> None:
    """A completed workout has already fed the engine, so a change to it
    reruns the engine for that exercise, in the same transaction. One still
    in progress hasn't: the engine reads it when it's completed."""
    workout_session = performed_exercise.workout_session
    if workout_session.status == "completed" and performed_exercise.template_exercise_id is not None:
        replan_slots(db, workout_session.mesocycle_id, [performed_exercise.template_exercise_id])


def _owned_logged_set(db: Session, set_performance_id: int, athlete_id: int) -> SetPerformanceModel:
    logged = db.query(SetPerformanceModel).filter(SetPerformanceModel.id == set_performance_id).first()
    if logged is None or logged.performed_exercise.workout_session.mesocycle.athlete_id != athlete_id:
        raise LoggedSetNotFound(set_performance_id)
    return logged


def start_session(db: Session, mesocycle_id: int, athlete_id: int) -> WorkoutSessionModel:
    """Starts a session for whatever current_position() says is next —
    the caller doesn't get to pick, per the fixed-rotation decision."""
    mesocycle = get_mesocycle(db, mesocycle_id, athlete_id)
    if mesocycle is None:
        raise MesocycleNotFound(mesocycle_id)
    if mesocycle.status != "active":
        raise MesocycleNotActive(mesocycle_id)

    existing = (
        db.query(WorkoutSessionModel)
        .filter(
            WorkoutSessionModel.mesocycle_id == mesocycle_id,
            WorkoutSessionModel.status == "in_progress",
        )
        .first()
    )
    if existing is not None:
        raise SessionAlreadyInProgress(existing.workout_template.name)

    week_number, next_template = current_position(mesocycle)
    if next_template is None:
        raise MesocycleAlreadyComplete(mesocycle_id)

    week = next(w for w in mesocycle.weeks if w.week_number == week_number)

    workout_session = WorkoutSessionModel(
        mesocycle_id=mesocycle_id,
        week_id=week.id,
        workout_template_id=next_template.id,
        status="in_progress",
    )
    db.add(workout_session)
    db.flush()

    for template_exercise in next_template.exercises:
        db.add(PerformedExerciseModel(
            workout_session_id=workout_session.id,
            template_exercise_id=template_exercise.id,
            exercise_id=template_exercise.exercise_id,
            order_performed=template_exercise.order_in_workout,
        ))

    db.commit()
    db.refresh(workout_session)
    return workout_session


def log_set(
    db: Session,
    performed_exercise_id: int,
    athlete_id: int,
    set_prescription_id: int | None = None,
    actual_weight: float | None = None,
    actual_reps: float | None = None,
    actual_rpe: float | None = None,
    notes: str | None = None,
) -> SetPerformanceModel:
    performed_exercise = (
        db.query(PerformedExerciseModel)
        .filter(PerformedExerciseModel.id == performed_exercise_id)
        .first()
    )
    if performed_exercise is None or performed_exercise.workout_session.mesocycle.athlete_id != athlete_id:
        raise SessionNotFound(performed_exercise_id)

    # Into a completed workout too, for a set forgotten before Complete.
    _assert_sets_can_change(performed_exercise.workout_session)
    problem = logged_set_problem(actual_weight, actual_reps, actual_rpe)
    if problem is not None:
        raise InvalidLoggedSet(problem)

    if set_prescription_id is not None:
        prescription_set = (
            db.query(SetPrescriptionModel)
            .filter(SetPrescriptionModel.id == set_prescription_id)
            .first()
        )
        belongs_to_this_slot = (
            prescription_set is not None
            and performed_exercise.template_exercise_id is not None
            and prescription_set.exercise_prescription.template_exercise_id
            == performed_exercise.template_exercise_id
            and prescription_set.exercise_prescription.week_id
            == performed_exercise.workout_session.week_id
        )
        if not belongs_to_this_slot:
            raise SetPrescriptionMismatch(set_prescription_id)

        already_logged = (
            db.query(SetPerformanceModel)
            .filter(
                SetPerformanceModel.performed_exercise_id == performed_exercise_id,
                SetPerformanceModel.set_prescription_id == set_prescription_id,
            )
            .first()
        )
        if already_logged is not None:
            raise SetAlreadyLogged(set_prescription_id)

    # The order sets were logged in. One past the highest rather than one past
    # the count, so a number freed by removing a set is never handed out twice.
    highest = (
        db.query(func.max(SetPerformanceModel.set_number))
        .filter(SetPerformanceModel.performed_exercise_id == performed_exercise_id)
        .scalar()
    )

    set_performance = SetPerformanceModel(
        performed_exercise_id=performed_exercise_id,
        set_prescription_id=set_prescription_id,
        set_number=(highest or 0) + 1,
        actual_weight=actual_weight,
        actual_reps=actual_reps,
        actual_rpe=actual_rpe,
        notes=notes,
    )
    db.add(set_performance)
    _replan_if_completed(db, performed_exercise)
    db.commit()
    db.refresh(set_performance)
    return set_performance


def correct_logged_set(
    db: Session,
    set_performance_id: int,
    athlete_id: int,
    actual_weight: float | None,
    actual_reps: float | None,
    actual_rpe: float | None,
    notes: str | None,
) -> SetPerformanceModel:
    """Replaces every value of one logged set, as the form shows them all. It
    stays paired with the same planned set, so the comparison with the plan
    still holds."""
    logged = _owned_logged_set(db, set_performance_id, athlete_id)
    _assert_sets_can_change(logged.performed_exercise.workout_session)
    problem = logged_set_problem(actual_weight, actual_reps, actual_rpe)
    if problem is not None:
        raise InvalidLoggedSet(problem)

    logged.actual_weight = actual_weight
    logged.actual_reps = actual_reps
    logged.actual_rpe = actual_rpe
    logged.notes = notes
    _replan_if_completed(db, logged.performed_exercise)
    db.commit()
    db.refresh(logged)
    return logged


def remove_logged_set(db: Session, set_performance_id: int, athlete_id: int) -> None:
    """Unlogs one set: its planned set can then be logged again. In a
    completed workout the engine then reads it as not logged, which holds a
    working set's exercise at its weights (docs/progression-engine.md §6,
    rule 2)."""
    logged = _owned_logged_set(db, set_performance_id, athlete_id)
    performed_exercise = logged.performed_exercise
    _assert_sets_can_change(performed_exercise.workout_session)

    db.delete(logged)
    _replan_if_completed(db, performed_exercise)
    db.commit()


def complete_session(db: Session, session_id: int, athlete_id: int) -> WorkoutSessionModel:
    workout_session = (
        db.query(WorkoutSessionModel)
        .filter(WorkoutSessionModel.id == session_id)
        .first()
    )
    if workout_session is None or workout_session.mesocycle.athlete_id != athlete_id:
        raise SessionNotFound(session_id)
    if workout_session.status != "in_progress":
        raise InvalidSessionState(workout_session.status)

    workout_session.status = "completed"
    workout_session.completed_at = datetime.now(timezone.utc)

    mesocycle = (
        db.query(MesocycleModel)
        .filter(MesocycleModel.id == workout_session.mesocycle_id)
        .first()
    )
    mesocycle.sessions_completed += 1

    # Auto-complete: the mesocycle finishes the instant its required
    # sessions are done — no explicit "finish mesocycle" confirmation,
    # consistent with everything else here being session-driven rather
    # than requiring a manual step. A "rest" deload week needs zero
    # sessions, so this can trigger right after the last normal week.
    full_mesocycle = get_mesocycle(db, mesocycle.id, athlete_id)
    if mesocycle.sessions_completed >= total_required_sessions(full_mesocycle):
        mesocycle.status = "completed"

    # The progression engine answers this workout for this day's exercises,
    # in the same transaction: if it fails, nothing above is saved either and
    # the workout stays in progress, rather than counting without a next week
    # (docs/progression-engine.md §9, 1).
    day_slot_ids = [
        slot_id
        for (slot_id,) in db.query(TemplateExerciseModel.id).filter(
            TemplateExerciseModel.workout_template_id == workout_session.workout_template_id
        )
    ]
    replan_slots(db, workout_session.mesocycle_id, day_slot_ids)

    db.commit()
    db.refresh(workout_session)
    return workout_session


def abandon_session(db: Session, session_id: int, athlete_id: int) -> WorkoutSessionModel:
    """Does NOT touch sessions_completed — an abandoned session can be
    picked back up later without having consumed its rotation slot."""
    workout_session = (
        db.query(WorkoutSessionModel)
        .filter(WorkoutSessionModel.id == session_id)
        .first()
    )
    if workout_session is None or workout_session.mesocycle.athlete_id != athlete_id:
        raise SessionNotFound(session_id)
    if workout_session.status != "in_progress":
        raise InvalidSessionState(workout_session.status)

    workout_session.status = "abandoned"
    db.commit()
    db.refresh(workout_session)
    return workout_session


def get_session(db: Session, session_id: int, athlete_id: int) -> WorkoutSessionModel | None:
    session = (
        db.query(WorkoutSessionModel)
        .options(
            selectinload(WorkoutSessionModel.week),
            selectinload(WorkoutSessionModel.performed_exercises)
            .selectinload(PerformedExerciseModel.exercise),
            selectinload(WorkoutSessionModel.performed_exercises)
            .selectinload(PerformedExerciseModel.sets),
        )
        .filter(WorkoutSessionModel.id == session_id)
        .first()
    )
    if session is None or session.mesocycle.athlete_id != athlete_id:
        return None
    return session


def list_mesocycle_sessions(
    db: Session, mesocycle_id: int, athlete_id: int
) -> list[WorkoutSessionModel]:
    """Every session of one mesocycle, oldest first, whatever its status.
    Raises MesocycleNotFound for someone else's mesocycle, same as
    everywhere else."""
    if get_mesocycle(db, mesocycle_id, athlete_id) is None:
        raise MesocycleNotFound(mesocycle_id)
    return (
        db.query(WorkoutSessionModel)
        .options(
            selectinload(WorkoutSessionModel.week),
            selectinload(WorkoutSessionModel.workout_template),
            selectinload(WorkoutSessionModel.performed_exercises)
            .selectinload(PerformedExerciseModel.sets),
        )
        .filter(WorkoutSessionModel.mesocycle_id == mesocycle_id)
        .order_by(WorkoutSessionModel.id)
        .all()
    )


def get_prescription_for(
    db: Session, template_exercise_id: int, week_id: int
) -> ExercisePrescriptionModel | None:
    """Looks up the plan for a given slot+week, so the API layer can show
    prescribed sets alongside performed sets — the actual expected-vs-actual
    comparison. No separate ownership check here: every caller only
    reaches this after get_session has already verified the session (and
    therefore this slot+week) belongs to the current athlete."""
    return (
        db.query(ExercisePrescriptionModel)
        .options(
            selectinload(ExercisePrescriptionModel.week),
            selectinload(ExercisePrescriptionModel.sets)
            .selectinload(SetPrescriptionModel.set_type),
            selectinload(ExercisePrescriptionModel.sets)
            .selectinload(SetPrescriptionModel.tempo),
        )
        .filter(
            ExercisePrescriptionModel.template_exercise_id == template_exercise_id,
            ExercisePrescriptionModel.week_id == week_id,
        )
        .first()
    )
