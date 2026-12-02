"""Add user, pilot, and company identity tables."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_0002"
down_revision = "20261202_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("username", sa.String(32), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
    )
    op.create_table(
        "pilots",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("name", sa.String(100), nullable=False),
    )
    op.create_table(
        "companies",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
    )
    op.create_table(
        "company_memberships",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "company_id",
            sa.Uuid(),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(16), nullable=False),
        sa.UniqueConstraint("company_id", "user_id", name="uq_company_membership"),
        sa.CheckConstraint(
            "role IN ('owner', 'member')", name="ck_company_member_role"
        ),
    )
    op.create_index(
        "ix_company_memberships_company_id", "company_memberships", ["company_id"]
    )
    op.create_index(
        "ix_company_memberships_user_id", "company_memberships", ["user_id"]
    )


def downgrade() -> None:
    op.drop_table("company_memberships")
    op.drop_table("companies")
    op.drop_table("pilots")
    op.drop_table("users")
