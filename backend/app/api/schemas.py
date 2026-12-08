"""
Pydantic models — the *API* shape of our data. Distinct from both the
domain Athlete and the ORM AthleteModel on purpose: this is what a client
sends/receives over HTTP, and it's allowed to look different from either
(e.g. it never includes password_hash).
"""

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class AthleteResponse(BaseModel):
    id: int
    email: str
    created_at: datetime


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    athlete: AthleteResponse


class MuscleContributionResponse(BaseModel):
    muscle_name: str
    contribution: float


class ExerciseResponse(BaseModel):
    id: int
    name: str
    description: str
    equipment_name: str
    movement_category: str
    exercise_type: str
    notes: str
    muscles: list[MuscleContributionResponse]


class MuscleContributionRequest(BaseModel):
    muscle_name: str
    # 1.0 = primary mover, 0.5 = trained at roughly half that degree, etc.
    # See domain/exercise.py's MuscleContribution docstring.
    contribution: float = Field(gt=0, le=1)


class ExerciseCreateRequest(BaseModel):
    name: str
    description: str = ""
    equipment_name: str
    movement_category: str
    exercise_type: str
    notes: str = ""
    muscles: list[MuscleContributionRequest] = Field(min_length=1)

    @field_validator("muscles")
    @classmethod
    def each_muscle_once(
        cls, muscles: list[MuscleContributionRequest]
    ) -> list[MuscleContributionRequest]:
        # Two entries for one muscle would otherwise reach the database's
        # unique (exercise, muscle) constraint and fail as a 500.
        names = [m.muscle_name for m in muscles]
        if len(names) != len(set(names)):
            raise ValueError("Each muscle can only be listed once.")
        return muscles


class ExerciseEditRequest(ExerciseCreateRequest):
    pass


# --- Mesocycle lifecycle ---


class WorkoutTemplateCreateRequest(BaseModel):
    name: str
    order_in_split: int
    exercise_ids: list[int] = Field(min_length=1)


class MesocycleCreateRequest(BaseModel):
    name: str = Field(min_length=1)
    # Its range (1-52) and the 1-week rule are checked by the service, so the
    # refusal is in the athlete's words (domain/mesocycle.py, shape_problem).
    number_of_weeks: int
    final_week_strategy: str
    # Optional: the app creates an empty draft and adds training days after.
    # Starting the mesocycle is what requires at least one.
    workout_templates: list[WorkoutTemplateCreateRequest] = []


class MesocycleCopyRequest(BaseModel):
    new_name: str


class MesocycleStopRequest(BaseModel):
    keep_as_history: bool


class MesocycleEditRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    number_of_weeks: int | None = None  # checked as on create
    final_week_strategy: str | None = None


class ReorderDraftRequest(BaseModel):
    new_position: int = Field(ge=1)


class AddWorkoutTemplateRequest(BaseModel):
    name: str
    order_in_split: int
    exercise_ids: list[int] = Field(min_length=1)


class EditWorkoutTemplateRequest(BaseModel):
    name: str


class ReorderWorkoutTemplateRequest(BaseModel):
    new_position: int = Field(ge=1)


class EditPrescriptionNotesRequest(BaseModel):
    notes: str


class EditTemplateExerciseRequest(BaseModel):
    exercise_id: int


class AddTemplateExerciseRequest(BaseModel):
    exercise_id: int


class ReorderTemplateExerciseRequest(BaseModel):
    new_position: int = Field(ge=1)


class AddSetRequest(BaseModel):
    set_type: str
    tempo: str
    rep_range_min: int
    rep_range_max: int
    target_weight: float | None = None


class EditSetRequest(BaseModel):
    set_type: str | None = None
    tempo: str | None = None
    rep_range_min: int | None = None
    rep_range_max: int | None = None
    target_weight: float | None = None
    clear_target_weight: bool = False


class WeekResponse(BaseModel):
    id: int
    week_number: int
    is_deload: bool
    target_rpe: float | None


class TemplateExerciseResponse(BaseModel):
    id: int
    exercise_id: int
    exercise_name: str
    order_in_workout: int


class WorkoutTemplateResponse(BaseModel):
    id: int
    name: str
    order_in_split: int
    exercises: list[TemplateExerciseResponse]


class MesocycleResponse(BaseModel):
    id: int
    athlete_id: int
    name: str
    number_of_weeks: int
    final_week_strategy: str
    status: str
    sessions_completed: int
    # "Week 3 · Day 2 of 4": the next (or in-progress) session's position.
    # current_day_number is None when there's no next session: no training
    # days yet, or every session is done.
    current_week_number: int
    current_day_number: int | None
    training_days_per_week: int
    next_workout_template_id: int | None
    in_progress_session_id: int | None
    weeks: list[WeekResponse]
    workout_templates: list[WorkoutTemplateResponse]


