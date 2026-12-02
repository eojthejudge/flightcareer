"""Add operator-created mission offers."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_0004"
down_revision = "20261202_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "missions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("reference", sa.String(64), nullable=False, unique=True),
        sa.Column("title", sa.String(100), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column(
            "departure_airport",
            sa.String(16),
            sa.ForeignKey("airports.identifier"),
            nullable=False,
        ),
        sa.Column(
            "arrival_airport",
            sa.String(16),
            sa.ForeignKey("airports.identifier"),
            nullable=False,
        ),
        sa.Column("reward_minor_units", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("passenger_count", sa.Integer()),
        sa.Column("cargo_kg", sa.Numeric(10, 2)),
        sa.CheckConstraint(
            "departure_airport != arrival_airport", name="ck_mission_distinct_airports"
        ),
        sa.CheckConstraint("reward_minor_units > 0", name="ck_mission_reward"),
        sa.CheckConstraint(
            "(kind = 'passenger' AND passenger_count IS NOT NULL AND "
            "passenger_count > 0 AND cargo_kg IS NULL) OR "
            "(kind = 'cargo' AND cargo_kg IS NOT NULL AND cargo_kg > 0 "
            "AND passenger_count IS NULL)",
            name="ck_mission_payload",
        ),
    )


def downgrade() -> None:
    op.drop_table("missions")
