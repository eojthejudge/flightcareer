"""Store the longest open runway for each airport."""

import sqlalchemy as sa
from alembic import op

revision = "20261205_0012"
down_revision = "20261205_0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("airports", sa.Column("longest_runway_ft", sa.Integer()))
    op.create_check_constraint(
        "ck_airport_longest_runway",
        "airports",
        "longest_runway_ft IS NULL OR longest_runway_ft > 0",
    )


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM airports WHERE longest_runway_ft IS NOT NULL)"
        )
    ):
        raise RuntimeError(
            "Cannot discard airport runway data; restore a backup instead"
        )
    op.drop_constraint("ck_airport_longest_runway", "airports", type_="check")
    op.drop_column("airports", "longest_runway_ft")
