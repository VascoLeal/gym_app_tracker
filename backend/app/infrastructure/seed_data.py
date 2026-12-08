"""
Idempotent seed data. Safe to run repeatedly — checks for existing rows
before inserting.

Still a SMALL, illustrative set of exercises to prove the schema works,
not the real exercise library content.

Muscles are coarse (decided 2026-11-06, D10): exercises link to one
top-level muscle per muscle group (Chest, Back, ...), plus Full Body and
Other as catch-alls. The finer muscles each group used to be split into
are kept as child rows of their group's top-level muscle, so finer
contribution-weighting can come back later as data rather than a schema
change. Migration 7c4e2b9d1f30 builds the same shape on an existing
database; this file builds it on an empty one.
"""

from sqlalchemy.orm import Session

from app.infrastructure.exercise_models import (
    EquipmentModel,
    ExerciseModel,
    ExerciseMuscleModel,
    ExerciseTypeModel,
    MovementCategoryModel,
    MuscleModel,
    SetTypeModel,
    TempoModel,
)
from app.infrastructure.mesocycle_models import FinalWeekStrategyModel

# (name, muscle_group) of each top-level muscle an exercise can link to.
COARSE_MUSCLES = [
    ("Chest", "chest"), ("Back", "back"), ("Shoulders", "shoulders"),
    ("Biceps", "biceps"), ("Triceps", "triceps"), ("Core", "core"),
    ("Glutes", "glutes"), ("Quadriceps", "quadriceps"),
    ("Hamstrings", "hamstrings"), ("Calves", "calves"), ("Tibialis", "tibialis"),
    ("Full Body", "full_body"), ("Other", "other"),
]

# (name, muscle_group) of finer muscles, each a child of its group's
# top-level muscle. Not offered for linking yet.
GRANULAR_MUSCLES = [
    ("Upper Chest", "chest"), ("Mid Chest", "chest"), ("Lower Chest", "chest"),
    ("Lats", "back"), ("Traps", "back"), ("Rhomboids", "back"),
    ("Front Delts", "shoulders"), ("Lateral Delts", "shoulders"),
    ("Rear Delts", "shoulders"), ("Rotator Cuff", "shoulders"),
    ("Biceps Long Head", "biceps"), ("Biceps Short Head", "biceps"),
    ("Triceps Long Head", "triceps"), ("Triceps Lateral Head", "triceps"),
    ("Triceps Medial Head", "triceps"),
    ("Upper Abs", "core"), ("Lower Abs", "core"), ("Obliques", "core"),
    ("Glute Max", "glutes"), ("Glute Med", "glutes"), ("Glute Min", "glutes"),
    ("Rectus Femoris", "quadriceps"), ("Vastus Lateralis", "quadriceps"),
    ("Vastus Medialis", "quadriceps"),
    ("Biceps Femoris", "hamstrings"), ("Semitendinosus", "hamstrings"),
    ("Semimembranosus", "hamstrings"),
    ("Gastrocnemius", "calves"), ("Soleus", "calves"),
    ("Tibialis Anterior", "tibialis"),
]

EQUIPMENT = [
    "Barbell", "Dumbbell", "Cable Machine", "Machine", "Bodyweight",
    "Band", "Bosu", "Kettlebell", "Plate", "Sled", "Other",
]

SET_TYPES = [
    "warmup_set", "straight_set", "super_set", "circuit_set",
    "drop_set", "pyramid_set", "myo_rep_set",
]

TEMPOS = ["normal", "slow", "explosive", "paused"]

MOVEMENT_CATEGORIES = [
    "horizontal_push", "vertical_push", "horizontal_pull", "vertical_pull",
    "squat_knee_dominant", "squat_hip_dominant", "hip_extension",
    "knee_flexion", "other",
]

EXERCISE_TYPES = ["compound", "isolation", "warmup"]

# What the last week of a mesocycle does. "normal" was "none" before
# 2026-12 (renamed by migration b3f1c8a2d4e6); "strength_test" arrived with
# the M4b progression engine.
FINAL_WEEK_STRATEGIES = ["normal", "reduced_load", "rest", "strength_test"]

