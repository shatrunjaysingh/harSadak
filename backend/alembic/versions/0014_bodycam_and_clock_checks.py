"""Which shift a mobile camera's case was recorded on, and camera clock checks.

Revision ID: 0014
Revises: 0013
"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"


def upgrade() -> None:
    op.add_column("cases", sa.Column("shift_id", sa.Uuid(), sa.ForeignKey("shifts.id"), nullable=True))
    op.create_index("ix_cases_shift_id", "cases", ["shift_id"])
    op.create_table(
        "clock_checks",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("camera_id", sa.String(64), sa.ForeignKey("cameras.id"), nullable=False, index=True),
        sa.Column("shift_id", sa.Uuid(), sa.ForeignKey("shifts.id"), nullable=True),
        sa.Column("method", sa.String(16), nullable=False),
        sa.Column("offset_ms", sa.Float(), nullable=False),
        sa.Column("standard_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("camera_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_file", sa.String(200), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("clock_checks")
    op.drop_index("ix_cases_shift_id", "cases")
    op.drop_column("cases", "shift_id")
