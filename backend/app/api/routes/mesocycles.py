from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_athlete
from app.api.schemas import (
    AddSetRequest,
    AddTemplateExerciseRequest,
    AddWorkoutTemplateRequest,
    EditPrescriptionNotesRequest,
    EditSetRequest,
    EditTemplateExerciseRequest,
    EditWorkoutTemplateRequest,
    ExercisePrescriptionResponse,
    MesocycleCopyRequest,
    MesocycleCreateRequest,
    MesocycleEditRequest,
    MesocycleResponse,
    MesocycleStopRequest,
    PrescriptionCreateRequest,
    ReorderDraftRequest,
    ReplaceSetsRequest,
    ReorderTemplateExerciseRequest,
    ReorderWorkoutTemplateRequest,
    SetPrescriptionResponse,
    TemplateExerciseResponse,
    WeekResponse,
    WorkoutTemplateResponse,
)
from app.application.mesocycle_service import (
    AthleteAlreadyHasActiveMesocycle,
    ExercisePrescriptionNotFound,
    InvalidMesocycleShape,
    InvalidSets,
    MesocycleAlreadyStarted,
    MesocycleLocked,
    MesocycleNotDraft,
    MesocycleNotFound,
    MesocycleNotReady,
    MesocycleStillActive,
    PrescriptionAlreadyExists,
    SetPrescriptionInput,
    SetNotInPlan,
    SetPrescriptionNotFound,
    SlotWeekAlreadyTrained,
    TemplateExerciseNotFound,
    UnknownFinalWeekStrategy,
    WeekNotInMesocycle,
    WeekOneIsTheAthletes,
    WorkoutTemplateInput,
    WorkoutTemplateNotFound,
    add_prescription,
    add_set_to_prescription,
    add_template_exercise,
    add_workout_template,
    copy_mesocycle,
    create_mesocycle,
    current_position,
    day_number,
    delete_mesocycle,
    edit_mesocycle,
    edit_prescription_notes,
    edit_set_in_prescription,
    edit_template_exercise,
    edit_workout_template,
    get_mesocycle,
    get_week_prescriptions,
    list_athlete_mesocycles,
    remove_prescription,
    remove_set_from_prescription,
    remove_template_exercise,
    remove_workout_template,
    reorder_draft,
    replace_sets,
    reorder_template_exercise,
    reorder_workout_template,
    reset_prescription,
    start_mesocycle,
    stop_mesocycle,
)
from app.domain.mesocycle import ExercisePrescription
from app.infrastructure.database import get_db
from app.infrastructure.mesocycle_models import MesocycleModel
from app.infrastructure.models import AthleteModel
from app.infrastructure.session_models import WorkoutSessionModel

router = APIRouter(tags=["mesocycles"])


def _in_progress_session_id(db: Session, mesocycle_id: int) -> int | None:
    """Lets the frontend show "Start" vs "Continue Workout" without trying
    to start a session and parsing a 409's error string."""
    session = (
        db.query(WorkoutSessionModel)
        .filter(
            WorkoutSessionModel.mesocycle_id == mesocycle_id,
            WorkoutSessionModel.status == "in_progress",
        )
        .first()
    )
    return session.id if session else None


def _mesocycle_to_response(db: Session, m: MesocycleModel) -> MesocycleResponse:
    week_number, next_template = current_position(m)
    return MesocycleResponse(
        id=m.id,
        athlete_id=m.athlete_id,
        name=m.name,
        number_of_weeks=m.number_of_weeks,
        final_week_strategy=m.final_week_strategy.name,
        status=m.status,
        sessions_completed=m.sessions_completed,
        current_week_number=week_number,
        current_day_number=day_number(m, next_template.id) if next_template else None,
        training_days_per_week=len(m.workout_templates),
        next_workout_template_id=next_template.id if next_template else None,
        in_progress_session_id=_in_progress_session_id(db, m.id),
        weeks=[
            WeekResponse(
                id=w.id, week_number=w.week_number, is_deload=w.is_deload,
                target_rpe=w.target_rpe,
            )
            for w in m.weeks
        ],
        workout_templates=[
            WorkoutTemplateResponse(
                id=t.id,
                name=t.name,
                order_in_split=t.order_in_split,
                exercises=[
                    TemplateExerciseResponse(
                        id=te.id,
                        exercise_id=te.exercise_id,
                        exercise_name=te.exercise.name,
                        order_in_workout=te.order_in_workout,
                    )
                    for te in t.exercises
                ],
            )
            for t in m.workout_templates
        ],
    )


