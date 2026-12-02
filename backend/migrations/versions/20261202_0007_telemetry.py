"""Add bounded telemetry summaries."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_0007"
down_revision = "20261202_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "telemetry_summaries",
        sa.Column(
            "flight_session_id",
            sa.Uuid(),
            sa.ForeignKey("flight_sessions.id"),
            primary_key=True,
        ),
        sa.Column("sample_count", sa.BigInteger(), nullable=False),
        sa.Column("first_sample", sa.JSON(), nullable=False),
        sa.Column("latest_sample", sa.JSON(), nullable=False),
        sa.Column("gap_count", sa.BigInteger(), nullable=False),
        sa.Column("jump_count", sa.BigInteger(), nullable=False),
        sa.Column("first_gap", sa.JSON(none_as_null=True)),
        sa.Column("first_jump", sa.JSON(none_as_null=True)),
    )


def downgrade() -> None:
    op.drop_table("telemetry_summaries")
