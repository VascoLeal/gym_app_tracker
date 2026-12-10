"""
Idempotent seed data. Safe to run repeatedly — checks for existing rows
before inserting.

The exercises are a starting library of common ones; athletes add their
own in the app.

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
# The library a new database starts with. Contributions are a model, not a
# measurement (constitution §4): 1.0 for the muscle the exercise is for, 0.5
# for a helper doing a big share of the work, 0.3 for a smaller share.
#
# The first eight were the original examples. Their 0.4s are the highest of
# the old granular values in each group, as migration 7c4e2b9d1f30 produced.
# The rest arrived in N4 (2026-12-09), and migration 6412c8c1506d adds them
# to databases that already had a library. seed() adds exercises only to an
# empty library, so a database that has one gets new exercises only through
# a migration: tests/test_library_additions.py fails if one is added here
# without a migration.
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
    # Chest
    (
        "Dumbbell Bench Press", "Dumbbell", "horizontal_push", "compound",
        [("Chest", 1.0), ("Triceps", 0.5), ("Shoulders", 0.3)],
    ),
    (
        "Incline Dumbbell Bench Press", "Dumbbell", "horizontal_push", "compound",
        [("Chest", 1.0), ("Shoulders", 0.5), ("Triceps", 0.3)],
    ),
    (
        "Machine Chest Press", "Machine", "horizontal_push", "compound",
        [("Chest", 1.0), ("Triceps", 0.5), ("Shoulders", 0.3)],
    ),
    ("Cable Fly", "Cable Machine", "other", "isolation", [("Chest", 1.0)]),
    ("Pec Deck", "Machine", "other", "isolation", [("Chest", 1.0)]),
    (
        "Push-up", "Bodyweight", "horizontal_push", "compound",
        [("Chest", 1.0), ("Triceps", 0.5), ("Shoulders", 0.3)],
    ),
    (
        "Dip", "Bodyweight", "vertical_push", "compound",
        [("Chest", 1.0), ("Triceps", 0.5), ("Shoulders", 0.3)],
    ),
    # Back
    (
        "Barbell Row", "Barbell", "horizontal_pull", "compound",
        [("Back", 1.0), ("Biceps", 0.5), ("Shoulders", 0.3)],
    ),
    (
        "One-Arm Dumbbell Row", "Dumbbell", "horizontal_pull", "compound",
        [("Back", 1.0), ("Biceps", 0.5), ("Shoulders", 0.3)],
    ),
    (
        "Seated Cable Row", "Cable Machine", "horizontal_pull", "compound",
        [("Back", 1.0), ("Biceps", 0.5), ("Shoulders", 0.3)],
    ),
    (
        "Chest-Supported Machine Row", "Machine", "horizontal_pull", "compound",
        [("Back", 1.0), ("Biceps", 0.5), ("Shoulders", 0.3)],
    ),
    (
        "Pull-up", "Bodyweight", "vertical_pull", "compound",
        [("Back", 1.0), ("Biceps", 0.5)],
    ),
    (
        "Chin-up", "Bodyweight", "vertical_pull", "compound",
        [("Back", 1.0), ("Biceps", 0.5)],
    ),
    (
        "Straight-Arm Cable Pulldown", "Cable Machine", "vertical_pull", "isolation",
        [("Back", 1.0)],
    ),
    # Shoulders
    (
        "Barbell Overhead Press", "Barbell", "vertical_push", "compound",
        [("Shoulders", 1.0), ("Triceps", 0.5)],
    ),
    (
        "Seated Dumbbell Shoulder Press", "Dumbbell", "vertical_push", "compound",
        [("Shoulders", 1.0), ("Triceps", 0.5)],
    ),
    (
        "Machine Shoulder Press", "Machine", "vertical_push", "compound",
        [("Shoulders", 1.0), ("Triceps", 0.5)],
    ),
    ("Dumbbell Lateral Raise", "Dumbbell", "other", "isolation", [("Shoulders", 1.0)]),
    (
        "Reverse Pec Deck", "Machine", "other", "isolation",
        [("Shoulders", 1.0), ("Back", 0.3)],
    ),
    (
        "Face Pull", "Cable Machine", "horizontal_pull", "isolation",
        [("Shoulders", 1.0), ("Back", 0.3)],
    ),
    # Biceps
    ("EZ-Bar Curl", "Barbell", "other", "isolation", [("Biceps", 1.0)]),
    ("Hammer Curl", "Dumbbell", "other", "isolation", [("Biceps", 1.0)]),
    ("Incline Dumbbell Curl", "Dumbbell", "other", "isolation", [("Biceps", 1.0)]),
    ("Machine Preacher Curl", "Machine", "other", "isolation", [("Biceps", 1.0)]),
    ("Cable Curl", "Cable Machine", "other", "isolation", [("Biceps", 1.0)]),
    # Triceps
    ("Cable Triceps Pushdown", "Cable Machine", "other", "isolation", [("Triceps", 1.0)]),
    ("EZ-Bar Skull Crusher", "Barbell", "other", "isolation", [("Triceps", 1.0)]),
    (
        "Close-Grip Bench Press", "Barbell", "horizontal_push", "compound",
        [("Triceps", 1.0), ("Chest", 0.5), ("Shoulders", 0.3)],
    ),
    (
        "Overhead Dumbbell Triceps Extension", "Dumbbell", "other", "isolation",
        [("Triceps", 1.0)],
    ),
    # Quadriceps
    (
        "Leg Press", "Machine", "squat_knee_dominant", "compound",
        [("Quadriceps", 1.0), ("Glutes", 0.5)],
    ),
    (
        "Hack Squat", "Machine", "squat_knee_dominant", "compound",
        [("Quadriceps", 1.0), ("Glutes", 0.5)],
    ),
    ("Leg Extension", "Machine", "other", "isolation", [("Quadriceps", 1.0)]),
    (
        "Bulgarian Split Squat", "Dumbbell", "squat_knee_dominant", "compound",
        [("Quadriceps", 1.0), ("Glutes", 0.5)],
    ),
    (
        "Dumbbell Walking Lunge", "Dumbbell", "squat_knee_dominant", "compound",
        [("Quadriceps", 1.0), ("Glutes", 0.5)],
    ),
    (
        "Goblet Squat", "Dumbbell", "squat_knee_dominant", "compound",
        [("Quadriceps", 1.0), ("Glutes", 0.5)],
    ),
    # Hamstrings and glutes
    (
        "Barbell Deadlift", "Barbell", "squat_hip_dominant", "compound",
        [("Glutes", 1.0), ("Hamstrings", 0.5), ("Back", 0.5), ("Quadriceps", 0.3)],
    ),
    (
        "Romanian Deadlift", "Barbell", "squat_hip_dominant", "compound",
        [("Hamstrings", 1.0), ("Glutes", 0.5), ("Back", 0.3)],
    ),
    ("Lying Leg Curl", "Machine", "knee_flexion", "isolation", [("Hamstrings", 1.0)]),
    ("Seated Leg Curl", "Machine", "knee_flexion", "isolation", [("Hamstrings", 1.0)]),
    (
        "Barbell Hip Thrust", "Barbell", "hip_extension", "compound",
        [("Glutes", 1.0), ("Hamstrings", 0.3)],
    ),
    ("Hip Abduction Machine", "Machine", "other", "isolation", [("Glutes", 1.0)]),
    (
        "45° Back Extension", "Bodyweight", "hip_extension", "compound",
        [("Glutes", 1.0), ("Hamstrings", 0.5), ("Back", 0.3)],
    ),
    # Calves
    ("Standing Calf Raise", "Machine", "other", "isolation", [("Calves", 1.0)]),
    ("Seated Calf Raise", "Machine", "other", "isolation", [("Calves", 1.0)]),
    # Core
    ("Cable Crunch", "Cable Machine", "other", "isolation", [("Core", 1.0)]),
    ("Hanging Leg Raise", "Bodyweight", "other", "isolation", [("Core", 1.0)]),
    ("Ab Wheel Rollout", "Bodyweight", "other", "isolation", [("Core", 1.0)]),
    # Warm-up
    (
        "Band Pull-Apart", "Band", "other", "warmup",
        [("Shoulders", 1.0), ("Back", 0.3)],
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

    # One flush for the whole library: every test seeds a new database.
    db.add_all(
        ExerciseModel(
            name=name,
            equipment_id=equipment_by_name[equipment_name].id,
            movement_category_id=categories_by_name[category_name].id,
            exercise_type_id=types_by_name[type_name].id,
            muscle_links=[
                ExerciseMuscleModel(
                    muscle_id=muscles_by_name[muscle_name].id, contribution=contribution
                )
                for muscle_name, contribution in muscle_contributions
            ],
        )
        for name, equipment_name, category_name, type_name, muscle_contributions in EXERCISES
    )
    db.commit()