def _template_exercise_response(te) -> TemplateExerciseResponse:
    return TemplateExerciseResponse(
        id=te.id, exercise_id=te.exercise_id, exercise_name=te.exercise.name,
        order_in_workout=te.order_in_workout,
    )


def _set_prescription_response(sp, target_rpe: float | None) -> SetPrescriptionResponse:
    return SetPrescriptionResponse(
        id=sp.id, set_number=sp.set_number, set_type=sp.set_type.name,
        tempo=sp.tempo.name, rep_range_min=sp.rep_range_min,
        rep_range_max=sp.rep_range_max, target_rpe=target_rpe, target_weight=sp.target_weight,
    )


def _exercise_prescription_response(p: ExercisePrescription) -> ExercisePrescriptionResponse:
    return ExercisePrescriptionResponse(
        id=p.id,
        template_exercise_id=p.template_exercise_id,
        week_id=p.week_id,
        notes=p.notes,
        source=p.source,
        reason=p.reason,
        trained=p.trained,
        sets=[
            SetPrescriptionResponse(
                id=s.id, set_number=s.set_number, set_type=s.set_type, tempo=s.tempo,
                rep_range_min=s.rep_range_min, rep_range_max=s.rep_range_max,
                target_rpe=s.target_rpe, target_weight=s.target_weight,
            )
            for s in p.sets
        ],
    )


# Every refusal below is written for the athlete, since the app shows it as
# it is: no ids, and no internal names for statuses or tables (N2, B2).
_LOCKED_DETAIL = "This mesocycle has ended, so it can't be changed."
_WEEK_TRAINED_DETAIL = (
    "This day's workout for that week is already done, so its plan is locked."
)
_NOT_FOUND_DETAIL = "Mesocycle not found."
_DAY_NOT_FOUND_DETAIL = "Training day not found."
_SLOT_NOT_FOUND_DETAIL = "Exercise not found in this mesocycle."
_PLAN_NOT_FOUND_DETAIL = "That week's plan no longer exists. Go back and open it again."

# What a mesocycle in each status is, in the app's words: the app calls an
# abandoned mesocycle "stopped", after its Stop button.
_STATUS_WORDS = {
    "draft": "is still a draft",
    "active": "is already running",
    "completed": "has been completed",
    "abandoned": "has been stopped",
}


def _in_the_wrong_state(only: str, status_name: str) -> HTTPException:
    """A 409 for an action only some mesocycles allow: "Only a draft can be
    started, and this mesocycle is already running." Usually reached from a
    screen that's out of date."""
    words = _STATUS_WORDS.get(status_name, "can't do that now")
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT, detail=f"{only}, and this mesocycle {words}."
    )


def _invalid_sets(exc: InvalidSets) -> HTTPException:
    # The message is written for the athlete, and the app shows it as it is.
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))


def _invalid_shape(exc: InvalidMesocycleShape) -> HTTPException:
    # Written for the athlete too (domain/mesocycle.py, shape_problem).
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))


def _unknown_strategy(exc: UnknownFinalWeekStrategy) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=f"There's no final week called '{exc.args[0]}'.",
    )


# --- Mesocycle lifecycle ---


