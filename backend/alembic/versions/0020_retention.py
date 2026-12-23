"""Retention: erased evidence files and cleared records keep a stub, never vanish.

Revision ID: 0020
Revises: 0019
"""

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"


def upgrade() -> None:
    op.add_column("evidence_files", sa.Column("erased_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("cases", sa.Column("purged_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("citizen_reports", sa.Column("purged_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("citizen_reports", "purged_at")
    op.drop_column("cases", "purged_at")
    op.drop_column("evidence_files", "erased_at")
