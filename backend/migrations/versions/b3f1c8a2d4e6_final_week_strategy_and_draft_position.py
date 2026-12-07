"""final week strategy rename, draft position, close orphaned sessions (M3)

Three changes, all keeping existing data:

1. deload_strategies becomes final_week_strategies, mesocycles.deload_strategy_id
   becomes final_week_strategy_id, and the value "none" becomes "normal". Not
   every final week is a deload (strength_test is coming), so the old name was
   misleading. Ids don't change, so every mesocycle keeps its strategy. The
   constraints and sequence named after the old table are renamed too, so the
   schema reads as if it had always been called this. Postgres 18 also names
   NOT NULL constraints; they're renamed only if they exist, since production
   may run a different version.

2. mesocycles.draft_position orders an athlete's drafts on Home; the first is
   "up next". Existing drafts are numbered in the order Home showed them
   before this change (newest first), so nothing moves on screen.

3. A workout still "in_progress" on a mesocycle that is no longer active is
   closed as "abandoned". Stopping a mesocycle didn't close its open workout
   before this release, and an open one could still be completed, counting a
   session on a mesocycle that had already ended.

Revision ID: b3f1c8a2d4e6
Revises: 7c4e2b9d1f30
Create Date: 2026-12-06
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b3f1c8a2d4e6"
down_revision: Union[str, Sequence[str], None] = "7c4e2b9d1f30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _rename_constraints(table: str, old_prefix: str, new_prefix: str) -> None:
    """Renames every constraint on `table` whose name starts with old_prefix.
    Renaming a primary key or unique constraint renames its index too."""
    bind = op.get_bind()
    names = bind.execute(
        sa.text(
            "SELECT conname FROM pg_constraint "
            "WHERE conrelid = CAST(:table AS regclass) AND conname LIKE :prefix"
        ),
        {"table": table, "prefix": old_prefix + "%"},
    ).scalars().all()
    for old_name in names:
        new_name = new_prefix + old_name[len(old_prefix):]
        op.execute(f'ALTER TABLE "{table}" RENAME CONSTRAINT "{old_name}" TO "{new_name}"')


def upgrade() -> None:
    # 1. Rename the strategy table, its column on mesocycles, and "none".
    op.rename_table("deload_strategies", "final_week_strategies")
    _rename_constraints("final_week_strategies", "deload_strategies_", "final_week_strategies_")
    op.execute("ALTER SEQUENCE IF EXISTS deload_strategies_id_seq RENAME TO final_week_strategies_id_seq")

    op.alter_column("mesocycles", "deload_strategy_id", new_column_name="final_week_strategy_id")
    _rename_constraints("mesocycles", "mesocycles_deload_strategy_id_", "mesocycles_final_week_strategy_id_")

    op.execute("UPDATE final_week_strategies SET name = 'normal' WHERE name = 'none'")

    # 2. Draft order, numbered per athlete in the order Home showed them.
    op.add_column(
        "mesocycles",
        sa.Column("draft_position", sa.Integer(), nullable=False, server_default="0"),
    )
    op.execute(
        """
        UPDATE mesocycles AS m SET draft_position = ranked.position
        FROM (
            SELECT id, ROW_NUMBER() OVER (PARTITION BY athlete_id ORDER BY id DESC) AS position
            FROM mesocycles WHERE status = 'draft'
        ) AS ranked
        WHERE m.id = ranked.id
        """
    )

    # 3. Close workouts left open on mesocycles that have already ended.
    op.execute(
        """
        UPDATE workout_sessions SET status = 'abandoned'
        WHERE status = 'in_progress'
          AND mesocycle_id IN (SELECT id FROM mesocycles WHERE status <> 'active')
        """
    )


def downgrade() -> None:
    # Step 3 isn't undone: which sessions were closed by it isn't recorded,
    # and reopening a workout on an ended mesocycle is the bug it fixed.
    op.drop_column("mesocycles", "draft_position")

    op.execute("UPDATE final_week_strategies SET name = 'none' WHERE name = 'normal'")

    _rename_constraints("mesocycles", "mesocycles_final_week_strategy_id_", "mesocycles_deload_strategy_id_")
    op.alter_column("mesocycles", "final_week_strategy_id", new_column_name="deload_strategy_id")

    op.execute("ALTER SEQUENCE IF EXISTS final_week_strategies_id_seq RENAME TO deload_strategies_id_seq")
    _rename_constraints("final_week_strategies", "final_week_strategies_", "deload_strategies_")
    op.rename_table("final_week_strategies", "deload_strategies")