@router.post(
    "/mesocycles", response_model=MesocycleResponse, status_code=status.HTTP_201_CREATED
)
def create_mesocycle_route(
    body: MesocycleCreateRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> MesocycleResponse:
    """Creates a DRAFT mesocycle for the logged-in athlete — not active.
    Call POST .../start when ready to actually begin training it. Any
    number of drafts is fine; only one ACTIVE mesocycle is enforced, and
    only at start time."""
    try:
        mesocycle = create_mesocycle(
            db,
            athlete_id=current_athlete.id,
            name=body.name,
            number_of_weeks=body.number_of_weeks,
            final_week_strategy_name=body.final_week_strategy,
            workout_templates=[
                WorkoutTemplateInput(t.name, t.order_in_split, t.exercise_ids)
                for t in body.workout_templates
            ],
        )
    except InvalidMesocycleShape as exc:
        raise _invalid_shape(exc) from exc
    except UnknownFinalWeekStrategy as exc:
        raise _unknown_strategy(exc) from exc

    return _mesocycle_to_response(db, mesocycle)


@router.post("/mesocycles/{mesocycle_id}/start", response_model=MesocycleResponse)
def start_mesocycle_route(
    mesocycle_id: int,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> MesocycleResponse:
    try:
        mesocycle = start_mesocycle(db, mesocycle_id, current_athlete.id)
    except MesocycleNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleNotDraft as exc:
        raise _in_the_wrong_state("Only a draft can be started", exc.args[0]) from exc
    except MesocycleNotReady as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Can't start yet. " + " ".join(exc.args[0]),
        ) from exc
    except AthleteAlreadyHasActiveMesocycle as exc:
        # States the rule, names the running one, and says how to stop it,
        # since the athlete reads this in the draft's builder (2026-12-09).
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Only one mesocycle can run at a time, and “{exc.args[0]}” is running. "
                "Stop it first (Home → View mesocycle → Stop mesocycle), then start this one."
            ),
        ) from exc
    return _mesocycle_to_response(db, mesocycle)


@router.patch("/mesocycles/{mesocycle_id}", response_model=MesocycleResponse)
def edit_mesocycle_route(
    mesocycle_id: int,
    body: MesocycleEditRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> MesocycleResponse:
    try:
        mesocycle = edit_mesocycle(
            db, mesocycle_id, current_athlete.id, name=body.name,
            number_of_weeks=body.number_of_weeks,
            final_week_strategy_name=body.final_week_strategy,
        )
    except MesocycleNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_LOCKED_DETAIL) from exc
    except MesocycleAlreadyStarted as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Can't change length or final week after the mesocycle has started.",
        ) from exc
    except InvalidMesocycleShape as exc:
        raise _invalid_shape(exc) from exc
    except UnknownFinalWeekStrategy as exc:
        raise _unknown_strategy(exc) from exc
    return _mesocycle_to_response(db, mesocycle)


@router.get("/mesocycles/{mesocycle_id}", response_model=MesocycleResponse)
def get_mesocycle_route(
    mesocycle_id: int,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> MesocycleResponse:
    mesocycle = get_mesocycle(db, mesocycle_id, current_athlete.id)
    if mesocycle is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND_DETAIL
        )
    return _mesocycle_to_response(db, mesocycle)


