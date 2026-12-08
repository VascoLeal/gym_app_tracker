from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_athlete
from app.api.schemas import (
    CorrectLoggedSetRequest,
    LogSetRequest,
    PerformedExerciseResponse,
    PrescribedSetResponse,
    SetPerformanceResponse,
    WorkoutSessionResponse,
    WorkoutSessionSummaryResponse,
)
from app.application.session_service import (
    InvalidLoggedSet,
    InvalidSessionState,
    LoggedSetNotFound,
    MesocycleAlreadyComplete,
    MesocycleNotActive,
    SessionAlreadyInProgress,
    SessionNotFound,
    SetAlreadyLogged,
    SetPrescriptionMismatch,
    SetsLocked,
    abandon_session,
    complete_session,
    correct_logged_set,
    get_prescription_for,
    get_session,
    list_mesocycle_sessions,
    log_set,
    remove_logged_set,
    start_session,
)
from app.application.mesocycle_service import MesocycleNotFound, day_number
from app.domain.set_types import is_warmup
from app.infrastructure.database import get_db
from app.infrastructure.models import AthleteModel
from app.infrastructure.session_models import SetPerformanceModel, WorkoutSessionModel

router = APIRouter(tags=["sessions"])


def _not_in_progress_detail(status_name: str) -> str:
    """Completing or closing a workout that's no longer in progress: usually
    a second tap, or a screen that's out of date. In the app's words, with
    no internal status names (N2, B2)."""
    if status_name == "completed":
        return "This workout is already completed."
    return "This workout has been closed."


def _logged_set_response(s: SetPerformanceModel) -> SetPerformanceResponse:
    return SetPerformanceResponse(
        id=s.id, set_prescription_id=s.set_prescription_id, set_number=s.set_number,
        actual_weight=s.actual_weight, actual_reps=s.actual_reps, actual_rpe=s.actual_rpe,
        notes=s.notes,
    )


def _session_to_response(db: Session, ws: WorkoutSessionModel) -> WorkoutSessionResponse:
    performed_exercises = []
    for pe in ws.performed_exercises:
        prescribed_sets: list[PrescribedSetResponse] = []
        prescription = None
        if pe.template_exercise_id is not None:
            prescription = get_prescription_for(db, pe.template_exercise_id, ws.week_id)
            if prescription is not None:
                week_target_rpe = prescription.week.target_rpe
                prescribed_sets = [
                    PrescribedSetResponse(
                        id=s.id, set_number=s.set_number, set_type=s.set_type.name,
                        tempo=s.tempo.name, rep_range_min=s.rep_range_min,
                        rep_range_max=s.rep_range_max,
                        target_rpe=None if is_warmup(s.set_type.name) else week_target_rpe,
                        target_weight=s.target_weight,
                    )
                    for s in prescription.sets
                ]

        performed_exercises.append(PerformedExerciseResponse(
            id=pe.id,
            template_exercise_id=pe.template_exercise_id,
            exercise_id=pe.exercise_id,
            exercise_name=pe.exercise.name,
            order_performed=pe.order_performed,
            plan_source=prescription.source if prescription is not None else None,
            plan_reason=prescription.reason if prescription is not None else None,
            prescribed_sets=prescribed_sets,
            performed_sets=[_logged_set_response(s) for s in pe.sets],
        ))

    return WorkoutSessionResponse(
        id=ws.id, mesocycle_id=ws.mesocycle_id, week_id=ws.week_id,
        week_number=ws.week.week_number,
        workout_template_id=ws.workout_template_id,
        workout_template_name=ws.workout_template.name,
        day_number=day_number(ws.mesocycle, ws.workout_template_id),
        training_days_per_week=len(ws.mesocycle.workout_templates),
        status=ws.status,
        started_at=ws.started_at, completed_at=ws.completed_at,
        performed_exercises=performed_exercises,
    )


@router.get(
    "/mesocycles/{mesocycle_id}/sessions",
    response_model=list[WorkoutSessionSummaryResponse],
)
def list_mesocycle_sessions_route(
    mesocycle_id: int,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> list[WorkoutSessionSummaryResponse]:
    """A mesocycle's session history, oldest first, for the mesocycle
    viewer. Kept to one line per session so a 12-week block stays one small
    request; each session's sets come from GET /workout-sessions/{id}."""
    try:
        sessions = list_mesocycle_sessions(db, mesocycle_id, current_athlete.id)
    except MesocycleNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Mesocycle not found."
        ) from exc
    return [
        WorkoutSessionSummaryResponse(
            id=ws.id,
            week_number=ws.week.week_number,
            day_number=day_number(ws.mesocycle, ws.workout_template_id),
            training_days_per_week=len(ws.mesocycle.workout_templates),
            workout_template_name=ws.workout_template.name,
            status=ws.status,
            sets_logged=sum(len(pe.sets) for pe in ws.performed_exercises),
        )
        for ws in sessions
    ]