# (name, equipment, movement_category, exercise_type, [(muscle, contribution), ...])
# Contributions are the highest of the old granular values in each group,
# matching what migration 7c4e2b9d1f30 produces from the earlier seed.
EXERCISES = [
    (
        "Barbell Bench Press", "Barbell", "horizontal_push", "compound",
        [("Chest", 1.0), ("Shoulders", 0.4), ("Triceps", 0.4)],
    ),
    (
        "Incline Barbell Bench Press", "Barbell", "horizontal_push", "compound",
        [("Chest", 1.0), ("Shoulders", 0.5), ("Triceps", 0.3)],
    ),
    (
        "Barbell Back Squat", "Barbell", "squat_knee_dominant", "compound",
        [("Quadriceps", 1.0), ("Glutes", 0.5), ("Hamstrings", 0.3)],
    ),
    (
        "Lat Pulldown", "Cable Machine", "vertical_pull", "compound",
        [("Back", 1.0), ("Biceps", 0.4)],
    ),
    (
        "Dumbbell Bicep Curl", "Dumbbell", "other", "isolation",
        [("Biceps", 1.0)],
    ),
    (
        "Cable Lateral Raise", "Cable Machine", "other", "isolation",
        [("Shoulders", 1.0)],
    ),
    (
        "Cable Triceps Overhead Extension", "Cable Machine", "other", "isolation",
        [("Triceps", 1.0)],
    ),
    (
        "Band External Rotation", "Band", "other", "warmup",
        [("Shoulders", 1.0)],
    ),
]


def _ensure_named_rows(db: Session, model, names: list[str]) -> None:
    """Inserts only the names missing from this table, leaving existing
    rows (and their ids) untouched. Deliberately NOT 'if count == 0, add
    all' — that pattern silently skips new values on a table that already
    has SOME rows, which is exactly the bug that missed 'warmup' being
    added to exercise_types earlier in this project."""
    existing = {row.name for row in db.query(model).all()}
    db.add_all(model(name=n) for n in names if n not in existing)


def _ensure_muscles(db: Session) -> None:
    """Inserts missing muscles by name, and makes sure every finer muscle
    points at its group's top-level muscle."""
    existing = {m.name: m for m in db.query(MuscleModel).all()}
    for name, group in COARSE_MUSCLES:
        if name not in existing:
            existing[name] = MuscleModel(name=name, muscle_group=group)
            db.add(existing[name])
    db.flush()

    coarse_id_by_group = {group: existing[name].id for name, group in COARSE_MUSCLES}
    for name, group in GRANULAR_MUSCLES:
        muscle = existing.get(name)
        if muscle is None:
            db.add(MuscleModel(
                name=name, muscle_group=group, parent_muscle_id=coarse_id_by_group[group]
            ))
        elif muscle.parent_muscle_id is None:
            muscle.parent_muscle_id = coarse_id_by_group[group]


def seed(db: Session) -> None:
    _ensure_muscles(db)
    _ensure_named_rows(db, EquipmentModel, EQUIPMENT)
    _ensure_named_rows(db, SetTypeModel, SET_TYPES)
    _ensure_named_rows(db, TempoModel, TEMPOS)
    _ensure_named_rows(db, MovementCategoryModel, MOVEMENT_CATEGORIES)
    _ensure_named_rows(db, ExerciseTypeModel, EXERCISE_TYPES)
    _ensure_named_rows(db, FinalWeekStrategyModel, FINAL_WEEK_STRATEGIES)

    db.commit()

    if db.query(ExerciseModel).count() > 0:
        return

    muscles_by_name = {m.name: m for m in db.query(MuscleModel).all()}
    equipment_by_name = {e.name: e for e in db.query(EquipmentModel).all()}
    categories_by_name = {c.name: c for c in db.query(MovementCategoryModel).all()}
    types_by_name = {t.name: t for t in db.query(ExerciseTypeModel).all()}

    for name, equipment_name, category_name, type_name, muscle_contributions in EXERCISES:
        exercise = ExerciseModel(
            name=name,
            equipment_id=equipment_by_name[equipment_name].id,
            movement_category_id=categories_by_name[category_name].id,
            exercise_type_id=types_by_name[type_name].id,
        )
        db.add(exercise)
        db.flush()

        for muscle_name, contribution in muscle_contributions:
            db.add(ExerciseMuscleModel(
                exercise_id=exercise.id,
                muscle_id=muscles_by_name[muscle_name].id,
                contribution=contribution,
            ))

    db.commit()
