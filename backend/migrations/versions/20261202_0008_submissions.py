"""Add flight submission evidence."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_0008"
down_revision = "20261202_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("telemetry_summaries", sa.Column("airborne_seen", sa.Boolean()))
    op.create_table(
        "flight_submissions",
        sa.Column(
            "flight_session_id",
            sa.Uuid(),
            sa.ForeignKey("flight_sessions.id"),
            primary_key=True,
        ),
        sa.Column(
            "submitted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("departure_distance_nm", sa.Float(), nullable=False),
        sa.Column("arrival_distance_nm", sa.Float(), nullable=False),
        sa.Column("review_reasons", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("flight_submissions")
    op.drop_column("telemetry_summaries", "airborne_seen")
