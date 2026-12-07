"""
SQLAlchemy model for each athlete's own gym weights: the ladders of loadable
weights described in app/domain/loading.py, stored as tiers.

An athlete with no rows for an equipment type uses that type's default
ladder, so the table starts empty and only holds what athletes change.
Weights are exact decimals (NUMERIC), not floats, because the ladder
arithmetic must be exact; see app/domain/loading.py.
"""

from decimal import Decimal

from sqlalchemy import ForeignKey, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.database import Base
from app.infrastructure.exercise_models import EquipmentModel


class GymWeightTierModel(Base):
    """One tier of an athlete's ladder for one type of equipment: from
    `from_weight` kg, every `step` kg, until the athlete's next tier for
    that equipment starts."""

    __tablename__ = "gym_weight_tiers"
    # Also the index for "this athlete's tiers", since athlete_id leads it.
    __table_args__ = (UniqueConstraint("athlete_id", "equipment_id", "from_weight"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # CASCADE: an athlete's settings go with their account.
    athlete_id: Mapped[int] = mapped_column(ForeignKey("athletes.id", ondelete="CASCADE"))
    equipment_id: Mapped[int] = mapped_column(ForeignKey("equipment.id"))
    from_weight: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    step: Mapped[Decimal] = mapped_column(Numeric(6, 2))

    equipment: Mapped[EquipmentModel] = relationship()