@router.post(
    "/mesocycles/{mesocycle_id}/sessions/start",
    response_model=WorkoutSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
def start_session_route(
    mesocycle_id: int,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> WorkoutSessionResponse:
    try:
        workout_session = start_session(db, mesocycle_id, current_athlete.id)
    except MesocycleNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Mesocycle not found."
        ) from exc
    except MesocycleNotActive as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Workouts can only be started in a running mesocycle.",
        ) from exc
    except SessionAlreadyInProgress as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"The {exc.args[0]} workout is already in progress. Continue it instead.",
        ) from exc
    except MesocycleAlreadyComplete as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This mesocycle has no workouts left.",
        ) from exc

    return _session_to_response(db, workout_session)


@router.get("/workout-sessions/{session_id}", response_model=WorkoutSessionResponse)
def get_session_route(
    session_id: int,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> WorkoutSessionResponse:
    workout_session = get_session(db, session_id, current_athlete.id)
    if workout_session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workout not found."
        )
    return _session_to_response(db, workout_session)


@router.post(
    "/performed-exercises/{performed_exercise_id}/sets",
    response_model=SetPerformanceResponse,
    status_code=status.HTTP_201_CREATED,
)
def log_set_route(
    performed_exercise_id: int,
    body: LogSetRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> SetPerformanceResponse:
    try:
        s = log_set(
            db,
            performed_exercise_id=performed_exercise_id,
            athlete_id=current_athlete.id,
            set_prescription_id=body.set_prescription_id,
            actual_weight=body.actual_weight,
            actual_reps=body.actual_reps,
            actual_rpe=body.actual_rpe,
            notes=body.notes,
        )
    except SessionNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Exercise not found in this workout."
        ) from exc
    except SetPrescriptionMismatch as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="This set isn't in this week's plan any more. Go back and open the workout again.",
        ) from exc
    except InvalidLoggedSet as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    except SetsLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except SetAlreadyLogged as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This set has already been logged.",
        ) from exc
    return _logged_set_response(s)


@router.put("/set-performances/{set_performance_id}", response_model=SetPerformanceResponse)
def correct_logged_set_route(
    set_performance_id: int,
    body: CorrectLoggedSetRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> SetPerformanceResponse:
    """Corrects a logged set, during a workout or after it (while its
    mesocycle is active). Every value is replaced, so a value left out is
    cleared: sending the same correction twice gives the same set."""
    try:
        s = correct_logged_set(
            db,
            set_performance_id=set_performance_id,
            athlete_id=current_athlete.id,
            actual_weight=body.actual_weight,
            actual_reps=body.actual_reps,
            actual_rpe=body.actual_rpe,
            notes=body.notes,
        )
    except LoggedSetNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Logged set not found."
        ) from exc
    except InvalidLoggedSet as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    except SetsLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return _logged_set_response(s)


@router.delete(
    "/set-performances/{set_performance_id}", status_code=status.HTTP_204_NO_CONTENT
)
def remove_logged_set_route(
    set_performance_id: int,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> None:
    """Unlogs a set, so its planned set shows as not logged again."""
    try:
        remove_logged_set(db, set_performance_id, current_athlete.id)
    except LoggedSetNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Logged set not found."
        ) from exc
    except SetsLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/workout-sessions/{session_id}/complete", response_model=WorkoutSessionResponse)
def complete_session_route(
    session_id: int,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> WorkoutSessionResponse:
    try:
        workout_session = complete_session(db, session_id, current_athlete.id)
    except SessionNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workout not found."
        ) from exc
    except InvalidSessionState as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=_not_in_progress_detail(exc.args[0]),
        ) from exc
    return _session_to_response(db, workout_session)


@router.post("/workout-sessions/{session_id}/abandon", response_model=WorkoutSessionResponse)
def abandon_session_route(
    session_id: int,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> WorkoutSessionResponse:
    try:
        workout_session = abandon_session(db, session_id, current_athlete.id)
    except SessionNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workout not found."
        ) from exc
    except InvalidSessionState as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=_not_in_progress_detail(exc.args[0]),
        ) from exc
    return _session_to_response(db, workout_session)
