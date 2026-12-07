"""gym weight tiers: each athlete's own ladders of loadable weights (M4b part 1)

Creates gym_weight_tiers, where an athlete describes the weights their gym
has for a type of equipment, as tiers of "from X kg, every Y kg". The table
starts empty: an athlete with no rows for an equipment type uses its default
ladder, the step table the engine has always used. No existing table or row
changes, and the running version never reads the new table, so this is safe
to apply while the previous version is still serving requests.

Weights are NUMERIC(6, 2) rather than floats, because the ladder arithmetic
must be exact (app/domain/loading.py).

Downgrading drops the table, and with it any gym weights athletes have set.

Revision ID: d4a8c2e6f0b1
Revises: b3f1c8a2d4e6
Create Date: 2026-12-07
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d4a8c2e6f0b1"
down_revision: Union[str, Sequence[str], None] = "b3f1c8a2d4e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gym_weight_tiers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "athlete_id",
            sa.Integer(),
            sa.ForeignKey("athletes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("equipment_id", sa.Integer(), sa.ForeignKey("equipment.id"), nullable=False),
        sa.Column("from_weight", sa.Numeric(6, 2), nullable=False),
        sa.Column("step", sa.Numeric(6, 2), nullable=False),
        sa.UniqueConstraint("athlete_id", "equipment_id", "from_weight"),
    )


def downgrade() -> None:
    op.drop_table("gym_weight_tiers")
