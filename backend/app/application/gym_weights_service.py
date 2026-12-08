"""Each athlete's gym weights: the ladder of loadable weights for every type of
equipment, either their own or the default (docs/progression-engine.md §4).

The progression engine works out every weight on these ladders, so saving or
resetting one reruns it for the exercises using that equipment (§9), in the
same transaction as the change.
"""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.application.progression_service import replan_equipment
from app.domain.loading import Ladder, Tier, athlete_ladder, default_ladder
from app.infrastructure.exercise_models import EquipmentModel
from app.infrastructure.gym_weight_models import GymWeightTierModel


class UnknownEquipment(Exception):
    pass


@dataclass(frozen=True)
class EquipmentLadder:
    equipment_name: str
    ladder: Ladder
    is_default: bool  # True when the athlete hasn't set this equipment's weights


def _equipment(db: Session, equipment_name: str) -> EquipmentModel:
    equipment = db.query(EquipmentModel).filter(EquipmentModel.name == equipment_name).first()
    if equipment is None:
        raise UnknownEquipment(equipment_name)
    return equipment


def _entry(equipment: EquipmentModel, rows: list[GymWeightTierModel]) -> EquipmentLadder:
    tiers = [Tier(row.from_weight, row.step) for row in rows]
    return EquipmentLadder(equipment.name, athlete_ladder(equipment.name, tiers), is_default=not rows)


def _rows(db: Session, athlete_id: int, equipment_id: int | None = None):
    query = db.query(GymWeightTierModel).filter(GymWeightTierModel.athlete_id == athlete_id)
    if equipment_id is not None:
        query = query.filter(GymWeightTierModel.equipment_id == equipment_id)
    return query


def list_gym_weights(db: Session, athlete_id: int) -> list[EquipmentLadder]:
    """Every type of equipment, in the order the seed lists them."""
    rows_by_equipment: dict[int, list[GymWeightTierModel]] = {}
    for row in _rows(db, athlete_id):
        rows_by_equipment.setdefault(row.equipment_id, []).append(row)
    equipment = db.query(EquipmentModel).order_by(EquipmentModel.id).all()
    return [_entry(eq, rows_by_equipment.get(eq.id, [])) for eq in equipment]


def get_gym_weights(db: Session, athlete_id: int, equipment_name: str) -> EquipmentLadder:
    equipment = _equipment(db, equipment_name)
    return _entry(equipment, _rows(db, athlete_id, equipment.id).all())


def save_gym_weights(
    db: Session, athlete_id: int, equipment_name: str, tiers: list[Tier]
) -> EquipmentLadder:
    """Replaces the athlete's tiers for one type of equipment. Raises
    InvalidLadder, with a message for the athlete, if they don't make a
    ladder."""
    equipment = _equipment(db, equipment_name)
    ladder = Ladder(tuple(tiers))
    # A bulk DELETE runs straight away. Deleting the rows one by one through the
    # session would leave the deletes until after the inserts at flush time,
    # and a tier that keeps its starting weight would then break the unique
    # constraint.
    _rows(db, athlete_id, equipment.id).delete(synchronize_session=False)
    db.add_all(
        GymWeightTierModel(
            athlete_id=athlete_id, equipment_id=equipment.id, from_weight=tier.start, step=tier.step
        )
        for tier in ladder.tiers
    )
    replan_equipment(db, athlete_id, equipment.id)
    db.commit()
    return EquipmentLadder(equipment.name, ladder, is_default=False)


def reset_gym_weights(db: Session, athlete_id: int, equipment_name: str) -> EquipmentLadder:
    """Goes back to the default ladder for one type of equipment."""
    equipment = _equipment(db, equipment_name)
    _rows(db, athlete_id, equipment.id).delete(synchronize_session=False)
    replan_equipment(db, athlete_id, equipment.id)
    db.commit()
    return EquipmentLadder(equipment.name, default_ladder(equipment.name), is_default=True)
