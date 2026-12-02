"""Add airport catalog and aircraft ownership."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_0003"
down_revision = "20261202_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "airports",
        sa.Column("identifier", sa.String(16), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.CheckConstraint(
            "latitude >= -90 AND latitude <= 90", name="ck_airport_latitude"
        ),
        sa.CheckConstraint(
            "longitude >= -180 AND longitude <= 180", name="ck_airport_longitude"
        ),
    )
    op.create_table(
        "aircraft",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("registration", sa.String(32), nullable=False, unique=True),
        sa.Column("aircraft_type", sa.String(100), nullable=False),
        sa.Column(
            "airport_identifier",
            sa.String(16),
            sa.ForeignKey("airports.identifier"),
            nullable=False,
        ),
        sa.Column("owner_user_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("company_id", sa.Uuid(), sa.ForeignKey("companies.id")),
        sa.Column("status", sa.String(16), nullable=False),
        sa.CheckConstraint(
            "(owner_user_id IS NOT NULL AND company_id IS NULL) OR "
            "(owner_user_id IS NULL AND company_id IS NOT NULL)",
            name="ck_aircraft_owner",
        ),
        sa.CheckConstraint(
            "status IN ('available', 'reserved', 'in_flight', 'maintenance')",
            name="ck_aircraft_status",
        ),
    )
    op.create_index("ix_aircraft_owner_user_id", "aircraft", ["owner_user_id"])
    op.create_index("ix_aircraft_company_id", "aircraft", ["company_id"])


def downgrade() -> None:
    op.drop_table("aircraft")
    op.drop_table("airports")