class SetPrescriptionCreateRequest(BaseModel):
    set_type: str
    tempo: str
    rep_range_min: int
    rep_range_max: int
    target_weight: float | None = None


class PrescriptionCreateRequest(BaseModel):
    week_id: int
    notes: str = ""
    sets: list[SetPrescriptionCreateRequest] = Field(min_length=1)


class SetToSave(SetPrescriptionCreateRequest):
    # The set's id when it already exists, so it's updated in place; left
    # out for a new set. The rules (reps of at least 1, and so on) are checked
    # in the service, whose messages are written for the athlete.
    id: int | None = None


class ReplaceSetsRequest(BaseModel):
    # Every set of the week, in order. An empty list reaches the service,
    # which explains that a plan needs a set.
    sets: list[SetToSave]


class SetPrescriptionResponse(BaseModel):
    id: int
    set_number: int
    set_type: str
    tempo: str
    rep_range_min: int
    rep_range_max: int
    target_rpe: float | None
    target_weight: float | None


class ExercisePrescriptionResponse(BaseModel):
    id: int
    template_exercise_id: int
    week_id: int
    notes: str
    # Who owns this week's plan: "athlete" (typed or edited, so the engine
    # leaves it alone), "projected" (the engine's preview) or "adjusted" (the
    # engine's answer to a completed workout). reason is the engine's
    # explanation, null for the athlete's own weeks.
    source: str
    reason: str | None
    # True once this training day's workout for this week is completed: the
    # plan is history then, and can't be changed.
    trained: bool
    sets: list[SetPrescriptionResponse]


# --- Workout Session ---


class LogSetRequest(BaseModel):
    set_prescription_id: int | None = None
    actual_weight: float | None = None
    actual_reps: float | None = None
    actual_rpe: float | None = None
    notes: str | None = None


class CorrectLoggedSetRequest(BaseModel):
    """Every value of a logged set, as corrected. Which planned set it was
    logged against doesn't change."""
    actual_weight: float | None = None
    actual_reps: float | None = None
    actual_rpe: float | None = None
    notes: str | None = None


class SetPerformanceResponse(BaseModel):
    id: int
    set_prescription_id: int | None
    set_number: int
    actual_weight: float | None
    actual_reps: float | None
    actual_rpe: float | None
    notes: str | None


class PrescribedSetResponse(BaseModel):
    id: int
    set_number: int
    set_type: str
    tempo: str
    rep_range_min: int
    rep_range_max: int
    target_rpe: float | None
    target_weight: float | None


class PerformedExerciseResponse(BaseModel):
    id: int
    template_exercise_id: int | None
    exercise_id: int
    exercise_name: str
    order_performed: int
    # Who set this week's targets and why (ExercisePrescriptionResponse's
    # source and reason), so the workout page can explain them. Both null
    # when nothing was planned for this exercise this week.
    plan_source: str | None
    plan_reason: str | None
    prescribed_sets: list[PrescribedSetResponse]
    performed_sets: list[SetPerformanceResponse]


class WorkoutSessionSummaryResponse(BaseModel):
    """One row of a mesocycle's session history. The full prescribed-vs-
    performed detail is GET /workout-sessions/{id}."""

    id: int
    week_number: int
    day_number: int
    training_days_per_week: int
    workout_template_name: str
    status: str
    sets_logged: int


class WorkoutSessionResponse(BaseModel):
    id: int
    mesocycle_id: int
    week_id: int
    week_number: int
    workout_template_id: int
    workout_template_name: str
    day_number: int
    training_days_per_week: int
    status: str
    started_at: datetime
    completed_at: datetime | None
    performed_exercises: list[PerformedExerciseResponse]


class GymWeightTierRequest(BaseModel):
    # Plain numbers: the rules (above zero, steps of at least 0.25 kg, ...)
    # are checked in app/domain/loading.py, whose messages are written for
    # the athlete, rather than here.
    from_weight: float
    step: float


class GymWeightsRequest(BaseModel):
    tiers: list[GymWeightTierRequest]


class GymWeightTierResponse(BaseModel):
    from_weight: float
    step: float
    # The tier's first weights, worked out here so the screen shows exactly
    # what the engine will use. null marks weights left out ("…"); see
    # Ladder.tier_sample.
    sample: list[float | None]


class GymWeightsResponse(BaseModel):
    equipment_name: str
    is_default: bool
    tiers: list[GymWeightTierResponse]
