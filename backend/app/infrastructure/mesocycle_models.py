"""
SQLAlchemy ORM models: Mesocycle (athlete-owned, no Program layer) down
through SetPrescription.

final_week_strategy (called deload_strategy until 2026-12) is a reference
table (like set_types/tempos/etc.) because it's genuinely expected to grow:
strength_test arrived with M4b, and the author has mentioned a "prehab"
option. It was renamed because not every final week is a deload. status is
a plain validated string, NOT a reference table: every new status value
would require new application code to handle its transitions anyway, so
a table wouldn't buy the same code-free extensibility it does for content
like equipment or set types.
"""

from sqlalchemy import Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.database import Base
from app.infrastructure.exercise_models import ExerciseModel, SetTypeModel, TempoModel
from app.infrastructure.models import AthleteModel


class FinalWeekStrategyModel(Base):
    """normal / reduced_load / rest / strength_test: what the mesocycle's last
    week does (docs/progression-engine.md §7)."""

    __tablename__ = "final_week_strategies"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)


class MesocycleModel(Base):
    __tablename__ = "mesocycles"

    id: Mapped[int] = mapped_column(primary_key=True)
    athlete_id: Mapped[int] = mapped_column(ForeignKey("athletes.id"))
    name: Mapped[str] = mapped_column(String(200))
    number_of_weeks: Mapped[int] = mapped_column(Integer)
    final_week_strategy_id: Mapped[int] = mapped_column(ForeignKey("final_week_strategies.id"))
    status: Mapped[str] = mapped_column(String(20), default="active")
    sessions_completed: Mapped[int] = mapped_column(Integer, default=0)
    # Where this draft sits in the athlete's list of drafts on Home; the
    # lowest number is "up next". Only meaningful while status is draft.
    draft_position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    athlete: Mapped[AthleteModel] = relationship()
    final_week_strategy: Mapped[FinalWeekStrategyModel] = relationship()
    weeks: Mapped[list["WeekModel"]] = relationship(
        back_populates="mesocycle", cascade="all, delete-orphan",
        order_by="WeekModel.week_number",
    )
    workout_templates: Mapped[list["WorkoutTemplateModel"]] = relationship(
        back_populates="mesocycle", cascade="all, delete-orphan",
        order_by="WorkoutTemplateModel.order_in_split",
    )


class WeekModel(Base):
    __tablename__ = "weeks"
    __table_args__ = (UniqueConstraint("mesocycle_id", "week_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    mesocycle_id: Mapped[int] = mapped_column(ForeignKey("mesocycles.id", ondelete="CASCADE"))
    week_number: Mapped[int] = mapped_column(Integer)
    is_deload: Mapped[bool] = mapped_column(default=False)
    target_rpe: Mapped[float | None] = mapped_column(Float, nullable=True)

    mesocycle: Mapped[MesocycleModel] = relationship(back_populates="weeks")


class WorkoutTemplateModel(Base):
    __tablename__ = "workout_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    mesocycle_id: Mapped[int] = mapped_column(ForeignKey("mesocycles.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    order_in_split: Mapped[int] = mapped_column(Integer)

    mesocycle: Mapped[MesocycleModel] = relationship(
        back_populates="workout_templates"
    )
    exercises: Mapped[list["TemplateExerciseModel"]] = relationship(
        back_populates="workout_template", cascade="all, delete-orphan",
        order_by="TemplateExerciseModel.order_in_workout",
    )


class TemplateExerciseModel(Base):
    __tablename__ = "template_exercises"

    id: Mapped[int] = mapped_column(primary_key=True)
    workout_template_id: Mapped[int] = mapped_column(
        ForeignKey("workout_templates.id", ondelete="CASCADE")
    )
    exercise_id: Mapped[int] = mapped_column(ForeignKey("exercises.id"))
    order_in_workout: Mapped[int] = mapped_column(Integer)

    workout_template: Mapped[WorkoutTemplateModel] = relationship(
        back_populates="exercises"
    )
    exercise: Mapped[ExerciseModel] = relationship()


class ExercisePrescriptionModel(Base):
    __tablename__ = "exercise_prescriptions"
    __table_args__ = (UniqueConstraint("template_exercise_id", "week_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    template_exercise_id: Mapped[int] = mapped_column(
        ForeignKey("template_exercises.id", ondelete="CASCADE")
    )
    week_id: Mapped[int] = mapped_column(ForeignKey("weeks.id", ondelete="CASCADE"))
    notes: Mapped[str] = mapped_column(Text, default="")
    # Who owns this exercise-week's plan: "athlete", "projected" or "adjusted"
    # (app/domain/progression.py, Source). The progression engine rewrites
    # only the weeks it owns. The server default keeps rows inserted by a
    # version that doesn't know this column the athlete's.
    source: Mapped[str] = mapped_column(String(20), default="athlete", server_default="athlete")
    # The engine's explanation of its numbers, in plain words. None for a week
    # the athlete owns; their own words go in notes.
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    template_exercise: Mapped[TemplateExerciseModel] = relationship()
    week: Mapped[WeekModel] = relationship()
    sets: Mapped[list["SetPrescriptionModel"]] = relationship(
        back_populates="exercise_prescription", cascade="all, delete-orphan",
        order_by="SetPrescriptionModel.set_number",
    )


class SetPrescriptionModel(Base):
    __tablename__ = "set_prescriptions"
    __table_args__ = (UniqueConstraint("exercise_prescription_id", "set_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    exercise_prescription_id: Mapped[int] = mapped_column(
        ForeignKey("exercise_prescriptions.id", ondelete="CASCADE")
    )
    set_number: Mapped[int] = mapped_column(Integer)
    set_type_id: Mapped[int] = mapped_column(ForeignKey("set_types.id"))
    tempo_id: Mapped[int] = mapped_column(ForeignKey("tempos.id"))
    rep_range_min: Mapped[int] = mapped_column(Integer)
    rep_range_max: Mapped[int] = mapped_column(Integer)
    target_weight: Mapped[float | None] = mapped_column(Float, nullable=True)

    exercise_prescription: Mapped[ExercisePrescriptionModel] = relationship(
        back_populates="sets"
    )
    set_type: Mapped[SetTypeModel] = relationship()
    tempo: Mapped[TempoModel] = relationship()
