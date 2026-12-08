"""progression engine: who owns each exercise-week, and the engine's reasons (M4b part 2)

Adds two columns to exercise_prescriptions:

- source: "athlete" (typed or edited, so the engine never changes it),
  "projected" (the engine's preview) or "adjusted" (the engine's answer to a
  completed workout). Existing rows start as "athlete", and the server default
  stays, so a row inserted by the previous version while this deploys is the
  athlete's, as it should be.
- reason: the engine's explanation of its numbers. Null for the athlete's own
  weeks.

Then hands weeks to the engine (docs/progression-engine.md §10, decided
2026-12-07):

1. Rows the old engine wrote, recognised by notes starting "Auto-progressed:",
   become "adjusted", and that text moves from notes to reason: notes are the
   athlete's.
2. In drafts and the active mesocycle, every other untrained week 2+ becomes
   "projected". Those weeks were typed by hand because the old engine never
   filled them (A2). Week 1, trained weeks and finished mesocycles stay the
   athlete's. The new numbers come from the replan step that runs after the
   seed (app/replan.py), not from this migration.
3. Drafts' weekly target RPEs are recomputed with halves rounded up, so an
   8-week block with a reduced-load final week ramps 7, 8, 8, 9, 9, 10, 10.
   Started and finished mesocycles keep the targets they were planned with.

The previous version keeps working on the result: it ignores the new columns,
and its engine only writes weeks that have no plan.

Downgrading puts the old engine's text back into notes, recomputes drafts'
RPEs the old way (halves to even) and drops both columns. Which later weeks
the engine owned is lost.

Revision ID: e5c9a1f3b7d2
Revises: d4a8c2e6f0b1
Create Date: 2026-12-07
"""
import math
from collections.abc import Callable
from fractions import Fraction
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e5c9a1f3b7d2"
down_revision: Union[str, Sequence[str], None] = "d4a8c2e6f0b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_ENGINE_PREFIX = "Auto-progressed:"
DELOAD_FINAL_WEEKS = ("rest", "reduced_load")


def upgrade() -> None:
    op.add_column(
        "exercise_prescriptions",
        sa.Column("source", sa.String(20), nullable=False, server_default="athlete"),
    )
    op.add_column("exercise_prescriptions", sa.Column("reason", sa.Text(), nullable=True))

    # 1. The old engine's rows.
    op.execute(
        sa.text(
            "UPDATE exercise_prescriptions SET source = 'adjusted', reason = notes, notes = '' "
            "WHERE notes LIKE :prefix"
        ).bindparams(prefix=OLD_ENGINE_PREFIX + "%")
    )

    # 2. Untrained weeks 2+ of drafts and the active mesocycle.
    op.execute(
        """
        UPDATE exercise_prescriptions AS ep SET source = 'projected'
        FROM template_exercises AS te, workout_templates AS wt, mesocycles AS m, weeks AS w
        WHERE te.id = ep.template_exercise_id
          AND wt.id = te.workout_template_id
          AND m.id = wt.mesocycle_id
          AND w.id = ep.week_id
          AND m.status IN ('draft', 'active')
          AND w.week_number >= 2
          AND ep.source = 'athlete'
          AND NOT EXISTS (
              SELECT 1 FROM workout_sessions AS ws
              WHERE ws.week_id = ep.week_id
                AND ws.workout_template_id = te.workout_template_id
                AND ws.status = 'completed'
          )
        """
    )

    # 3. Drafts' RPE ramp, halves up.
    _recompute_draft_rpes(lambda raw: math.floor(raw + Fraction(1, 2)))


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE exercise_prescriptions SET notes = reason "
            "WHERE source = 'adjusted' AND notes = '' AND reason LIKE :prefix"
        ).bindparams(prefix=OLD_ENGINE_PREFIX + "%")
    )
    # The old rule: Python's round(), which takes halves to the even number.
    _recompute_draft_rpes(round)
    op.drop_column("exercise_prescriptions", "reason")
    op.drop_column("exercise_prescriptions", "source")


def _recompute_draft_rpes(round_half: Callable[[Fraction], int]) -> None:
    """Rewrites drafts' weekly targets with the given rounding, touching only
    weeks whose target changes. The ramp is copied here rather than imported,
    so this migration keeps doing the same thing if the app's ramp changes."""
    bind = op.get_bind()
    drafts = bind.execute(
        sa.text(
            "SELECT m.id, m.number_of_weeks, s.name FROM mesocycles AS m "
            "JOIN final_week_strategies AS s ON s.id = m.final_week_strategy_id "
            "WHERE m.status = 'draft'"
        )
    ).all()
    for mesocycle_id, number_of_weeks, strategy in drafts:
        targets = _ramp(number_of_weeks, strategy, round_half)
        weeks = bind.execute(
            sa.text("SELECT id, week_number, target_rpe FROM weeks WHERE mesocycle_id = :id"),
            {"id": mesocycle_id},
        ).all()
        for week_id, week_number, current in weeks:
            target = targets.get(week_number)
            if current != target:
                bind.execute(
                    sa.text("UPDATE weeks SET target_rpe = :target WHERE id = :id"),
                    {"target": target, "id": week_id},
                )


def _ramp(
    number_of_weeks: int, strategy: str, round_half: Callable[[Fraction], int]
) -> dict[int, float | None]:
    """7 in week 1 to 10 in the last non-deload week; a deload week has none."""
    has_deload_week = strategy in DELOAD_FINAL_WEEKS
    ramp_weeks = number_of_weeks - 1 if has_deload_week else number_of_weeks
    targets: dict[int, float | None] = {}
    for week_number in range(1, ramp_weeks + 1):
        raw = Fraction(10) if ramp_weeks == 1 else 7 + Fraction(3 * (week_number - 1), ramp_weeks - 1)
        targets[week_number] = float(round_half(raw))
    if has_deload_week:
        targets[number_of_weeks] = None
    return targets
