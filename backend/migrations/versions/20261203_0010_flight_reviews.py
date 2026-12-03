"""Add auditable decisions for flagged flight submissions."""

import sqlalchemy as sa
from alembic import op

revision = "20261203_0010"
down_revision = "20261202_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "flight_reviews",
        sa.Column(
            "flight_session_id",
            sa.Uuid(),
            sa.ForeignKey("flight_submissions.flight_session_id"),
            primary_key=True,
        ),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("reviewed_by", sa.String(100), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column(
            "reviewed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "decision IN ('accepted', 'rejected')", name="ck_flight_review_decision"
        ),
    )


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM flight_reviews)")):
        raise RuntimeError(
            "Cannot downgrade with flight review decisions; restore a backup instead"
        )
    op.drop_table("flight_reviews")
