"""Add persistent flight sessions."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_0006"
down_revision = "20261202_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "flight_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "assignment_id",
            sa.Uuid(),
            sa.ForeignKey("mission_assignments.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "status IN ('created', 'in_progress', 'submitted', 'accepted', 'rejected')",
            name="ck_flight_session_status",
        ),
    )


def downgrade() -> None:
    op.drop_table("flight_sessions")
