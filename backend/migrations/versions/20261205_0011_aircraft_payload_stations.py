"""Configure passenger and cargo payload stations per aircraft."""

import sqlalchemy as sa
from alembic import op

revision = "20261205_0011"
down_revision = "20261203_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "aircraft",
        sa.Column(
            "passenger_station_indexes",
            sa.JSON(),
            nullable=True,
        ),
    )
    op.add_column(
        "aircraft",
        sa.Column(
            "cargo_station_indexes",
            sa.JSON(),
            nullable=True,
        ),
    )
    op.execute(
        sa.text(
            "UPDATE aircraft SET passenger_station_indexes = '[]', "
            "cargo_station_indexes = '[]'"
        )
    )
    op.alter_column("aircraft", "passenger_station_indexes", nullable=False)
    op.alter_column("aircraft", "cargo_station_indexes", nullable=False)


def downgrade() -> None:
    has_mappings = op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM aircraft WHERE "
            "jsonb_array_length(passenger_station_indexes::jsonb) > 0 OR "
            "jsonb_array_length(cargo_station_indexes::jsonb) > 0)"
        )
    )
    if has_mappings:
        raise RuntimeError(
            "Cannot downgrade with configured aircraft payload stations; restore a backup instead"
        )
    op.drop_column("aircraft", "cargo_station_indexes")
    op.drop_column("aircraft", "passenger_station_indexes")
