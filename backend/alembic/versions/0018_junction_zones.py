"""Junction markings per camera: stop line, signal lamp, no-parking zones.

Revision ID: 0018
Revises: 0017
"""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"


def upgrade() -> None:
    op.add_column("cameras", sa.Column("zones", sa.JSON(), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("cameras", "zones")
