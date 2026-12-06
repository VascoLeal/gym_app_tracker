"""
SQLAlchemy ORM models for the exercise library.

Muscle, Equipment, SetType, Tempo, MovementCategory, and ExerciseType are
ALL reference tables now (not Python enums) — see docs/project-brief.md's
decisions log for why movement_category/exercise_type moved from enums to
tables. The pattern is now uniform: every one of these grows by adding a
row, never by shipping code.
"""

from sqlalchemy import Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.database import Base


class MuscleModel(Base):
    """Exercises link to top-level muscles (parent_muscle_id is NULL):
    Chest, Back, Shoulders and so on. Finer muscles (Upper Chest, Lats, ...)
    are child rows of those. They're kept but not offered yet, so finer
    contribution-weighting can come back by linking to them, with no
    migration. See docs/constitution.md §3."""

    __tablename__ = "muscles"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    # The group a muscle belongs to (e.g. "chest" for both Chest and Upper Chest).
    muscle_group: Mapped[str] = mapped_column(String(100))
    parent_muscle_id: Mapped[int | None] = mapped_column(
        ForeignKey("muscles.id"), nullable=True
    )


class EquipmentModel(Base):
    __tablename__ = "equipment"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)


class SetTypeModel(Base):
    __tablename__ = "set_types"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)


class TempoModel(Base):
    __tablename__ = "tempos"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)


class MovementCategoryModel(Base):
    __tablename__ = "movement_categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)


class ExerciseTypeModel(Base):
    __tablename__ = "exercise_types"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)


class ExerciseModel(Base):
    __tablename__ = "exercises"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    equipment_id: Mapped[int] = mapped_column(ForeignKey("equipment.id"))
    movement_category_id: Mapped[int] = mapped_column(
        ForeignKey("movement_categories.id")
    )
    exercise_type_id: Mapped[int] = mapped_column(ForeignKey("exercise_types.id"))
    notes: Mapped[str] = mapped_column(Text, default="")

    equipment: Mapped[EquipmentModel] = relationship()
    movement_category: Mapped[MovementCategoryModel] = relationship()
    exercise_type: Mapped[ExerciseTypeModel] = relationship()
    muscle_links: Mapped[list["ExerciseMuscleModel"]] = relationship(
        back_populates="exercise", cascade="all, delete-orphan"
    )


class ExerciseMuscleModel(Base):
    """Many-to-many Exercise<->Muscle, carrying a numeric contribution
    weight rather than a primary/secondary category — see domain/exercise.py."""

    __tablename__ = "exercise_muscles"
    __table_args__ = (UniqueConstraint("exercise_id", "muscle_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    exercise_id: Mapped[int] = mapped_column(ForeignKey("exercises.id"))
    muscle_id: Mapped[int] = mapped_column(ForeignKey("muscles.id"))
    contribution: Mapped[float] = mapped_column(Float)

    exercise: Mapped[ExerciseModel] = relationship(back_populates="muscle_links")
    muscle: Mapped[MuscleModel] = relationship()
