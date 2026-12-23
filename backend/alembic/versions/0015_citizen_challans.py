"""Cases made from citizen reports.

Revision ID: 0015
Revises: 0014
"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"


def upgrade() -> None:
    op.add_column("cases", sa.Column("report_id", sa.Uuid(), sa.ForeignKey("citizen_reports.id"), nullable=True))
    op.create_index("ix_cases_report_id", "cases", ["report_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_cases_report_id", "cases")
    op.drop_column("cases", "report_id")
