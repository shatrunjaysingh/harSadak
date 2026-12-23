"""The camera's own plate read, kept apart from the plate an officer checks.

Revision ID: 0017
Revises: 0016
"""

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"


def upgrade() -> None:
    op.add_column("cases", sa.Column("plate_read", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("cases", "plate_read")
