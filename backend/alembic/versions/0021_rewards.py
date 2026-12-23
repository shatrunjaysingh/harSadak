"""Citizen rewards: one per report that became a challan which stood.

Revision ID: 0021
Revises: 0020
"""

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"


def upgrade() -> None:
    op.create_table(
        "rewards",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("report_id", sa.Uuid(), sa.ForeignKey("citizen_reports.id"), nullable=False, unique=True),
        sa.Column("challan_id", sa.Uuid(), sa.ForeignKey("challans.id"), nullable=False, unique=True),
        sa.Column("reporter_phone_hash", sa.String(64), nullable=False, index=True),
        sa.Column("amount_inr", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, index=True),
        sa.Column("earned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("upi_encrypted", sa.Text(), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("batch", sa.String(24), nullable=True, index=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_ref", sa.String(64), nullable=True),
        sa.Column("void_reason", sa.String(64), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("rewards")