@router.get("/me/mesocycles", response_model=list[MesocycleResponse])
def list_my_mesocycles_route(
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> list[MesocycleResponse]:
    """No athlete_id in the URL — this always means "mine." There's no
    coach/admin view of someone else's mesocycles yet (that's the deferred
    Future Capabilities item), so there's nothing else it could mean.

    Ordered as Home shows them: active, then drafts in the athlete's order
    (the first draft is up next), then finished ones newest first."""
    mesocycles = list_athlete_mesocycles(db, current_athlete.id)
    return [_mesocycle_to_response(db, m) for m in mesocycles]


@router.patch("/mesocycles/{mesocycle_id}/order", response_model=list[MesocycleResponse])
def reorder_draft_route(
    mesocycle_id: int,
    body: ReorderDraftRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> list[MesocycleResponse]:
    """Moves a draft within the athlete's list of drafts (1 = up next).
    Returns the drafts in their new order."""
    try:
        drafts = reorder_draft(db, mesocycle_id, current_athlete.id, body.new_position)
    except MesocycleNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleNotDraft as exc:
        raise _in_the_wrong_state("Only drafts can be reordered", exc.args[0]) from exc
    return [_mesocycle_to_response(db, m) for m in drafts]


@router.post("/mesocycles/{mesocycle_id}/stop", status_code=status.HTTP_204_NO_CONTENT)
def stop_mesocycle_route(
    mesocycle_id: int,
    body: MesocycleStopRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> None:
    try:
        stop_mesocycle(db, mesocycle_id, current_athlete.id, keep_as_history=body.keep_as_history)
    except MesocycleNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleNotDraft as exc:
        raise _in_the_wrong_state("Only a running mesocycle can be stopped", exc.args[0]) from exc


@router.post(
    "/mesocycles/{mesocycle_id}/copy",
    response_model=MesocycleResponse,
    status_code=status.HTTP_201_CREATED,
)
def copy_mesocycle_route(
    mesocycle_id: int,
    body: MesocycleCopyRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> MesocycleResponse:
    """Copy always produces a DRAFT — start it separately when ready."""
    try:
        new_mesocycle = copy_mesocycle(db, mesocycle_id, current_athlete.id, body.new_name)
    except MesocycleNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND_DETAIL
        ) from exc
    return _mesocycle_to_response(db, new_mesocycle)


@router.delete("/mesocycles/{mesocycle_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_mesocycle_route(
    mesocycle_id: int,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> None:
    try:
        delete_mesocycle(db, mesocycle_id, current_athlete.id)
    except MesocycleNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleStillActive as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Stop the mesocycle before deleting it.",
        ) from exc


# --- Workout templates ---


@router.post(
    "/mesocycles/{mesocycle_id}/workout-templates",
    response_model=WorkoutTemplateResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_workout_template_route(
    mesocycle_id: int,
    body: AddWorkoutTemplateRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> WorkoutTemplateResponse:
    try:
        template = add_workout_template(
            db, mesocycle_id, current_athlete.id, body.name, body.order_in_split,
            body.exercise_ids,
        )
    except MesocycleNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_LOCKED_DETAIL) from exc
    except MesocycleAlreadyStarted as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Can't add a training day after the mesocycle has started.",
        ) from exc
    return WorkoutTemplateResponse(
        id=template.id, name=template.name, order_in_split=template.order_in_split,
        exercises=[_template_exercise_response(te) for te in template.exercises],
    )


@router.patch("/workout-templates/{workout_template_id}", response_model=WorkoutTemplateResponse)
def edit_workout_template_route(
    workout_template_id: int,
    body: EditWorkoutTemplateRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> WorkoutTemplateResponse:
    try:
        template = edit_workout_template(db, workout_template_id, current_athlete.id, body.name)
    except WorkoutTemplateNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_DAY_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_LOCKED_DETAIL) from exc
    return WorkoutTemplateResponse(
        id=template.id, name=template.name, order_in_split=template.order_in_split,
        exercises=[_template_exercise_response(te) for te in template.exercises],
    )


@router.patch(
    "/workout-templates/{workout_template_id}/order",
    response_model=list[WorkoutTemplateResponse],
)
def reorder_workout_template_route(
    workout_template_id: int,
    body: ReorderWorkoutTemplateRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> list[WorkoutTemplateResponse]:
    try:
        templates = reorder_workout_template(
            db, workout_template_id, current_athlete.id, body.new_position
        )
    except WorkoutTemplateNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_DAY_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_LOCKED_DETAIL) from exc
    except MesocycleAlreadyStarted as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Can't reorder training days after the mesocycle has started.",
        ) from exc
    return [
        WorkoutTemplateResponse(
            id=t.id, name=t.name, order_in_split=t.order_in_split,
            exercises=[_template_exercise_response(te) for te in t.exercises],
        )
        for t in templates
    ]


@router.delete(
    "/workout-templates/{workout_template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_workout_template_route(
    workout_template_id: int,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> None:
    try:
        remove_workout_template(db, workout_template_id, current_athlete.id)
    except WorkoutTemplateNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_DAY_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_LOCKED_DETAIL) from exc
    except MesocycleAlreadyStarted as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Can't remove a training day after the mesocycle has started.",
        ) from exc


# --- Template exercises ---


@router.patch("/template-exercises/{template_exercise_id}", response_model=TemplateExerciseResponse)
def edit_template_exercise_route(
    template_exercise_id: int,
    body: EditTemplateExerciseRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> TemplateExerciseResponse:
    try:
        te = edit_template_exercise(
            db, template_exercise_id, current_athlete.id, body.exercise_id
        )
    except TemplateExerciseNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_SLOT_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_LOCKED_DETAIL) from exc
    except MesocycleAlreadyStarted as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Can't edit exercises after the mesocycle has started — "
                   "the selection is meant to stay fixed once training begins.",
        ) from exc
    return _template_exercise_response(te)


@router.post(
    "/workout-templates/{workout_template_id}/exercises",
    response_model=TemplateExerciseResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_template_exercise_route(
    workout_template_id: int,
    body: AddTemplateExerciseRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> TemplateExerciseResponse:
    try:
        te = add_template_exercise(db, workout_template_id, current_athlete.id, body.exercise_id)
    except WorkoutTemplateNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_DAY_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_LOCKED_DETAIL) from exc
    except MesocycleAlreadyStarted as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Can't edit exercises after the mesocycle has started.",
        ) from exc
    return _template_exercise_response(te)


