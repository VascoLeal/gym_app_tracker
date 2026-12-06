"""coarse muscles with parent_muscle_id; drop supported set types and tempos

Revision ID: 7c4e2b9d1f30
Revises: 1acf83379cdf
Create Date: 2026-12-05

M2 of docs/feedback/2026-10-17-testing-feedback.md (B1, D10, D11).

1. Muscles become coarse (Chest, Back, Shoulders, ...). Each muscle_group
   gets one top-level row, and every existing granular row (Upper Chest,
   Lats, ...) is kept but made its child through the new nullable
   parent_muscle_id. Granularity can come back later by linking exercises
   to child rows again; no schema change needed.

2. Every exercise's links to granular muscles are merged into one link to
   the parent, keeping the HIGHEST contribution (decided 2026-11-06): an
   exercise that trained Upper Chest 1.0 and Mid Chest 0.4 now trains
   Chest 1.0. A sum would overstate it (1.4). The granular links are then
   deleted; their individual numbers are not recoverable.

3. exercise_set_types and exercise_tempos are dropped: set type and tempo
   belong to the set prescription, and any of them can be prescribed for
   any exercise.

4. exercises.name had both a unique constraint (exercises_name_key) and a
   unique index (ix_exercises_name), which is what the model declares. The
   duplicate constraint is dropped; uniqueness is still enforced by the
   index.

The group-to-name list is written out here rather than imported from the
seed, because a migration must keep meaning the same thing even after the
app code changes.
"""
import sqlalchemy as sa
from alembic import op

revision: str = "7c4e2b9d1f30"
down_revision = "1acf83379cdf"
branch_labels = None
depends_on = None

# muscle_group -> name of its top-level (coarse) muscle row.
_COARSE = {
    "chest": "Chest",
    "back": "Back",
    "shoulders": "Shoulders",
    "biceps": "Biceps",
    "triceps": "Triceps",
    "core": "Core",
    "glutes": "Glutes",
    "quadriceps": "Quadriceps",
    "hamstrings": "Hamstrings",
    "calves": "Calves",
    "tibialis": "Tibialis",
    "full_body": "Full Body",
    "other": "Other",
}


def upgrade() -> None:
    op.add_column(
        "muscles",
        sa.Column(
            "parent_muscle_id",
            sa.Integer(),
            sa.ForeignKey("muscles.id", name="muscles_parent_muscle_id_fkey"),
            nullable=True,
        ),
    )

    for group, name in _COARSE.items():
        params = {"group": group, "name": name}
        op.execute(
            sa.text(
                "INSERT INTO muscles (name, muscle_group) "
                "SELECT :name, :group "
                "WHERE NOT EXISTS (SELECT 1 FROM muscles WHERE name = :name)"
            ).bindparams(**params)
        )
        op.execute(
            sa.text(
                "UPDATE muscles "
                "SET parent_muscle_id = (SELECT id FROM muscles WHERE name = :name) "
                "WHERE muscle_group = :group AND name <> :name"
            ).bindparams(**params)
        )

    # One link per (exercise, parent), at the highest contribution any of
    # that parent's children had for this exercise.
    op.execute(
        sa.text(
            "INSERT INTO exercise_muscles (exercise_id, muscle_id, contribution) "
            "SELECT merged.exercise_id, merged.parent_id, merged.contribution "
            "FROM ("
            "  SELECT em.exercise_id, m.parent_muscle_id AS parent_id, "
            "         MAX(em.contribution) AS contribution "
            "  FROM exercise_muscles em JOIN muscles m ON m.id = em.muscle_id "
            "  WHERE m.parent_muscle_id IS NOT NULL "
            "  GROUP BY em.exercise_id, m.parent_muscle_id"
            ") merged "
            "WHERE NOT EXISTS ("
            "  SELECT 1 FROM exercise_muscles existing "
            "  WHERE existing.exercise_id = merged.exercise_id "
            "    AND existing.muscle_id = merged.parent_id"
            ")"
        )
    )
    op.execute(
        sa.text(
            "DELETE FROM exercise_muscles WHERE muscle_id IN "
            "(SELECT id FROM muscles WHERE parent_muscle_id IS NOT NULL)"
        )
    )

    op.drop_table("exercise_set_types")
    op.drop_table("exercise_tempos")

    op.drop_constraint("exercises_name_key", "exercises", type_="unique")


def downgrade() -> None:
    """Restores the schema, not the data: the merged contributions can't be
    split back into granular muscles, and the dropped supported set types
    and tempos come back as empty tables."""
    op.create_unique_constraint("exercises_name_key", "exercises", ["name"])

    op.create_table(
        "exercise_tempos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("exercise_id", sa.Integer(), sa.ForeignKey("exercises.id"), nullable=False),
        sa.Column("tempo_id", sa.Integer(), sa.ForeignKey("tempos.id"), nullable=False),
        sa.UniqueConstraint("exercise_id", "tempo_id"),
    )
    op.create_table(
        "exercise_set_types",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("exercise_id", sa.Integer(), sa.ForeignKey("exercises.id"), nullable=False),
        sa.Column("set_type_id", sa.Integer(), sa.ForeignKey("set_types.id"), nullable=False),
        sa.UniqueConstraint("exercise_id", "set_type_id"),
    )

    op.drop_constraint("muscles_parent_muscle_id_fkey", "muscles", type_="foreignkey")
    op.drop_column("muscles", "parent_muscle_id")
