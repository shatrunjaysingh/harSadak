"""The latest still from each camera, for drawing its lanes.

Revision ID: 0013
Revises: 0012
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"


def upgrade() -> None:
    op.add_column("cameras", sa.Column("snapshot_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("cameras", sa.Column("snapshot_source", sa.String(12), nullable=True))
    op.add_column("cameras", sa.Column("lanes_by_id", sa.Uuid(), nullable=True))
    op.add_column("cameras", sa.Column("lanes_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for c in ("lanes_at", "lanes_by_id", "snapshot_source", "snapshot_at"):
        op.drop_column("cameras", c)
