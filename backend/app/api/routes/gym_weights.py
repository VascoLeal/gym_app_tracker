"""The logged-in athlete's gym weights: the weights their gym has, per type of
equipment (docs/progression-engine.md §4). Every route reads and writes only
the caller's own settings, taken from the login token."""

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_athlete
from app.api.schemas import GymWeightsRequest, GymWeightsResponse, GymWeightTierResponse
from app.application.gym_weights_service import (
    EquipmentLadder,
    UnknownEquipment,
    list_gym_weights,
    reset_gym_weights,
    save_gym_weights,
)
from app.domain.loading import InvalidLadder, Tier
from app.infrastructure.database import get_db
from app.infrastructure.models import AthleteModel

router = APIRouter(prefix="/gym-weights", tags=["gym weights"])


def _to_response(entry: EquipmentLadder) -> GymWeightsResponse:
    return GymWeightsResponse(
        equipment_name=entry.equipment_name,
        is_default=entry.is_default,
        tiers=[
            GymWeightTierResponse(
                from_weight=float(tier.start),
                step=float(tier.step),
                sample=[None if w is None else float(w) for w in entry.ladder.tier_sample(index)],
            )
            for index, tier in enumerate(entry.ladder.tiers)
        ],
    )


def _unknown_equipment(exc: UnknownEquipment) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown equipment: '{exc.args[0]}'."
    )


@router.get("", response_model=list[GymWeightsResponse])
def list_route(
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> list[GymWeightsResponse]:
    return [_to_response(entry) for entry in list_gym_weights(db, current_athlete.id)]


@router.put("/{equipment_name}", response_model=GymWeightsResponse)
def save_route(
    equipment_name: str,
    body: GymWeightsRequest,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> GymWeightsResponse:
    # Through str, so 2.5 arrives as exactly 2.5 and 0.1 as exactly 0.1.
    tiers = [Tier(Decimal(str(t.from_weight)), Decimal(str(t.step))) for t in body.tiers]
    try:
        entry = save_gym_weights(db, current_athlete.id, equipment_name, tiers)
    except UnknownEquipment as exc:
        raise _unknown_equipment(exc) from exc
    except InvalidLadder as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    return _to_response(entry)


@router.delete("/{equipment_name}", response_model=GymWeightsResponse)
def reset_route(
    equipment_name: str,
    db: Session = Depends(get_db),
    current_athlete: AthleteModel = Depends(get_current_athlete),
) -> GymWeightsResponse:
    """Back to the default ladder. Returns it, so the screen can show it."""
    try:
        entry = reset_gym_weights(db, current_athlete.id, equipment_name)
    except UnknownEquipment as exc:
        raise _unknown_equipment(exc) from exc
    return _to_response(entry)
