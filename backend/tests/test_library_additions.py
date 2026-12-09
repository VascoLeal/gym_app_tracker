"""N4's exercises (D1 in docs/feedback/2026-12-08-testing-feedback.md): the
list itself, and migration 6412c8c1506d, which adds it to libraries that
already have exercises."""

import importlib.util
import re
from collections import Counter
from pathlib import Path

import pytest
from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.infrastructure.database import Base
from app.infrastructure.exercise_models import (
    EquipmentModel,
    ExerciseModel,
    ExerciseMuscleModel,
)
from app.infrastructure.seed_data import (
    COARSE_MUSCLES,
    EQUIPMENT,
    EXERCISE_TYPES,
    EXERCISES,
    MOVEMENT_CATEGORIES,
    seed,
)

MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "migrations" / "versions" / "6412c8c1506d_add_common_exercises.py"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location("migration_6412c8c1506d", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


n4 = _load_migration()
ADDED = [entry[0] for entry in n4.EXERCISES]

# The seed's exercises before N4. A database created before then got these
# from the seed, and gets later ones only through migrations.
LIBRARY_BEFORE_N4 = {
    "Barbell Bench Press", "Incline Barbell Bench Press", "Barbell Back Squat",
    "Lat Pulldown", "Dumbbell Bicep Curl", "Cable Lateral Raise",
    "Cable Triceps Overhead Extension", "Band External Rotation",
}


# --- The list ---------------------------------------------------------------


def test_every_seeded_exercise_also_reaches_databases_that_already_had_a_library():
    """seed() adds exercises only to an empty library, so an exercise added
    to the seed alone would reach new databases only: finding 3 of the
    2026-12-08 feedback. A later addition needs a migration like
    6412c8c1506d, and its names added here."""
    assert {entry[0] for entry in EXERCISES} == LIBRARY_BEFORE_N4 | set(ADDED)


def test_the_migration_and_the_seed_describe_each_exercise_the_same_way():
    seeded = {entry[0]: entry for entry in EXERCISES}
    for entry in n4.EXERCISES:
        assert seeded[entry[0]] == entry


def test_the_list_only_names_rows_the_seed_has_always_created():
    """The seed has created these on every deploy since M0, so the
    migration finds every one of them in production."""
    coarse = {name for name, _ in COARSE_MUSCLES}
    for name, equipment, category, exercise_type, links in n4.EXERCISES:
        assert equipment in EQUIPMENT, name
        assert category in MOVEMENT_CATEGORIES, name
        assert exercise_type in EXERCISE_TYPES, name
        assert {muscle for muscle, _ in links} <= coarse, name


def test_each_new_exercise_has_one_main_muscle_and_only_the_editors_contributions():
    """1.0, 0.5 and 0.3 are the exercise editor's Primary, Secondary and
    Tertiary, so none of these shows as "Custom"."""
    for name, *_, links in n4.EXERCISES:
        muscles = [muscle for muscle, _ in links]
        shares = [share for _, share in links]
        assert len(set(muscles)) == len(muscles), name
        assert set(shares) <= {1.0, 0.5, 0.3}, name
        assert shares.count(1.0) == 1, name


def test_no_two_names_differ_only_in_case_spaces_or_punctuation():
    keys = [n4.name_key(entry[0]) for entry in EXERCISES]
    assert len(set(keys)) == len(keys)


def test_every_trained_muscle_is_the_main_one_of_at_least_two_exercises():
    """Tibialis has none yet; Full Body and Other are catch-alls."""
    main = Counter(muscle for *_, links in EXERCISES for muscle, share in links if share == 1.0)
    for name, _ in COARSE_MUSCLES:
        if name not in {"Tibialis", "Full Body", "Other"}:
            assert main[name] >= 2, name


# --- The migration ----------------------------------------------------------


@pytest.fixture()
def engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return engine


def _library_before_n4(engine, own_names=()):
    """A database as N4 finds one: seeded before N4, plus any exercises the
    athlete added themselves, each training Chest at 0.7."""
    with Session(engine) as db:
        seed(db)
        for exercise in db.scalars(select(ExerciseModel).where(ExerciseModel.name.in_(ADDED))):
            db.delete(exercise)
        db.flush()
        bench = db.scalar(select(ExerciseModel).where(ExerciseModel.name == "Barbell Bench Press"))
        chest_id = next(link.muscle_id for link in bench.muscle_links if link.contribution == 1.0)
        db.add_all(
            ExerciseModel(
                name=name,
                notes="The athlete's own",
                equipment_id=bench.equipment_id,
                movement_category_id=bench.movement_category_id,
                exercise_type_id=bench.exercise_type_id,
                muscle_links=[ExerciseMuscleModel(muscle_id=chest_id, contribution=0.7)],
            )
            for name in own_names
        )
        db.commit()


def _library(engine) -> dict[str, tuple]:
    """Every exercise as the app shows it."""
    with Session(engine) as db:
        return {
            exercise.name: (
                exercise.equipment.name,
                exercise.movement_category.name,
                exercise.exercise_type.name,
                exercise.notes,
                sorted((link.muscle.name, link.contribution) for link in exercise.muscle_links),
            )
            for exercise in db.scalars(select(ExerciseModel))
        }


def _count(connection) -> int:
    return connection.scalar(select(func.count()).select_from(ExerciseModel))


def test_a_library_from_before_n4_ends_up_as_a_new_database_starts():
    old = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(old)
    _library_before_n4(old)
    with old.begin() as connection:
        added, skipped = n4.add_missing_exercises(connection)
    assert (added, skipped) == (ADDED, [])

    new = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(new)
    with Session(new) as db:
        seed(db)

    assert _library(old) == _library(new)
    assert len(_library(old)) == len(LIBRARY_BEFORE_N4) + len(ADDED)


def test_a_name_already_in_the_library_is_skipped_whatever_its_case_spaces_or_punctuation(engine):
    own = ["push up", "LEG  PRESS", "Pullup", "45 back extension"]
    _library_before_n4(engine, own)

    with engine.begin() as connection:
        added, skipped = n4.add_missing_exercises(connection)

    assert skipped == ["Push-up", "Pull-up", "Leg Press", "45° Back Extension"]
    assert added == [name for name in ADDED if name not in skipped]
    library = _library(engine)
    for name in skipped:
        assert name not in library
    for name in own:  # exactly as the athlete made them
        assert library[name][3:] == ("The athlete's own", [("Chest", 0.7)])


def test_an_empty_library_is_left_for_the_seed(engine):
    """A new database, in Render's order: migrations, then the seed. Its
    reference rows don't exist yet when the migration runs."""
    with engine.begin() as connection:
        assert n4.add_missing_exercises(connection) == ([], [])
        assert _count(connection) == 0

    with Session(engine) as db:
        seed(db)
    assert len(_library(engine)) == len(EXERCISES)


def test_a_second_run_adds_nothing(engine):
    _library_before_n4(engine)
    with engine.begin() as connection:
        n4.add_missing_exercises(connection)
    with engine.begin() as connection:
        assert n4.add_missing_exercises(connection) == ([], ADDED)
        assert _count(connection) == len(LIBRARY_BEFORE_N4) + len(ADDED)


def test_a_missing_reference_row_stops_it_before_anything_is_added(engine):
    _library_before_n4(engine)
    with Session(engine) as db:
        db.execute(delete(EquipmentModel).where(EquipmentModel.name == "Bodyweight"))
        db.commit()

    with engine.connect() as connection:  # never committed, so anything added stays visible
        with pytest.raises(
            RuntimeError,
            match=re.escape("the library has no equipment 'Bodyweight'. Nothing was added."),
        ):
            n4.add_missing_exercises(connection)
        assert _count(connection) == len(LIBRARY_BEFORE_N4)
