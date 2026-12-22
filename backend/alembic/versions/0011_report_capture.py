"""What the in-app recorder captured with a citizen report.

Revision ID: 0011
Revises: 0010
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade() -> None:
    op.add_column("citizen_reports", sa.Column("capture", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("citizen_reports", "capture")
