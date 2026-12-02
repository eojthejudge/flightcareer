"""Add flight records, reward ledger, and speed review evidence."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_0009"
down_revision = "20261202_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "telemetry_summaries", sa.Column("implausible_speed_seen", sa.Boolean())
    )
    op.add_column(
        "telemetry_summaries",
        sa.Column("first_implausible_speed", sa.JSON(none_as_null=True)),
    )
    op.create_table(
        "flight_records",
        sa.Column(
            "flight_session_id",
            sa.Uuid(),
            sa.ForeignKey("flight_submissions.flight_session_id"),
            primary_key=True,
        ),
        sa.Column(
            "accepted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_table(
        "ledger_entries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "flight_session_id",
            sa.Uuid(),
            sa.ForeignKey("flight_records.flight_session_id"),
            nullable=False,
        ),
        sa.Column("recipient_kind", sa.String(16), nullable=False),
        sa.Column("pilot_id", sa.Uuid(), sa.ForeignKey("pilots.id")),
        sa.Column("company_id", sa.Uuid(), sa.ForeignKey("companies.id")),
        sa.Column("amount_minor_units", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "(recipient_kind = 'pilot' AND pilot_id IS NOT NULL AND company_id IS NULL) OR "
            "(recipient_kind = 'company' AND company_id IS NOT NULL AND pilot_id IS NULL)",
            name="ck_ledger_recipient",
        ),
        sa.CheckConstraint("amount_minor_units > 0", name="ck_ledger_amount"),
        sa.UniqueConstraint(
            "flight_session_id", "recipient_kind", name="uq_ledger_flight_recipient"
        ),
    )
    op.create_index("ix_ledger_entries_pilot_id", "ledger_entries", ["pilot_id"])
    op.create_index("ix_ledger_entries_company_id", "ledger_entries", ["company_id"])

    op.get_bind().execute(
        sa.text(
            "UPDATE flight_submissions s SET review_reasons = "
            "CAST(CAST(s.review_reasons AS jsonb) || CAST('[\"speed_history_incomplete\"]' AS jsonb) AS json) "
            "FROM flight_sessions f WHERE f.id = s.flight_session_id AND f.status = 'submitted'"
        )
    )


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM flight_records)")):
        raise RuntimeError(
            "Cannot downgrade with flight records; restore a backup instead"
        )
    op.drop_index("ix_ledger_entries_company_id", table_name="ledger_entries")
    op.drop_index("ix_ledger_entries_pilot_id", table_name="ledger_entries")
    op.drop_table("ledger_entries")
    op.drop_table("flight_records")
    op.drop_column("telemetry_summaries", "first_implausible_speed")
    op.drop_column("telemetry_summaries", "implausible_speed_seen")
