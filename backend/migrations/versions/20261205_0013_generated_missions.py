"""Add aircraft performance profiles and mark generated missions."""

import sqlalchemy as sa
from alembic import op

revision = "20261205_0013"
down_revision = "20261205_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("aircraft", sa.Column("passenger_capacity", sa.Integer()))
    op.add_column("aircraft", sa.Column("cargo_capacity_kg", sa.Numeric(10, 2)))
    op.add_column("aircraft", sa.Column("minimum_runway_ft", sa.Integer()))
    op.add_column("aircraft", sa.Column("range_nm", sa.Integer()))
    op.create_check_constraint(
        "ck_aircraft_performance_profile",
        "aircraft",
        "(passenger_capacity IS NULL AND cargo_capacity_kg IS NULL AND "
        "minimum_runway_ft IS NULL AND range_nm IS NULL) OR "
        "(passenger_capacity IS NOT NULL AND passenger_capacity >= 0 AND "
        "cargo_capacity_kg IS NOT NULL AND cargo_capacity_kg >= 0 AND "
        "minimum_runway_ft IS NOT NULL AND minimum_runway_ft > 0 AND "
        "range_nm IS NOT NULL AND range_nm > 0)",
    )
    op.add_column(
        "missions",
        sa.Column("generated", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM aircraft WHERE passenger_capacity IS NOT NULL)"
        )
    ):
        raise RuntimeError(
            "Cannot discard aircraft performance profiles; restore a backup instead"
        )
    if bind.scalar(sa.text("SELECT EXISTS (SELECT 1 FROM missions WHERE generated)")):
        raise RuntimeError(
            "Cannot discard generated mission metadata; restore a backup instead"
        )
    op.drop_column("missions", "generated")
    op.drop_constraint("ck_aircraft_performance_profile", "aircraft", type_="check")
    op.drop_column("aircraft", "range_nm")
    op.drop_column("aircraft", "minimum_runway_ft")
    op.drop_column("aircraft", "cargo_capacity_kg")
    op.drop_column("aircraft", "passenger_capacity")