@router.patch(
    "/template-exercises/{template_exercise_id}/order",
    response_model=list[TemplateExerciseResponse],
)
def reorder_template_exercise_route(
    template_exercise_id: int,
    body: ReorderTemplateExerciseRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> list[TemplateExerciseResponse]:
    try:
        exercises = reorder_template_exercise(
            db, template_exercise_id, current_athlete.id, body.new_position
        )
    except TemplateExerciseNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_SLOT_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_LOCKED_DETAIL) from exc
    except MesocycleAlreadyStarted as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Can't reorder exercises after the mesocycle has started.",
        ) from exc
    return [_template_exercise_response(te) for te in exercises]


@router.delete(
    "/template-exercises/{template_exercise_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_template_exercise_route(
    template_exercise_id: int,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> None:
    try:
        remove_template_exercise(db, template_exercise_id, current_athlete.id)
    except TemplateExerciseNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_SLOT_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_LOCKED_DETAIL) from exc
    except MesocycleAlreadyStarted as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Can't edit exercises after the mesocycle has started.",
        ) from exc


# --- Exercise & set prescriptions ---


@router.post(
    "/template-exercises/{template_exercise_id}/prescriptions",
    response_model=ExercisePrescriptionResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_prescription_route(
    template_exercise_id: int,
    body: PrescriptionCreateRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> ExercisePrescriptionResponse:
    try:
        prescription = add_prescription(
            db,
            template_exercise_id=template_exercise_id,
            athlete_id=current_athlete.id,
            week_id=body.week_id,
            notes=body.notes,
            sets=[
                SetPrescriptionInput(
                    s.set_type, s.tempo, s.rep_range_min, s.rep_range_max, s.target_weight
                )
                for s in body.sets
            ],
        )
    except TemplateExerciseNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_SLOT_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_LOCKED_DETAIL) from exc
    except WeekNotInMesocycle as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="That week isn't part of this exercise's mesocycle.",
        ) from exc
    except InvalidSets as exc:
        raise _invalid_sets(exc) from exc
    except SlotWeekAlreadyTrained as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=_WEEK_TRAINED_DETAIL
        ) from exc
    except PrescriptionAlreadyExists as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This exercise already has a plan for that week. Edit it instead.",
        ) from exc
    return _exercise_prescription_response(prescription)


@router.patch(
    "/exercise-prescriptions/{exercise_prescription_id}",
    response_model=ExercisePrescriptionResponse,
)
def edit_prescription_notes_route(
    exercise_prescription_id: int,
    body: EditPrescriptionNotesRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> ExercisePrescriptionResponse:
    try:
        prescription = edit_prescription_notes(
            db, exercise_prescription_id, current_athlete.id, body.notes
        )
    except ExercisePrescriptionNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_PLAN_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_LOCKED_DETAIL) from exc
    except SlotWeekAlreadyTrained as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=_WEEK_TRAINED_DETAIL
        ) from exc
    return _exercise_prescription_response(prescription)


@router.delete(
    "/exercise-prescriptions/{exercise_prescription_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_prescription_route(
    exercise_prescription_id: int,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> None:
    try:
        remove_prescription(db, exercise_prescription_id, current_athlete.id)
    except ExercisePrescriptionNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_PLAN_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_LOCKED_DETAIL) from exc
    except SlotWeekAlreadyTrained as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=_WEEK_TRAINED_DETAIL
        ) from exc


@router.post(
    "/exercise-prescriptions/{exercise_prescription_id}/reset",
    response_model=ExercisePrescriptionResponse | None,
)
def reset_prescription_route(
    exercise_prescription_id: int,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> ExercisePrescriptionResponse | None:
    """Reset to auto: hands a week the athlete owns back to the progression
    engine, which recomputes it and the weeks after it. Returns the
    recomputed week, or null if the engine leaves it without a plan (a rest
    week, or nothing earlier to build from)."""
    try:
        prescription = reset_prescription(db, exercise_prescription_id, current_athlete.id)
    except ExercisePrescriptionNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_PLAN_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_LOCKED_DETAIL) from exc
    except WeekOneIsTheAthletes as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Week 1 is always yours: every later week is built from it.",
        ) from exc
    except SlotWeekAlreadyTrained as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=_WEEK_TRAINED_DETAIL
        ) from exc
    return _exercise_prescription_response(prescription) if prescription is not None else None


