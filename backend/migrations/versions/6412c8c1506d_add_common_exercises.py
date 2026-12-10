"""add 48 common exercises to a library that already has exercises (N4)

D1 of docs/feedback/2026-12-08-testing-feedback.md. The seed adds its
exercises only to an empty library, so exercises added to it later never
reach a database that already had some, production's included. This
migration adds the 48 once:

- A name already in the library is skipped, compared ignoring case, spaces
  and punctuation, so "Push-up", "push up" and "Pushup" count as one
  exercise. An exercise the athlete already added under one of these names
  stays exactly as they made it.
- An empty library is left alone. That's a new database, and the seed,
  which runs after the migrations, adds the whole list to it.
- Every equipment, movement, exercise type and muscle the list names must
  already exist; the seed has made sure of that on every deploy since M0.
  If one is missing, the migration stops before adding anything, so the
  deploy fails instead of adding part of the list.

Running once is the point: an athlete can rename these exercises, and a
seed that added missing names on every deploy would bring a renamed one
back under its old name.

The list is written out here rather than imported from the seed, because a
migration must keep meaning the same thing after the app code changes.
tests/test_library_additions.py checks that it matches the seed's.

The previous version reads the new rows like any other exercise. Downgrading
leaves them in place: by then they may be in someone's plans.

Revision ID: 6412c8c1506d
Revises: e5c9a1f3b7d2
Create Date: 2026-12-09
"""
import logging
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "6412c8c1506d"
down_revision: Union[str, Sequence[str], None] = "e5c9a1f3b7d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

log = logging.getLogger("alembic.runtime.migration")

# (name, equipment, movement_category, exercise_type, [(muscle, contribution), ...])
# Contributions are a model, not a measurement (constitution §4): 1.0 for the
# muscle the exercise is for, 0.5 for a helper doing a big share of the work,
# 0.3 for a smaller share.
EXERCISES = [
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

_exercises = sa.table(
    "exercises",
    sa.column("id", sa.Integer),
    sa.column("name", sa.String),
    sa.column("description", sa.Text),
    sa.column("equipment_id", sa.Integer),
    sa.column("movement_category_id", sa.Integer),
    sa.column("exercise_type_id", sa.Integer),
    sa.column("notes", sa.Text),
)
_exercise_muscles = sa.table(
    "exercise_muscles",
    sa.column("exercise_id", sa.Integer),
    sa.column("muscle_id", sa.Integer),
    sa.column("contribution", sa.Float),
)


def name_key(name: str) -> str:
    """What two names must share to count as the same exercise: their letters
    and digits, ignoring case. "Push-up", "push up" and "Pushup" all give
    "pushup"."""
    return "".join(ch for ch in name.casefold() if ch.isalnum())


def _ids_by_name(connection, table_name: str) -> dict[str, int]:
    table = sa.table(table_name, sa.column("id"), sa.column("name"))
    return {row.name: row.id for row in connection.execute(sa.select(table.c.id, table.c.name))}


def _coarse_muscle_ids(connection) -> dict[str, int]:
    """Exercises link to top-level muscles only (M2)."""
    muscles = sa.table("muscles", sa.column("id"), sa.column("name"), sa.column("parent_muscle_id"))
    query = sa.select(muscles.c.id, muscles.c.name).where(muscles.c.parent_muscle_id.is_(None))
    return {row.name: row.id for row in connection.execute(query)}


def add_missing_exercises(connection) -> tuple[list[str], list[str]]:
    """Adds each listed exercise whose name isn't in the library yet, and
    returns the names (added, skipped). Separate from upgrade() so the tests
    can run it on a database of their own."""
    existing = [row.name for row in connection.execute(sa.select(_exercises.c.name))]
    if not existing:
        return [], []
    taken = {name_key(name) for name in existing}
    missing = [entry for entry in EXERCISES if name_key(entry[0]) not in taken]
    skipped = [entry[0] for entry in EXERCISES if name_key(entry[0]) in taken]

    equipment = _ids_by_name(connection, "equipment")
    categories = _ids_by_name(connection, "movement_categories")
    types = _ids_by_name(connection, "exercise_types")
    muscles = _coarse_muscle_ids(connection)

    # Every name is checked before anything is added.
    unknown = set()
    for _, equipment_name, category, exercise_type, links in missing:
        if equipment_name not in equipment:
            unknown.add(f"equipment {equipment_name!r}")
        if category not in categories:
            unknown.add(f"movement {category!r}")
        if exercise_type not in types:
            unknown.add(f"exercise type {exercise_type!r}")
        unknown.update(f"muscle {muscle!r}" for muscle, _ in links if muscle not in muscles)
    if unknown:
        raise RuntimeError(
            "Can't add the new exercises, because the library has no "
            + ", ".join(sorted(unknown))
            + ". Nothing was added."
        )

    for name, equipment_name, category, exercise_type, links in missing:
        exercise_id = connection.execute(
            _exercises.insert()
            .values(
                name=name,
                description="",
                equipment_id=equipment[equipment_name],
                movement_category_id=categories[category],
                exercise_type_id=types[exercise_type],
                notes="",
            )
            .returning(_exercises.c.id)
        ).scalar_one()
        connection.execute(
            _exercise_muscles.insert(),
            [
                {"exercise_id": exercise_id, "muscle_id": muscles[muscle], "contribution": share}
                for muscle, share in links
            ],
        )
    return [entry[0] for entry in missing], skipped


def upgrade() -> None:
    added, skipped = add_missing_exercises(op.get_bind())
    if not (added or skipped):
        log.info("The library is empty, so the seed adds every exercise.")
    elif skipped:
        log.info("Added %d exercises; already in the library: %s.", len(added), ", ".join(skipped))
    else:
        log.info("Added %d exercises.", len(added))


def downgrade() -> None:
    """Leaves the exercises in place: by then they may be in someone's plans,
    and the previous version reads them like any other exercise."""
