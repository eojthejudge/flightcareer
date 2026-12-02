"""Add mission assignments."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_0005"
down_revision = "20261202_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mission_assignments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "mission_id",
            sa.Uuid(),
            sa.ForeignKey("missions.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("pilot_id", sa.Uuid(), sa.ForeignKey("pilots.id"), nullable=False),
        sa.Column(
            "aircraft_id", sa.Uuid(), sa.ForeignKey("aircraft.id"), nullable=False
        ),
    )
    op.create_index(
        "ix_mission_assignments_pilot_id", "mission_assignments", ["pilot_id"]
    )
    op.create_index(
        "ix_mission_assignments_aircraft_id", "mission_assignments", ["aircraft_id"]
    )


def downgrade() -> None:
    op.drop_index(
        "ix_mission_assignments_aircraft_id", table_name="mission_assignments"
    )
    op.drop_index("ix_mission_assignments_pilot_id", table_name="mission_assignments")
    op.drop_table("mission_assignments")