@router.put(
    "/exercise-prescriptions/{exercise_prescription_id}/sets",
    response_model=ExercisePrescriptionResponse,
)
def replace_sets_route(
    exercise_prescription_id: int,
    body: ReplaceSetsRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> ExercisePrescriptionResponse:
    """Saves a week's sets in one go: exactly the sets given, in their order.
    Sets sent with their id are updated in place, sets without one are added,
    and the week's other sets are removed. The week becomes the athlete's and
    the engine rebuilds the weeks after it. This is what the planning screens
    use; the per-set routes below stay for app versions from before M4c."""
    try:
        prescription = replace_sets(
            db,
            exercise_prescription_id,
            current_athlete.id,
            [
                (
                    s.id,
                    SetPrescriptionInput(
                        s.set_type, s.tempo, s.rep_range_min, s.rep_range_max, s.target_weight
                    ),
                )
                for s in body.sets
            ],
        )
    except ExercisePrescriptionNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_PLAN_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_LOCKED_DETAIL) from exc
    except SlotWeekAlreadyTrained as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=_WEEK_TRAINED_DETAIL
        ) from exc
    except SetNotInPlan as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This week's plan changed after you opened it. Close it, open it again and redo your change.",
        ) from exc
    except InvalidSets as exc:
        raise _invalid_sets(exc) from exc
    return _exercise_prescription_response(prescription)


@router.post(
    "/exercise-prescriptions/{exercise_prescription_id}/sets",
    response_model=SetPrescriptionResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_set_route(
    exercise_prescription_id: int,
    body: AddSetRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> SetPrescriptionResponse:
    try:
        sp = add_set_to_prescription(
            db, exercise_prescription_id, current_athlete.id,
            SetPrescriptionInput(
                body.set_type, body.tempo, body.rep_range_min, body.rep_range_max,
                body.target_weight,
            ),
        )
    except ExercisePrescriptionNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_PLAN_NOT_FOUND_DETAIL
        ) from exc
    except MesocycleLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_LOCKED_DETAIL) from exc
    except SlotWeekAlreadyTrained as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=_WEEK_TRAINED_DETAIL
        ) from exc
    except InvalidSets as exc:
        raise _invalid_sets(exc) from exc
    return _set_prescription_response(sp, target_rpe=None)


@router.patch("/set-prescriptions/{set_prescription_id}", response_model=SetPrescriptionResponse)
def edit_set_route(
    set_prescription_id: int,
    body: EditSetRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> SetPrescriptionResponse:
    try:
        sp = edit_set_in_prescription(
            db, set_prescription_id, current_athlete.id,
            set_type=body.set_type, tempo=body.tempo,
            rep_range_min=body.rep_range_min, rep_range_max=body.rep_range_max,
            target_weight=body.target_weight, clear_target_weight=body.clear_target_weight,
        )
    except SetPrescriptionNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Set not found."
        ) from exc
    except MesocycleLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_LOCKED_DETAIL) from exc
    except SlotWeekAlreadyTrained as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=_WEEK_TRAINED_DETAIL
        ) from exc
    except InvalidSets as exc:
        raise _invalid_sets(exc) from exc
    target_rpe = sp.exercise_prescription.week.target_rpe
    return _set_prescription_response(sp, target_rpe)


@router.delete(
    "/set-prescriptions/{set_prescription_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_set_route(
    set_prescription_id: int,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> None:
    try:
        remove_set_from_prescription(db, set_prescription_id, current_athlete.id)
    except SetPrescriptionNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Set not found."
        ) from exc
    except MesocycleLocked as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_LOCKED_DETAIL) from exc
    except SlotWeekAlreadyTrained as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=_WEEK_TRAINED_DETAIL
        ) from exc


@router.get(
    "/weeks/{week_id}/prescriptions",
    response_model=list[ExercisePrescriptionResponse],
)
def list_week_prescriptions_route(
    week_id: int,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> list[ExercisePrescriptionResponse]:
    prescriptions = get_week_prescriptions(db, week_id, current_athlete.id)
    return [_exercise_prescription_response(p) for p in prescriptions]
