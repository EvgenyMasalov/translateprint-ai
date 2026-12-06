"""Donations table (test-mode support module)

Revision ID: 4d7c1a9e5b28
Revises: 9c1f4b7a2e30
Create Date: 2026-12-06
"""
from alembic import op
import sqlalchemy as sa

revision = "4d7c1a9e5b28"
down_revision = "9c1f4b7a2e30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "donations",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=True),
        sa.Column("tier", sa.String(), nullable=False),
        sa.Column("amount_usd", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_donations_user_id", "donations", ["user_id"])
    op.create_index("ix_donations_created_at", "donations", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_donations_created_at", table_name="donations")
    op.drop_index("ix_donations_user_id", table_name="donations")
    op.drop_table("donations")
