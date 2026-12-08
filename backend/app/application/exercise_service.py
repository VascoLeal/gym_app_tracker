from dataclasses import dataclass, field

from sqlalchemy.orm import Session, selectinload

from app.application.progression_service import replan_exercise
from app.domain.exercise import Exercise, MuscleContribution
from app.infrastructure.exercise_models import (
    EquipmentModel,
    ExerciseModel,
    ExerciseMuscleModel,
    ExerciseTypeModel,
    MovementCategoryModel,
    MuscleModel,
)


class DuplicateExerciseName(Exception):
    pass


class ExerciseNotFound(Exception):
    pass


class UnknownReferenceValue(Exception):
    """A name that doesn't exist in one of the reference tables (equipment,
    movement category, exercise type, muscle). Distinct from
    ExerciseNotFound — this is about a submitted value, not an id."""

    def __init__(self, kind: str, value: str):
        super().__init__(f"Unknown {kind}: '{value}'")


@dataclass
class MuscleContributionInput:
    muscle_name: str
    contribution: float


@dataclass
class ExerciseInput:
    name: str
    description: str
    equipment_name: str
    movement_category: str
    exercise_type: str
    notes: str
    muscles: list[MuscleContributionInput] = field(default_factory=list)


def _to_domain(row: ExerciseModel) -> Exercise:
    return Exercise(
        id=row.id,
        name=row.name,
        description=row.description,
        equipment_name=row.equipment.name,
        movement_category=row.movement_category.name,
        exercise_type=row.exercise_type.name,
        notes=row.notes,
        muscles=[
            MuscleContribution(
                muscle_name=link.muscle.name, contribution=link.contribution
            )
            for link in row.muscle_links
        ],
    )


def _base_query(db: Session):
    return db.query(ExerciseModel).options(
        selectinload(ExerciseModel.equipment),
        selectinload(ExerciseModel.movement_category),
        selectinload(ExerciseModel.exercise_type),
        selectinload(ExerciseModel.muscle_links).selectinload(ExerciseMuscleModel.muscle),
    )


def list_exercises(db: Session) -> list[Exercise]:
    rows = _base_query(db).order_by(ExerciseModel.name).all()
    return [_to_domain(row) for row in rows]


def get_exercise(db: Session, exercise_id: int) -> Exercise | None:
    row = _base_query(db).filter(ExerciseModel.id == exercise_id).first()
    return _to_domain(row) if row else None


def _lookup_id(db: Session, model, name: str, kind: str) -> int:
    row = db.query(model).filter(model.name == name).first()
    if row is None:
        raise UnknownReferenceValue(kind, name)
    return row.id


def _lookup_muscle_id(db: Session, name: str) -> int:
    # Only top-level muscles can be linked for now. Finer ones (Upper Chest,
    # Lats, ...) exist as child rows but aren't offered yet; see MuscleModel.
    row = (
        db.query(MuscleModel)
        .filter(MuscleModel.name == name, MuscleModel.parent_muscle_id.is_(None))
        .first()
    )
    if row is None:
        raise UnknownReferenceValue("muscle", name)
    return row.id


def _add_muscle_links(db: Session, exercise_id: int, data: ExerciseInput) -> None:
    for muscle in data.muscles:
        db.add(
            ExerciseMuscleModel(
                exercise_id=exercise_id,
                muscle_id=_lookup_muscle_id(db, muscle.muscle_name),
                contribution=muscle.contribution,
            )
        )


def create_exercise(db: Session, data: ExerciseInput) -> Exercise:
    existing = db.query(ExerciseModel).filter(ExerciseModel.name == data.name).first()
    if existing is not None:
        raise DuplicateExerciseName(data.name)

    exercise = ExerciseModel(
        name=data.name,
        description=data.description,
        equipment_id=_lookup_id(db, EquipmentModel, data.equipment_name, "equipment"),
        movement_category_id=_lookup_id(
            db, MovementCategoryModel, data.movement_category, "movement category"
        ),
        exercise_type_id=_lookup_id(db, ExerciseTypeModel, data.exercise_type, "exercise type"),
        notes=data.notes,
    )
    db.add(exercise)
    db.flush()

    _add_muscle_links(db, exercise.id, data)

    db.commit()
    return get_exercise(db, exercise.id)  # type: ignore[return-value]


def edit_exercise(db: Session, exercise_id: int, data: ExerciseInput) -> Exercise:
    exercise = db.query(ExerciseModel).filter(ExerciseModel.id == exercise_id).first()
    if exercise is None:
        raise ExerciseNotFound(exercise_id)

    if data.name != exercise.name:
        duplicate = (
            db.query(ExerciseModel)
            .filter(ExerciseModel.name == data.name, ExerciseModel.id != exercise_id)
            .first()
        )
        if duplicate is not None:
            raise DuplicateExerciseName(data.name)

    exercise.name = data.name
    exercise.description = data.description
    previous_equipment_id = exercise.equipment_id
    exercise.equipment_id = _lookup_id(db, EquipmentModel, data.equipment_name, "equipment")
    exercise.movement_category_id = _lookup_id(
        db, MovementCategoryModel, data.movement_category, "movement category"
    )
    exercise.exercise_type_id = _lookup_id(db, ExerciseTypeModel, data.exercise_type, "exercise type")
    exercise.notes = data.notes

    # Full replace of the muscle links rather than a diff — the authoring
    # form always submits the complete set, and this table is small enough
    # that delete-and-recreate is simpler than tracking individual
    # adds/removes (contrast with prescriptions' sets, which get edited
    # piecemeal because they carry their own history).
    db.query(ExerciseMuscleModel).filter(ExerciseMuscleModel.exercise_id == exercise_id).delete()
    db.flush()

    _add_muscle_links(db, exercise_id, data)

    # Different equipment means a different ladder of weights, so the
    # progression engine moves the weeks it owns onto the new one.
    if exercise.equipment_id != previous_equipment_id:
        replan_exercise(db, exercise_id)

    db.commit()
    return get_exercise(db, exercise_id)  # type: ignore[return-value]
