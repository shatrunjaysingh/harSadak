"""Payment of a challan, as NIC e-Challan reports it.

Revision ID: 0019
Revises: 0018
"""

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"


def upgrade() -> None:
    op.add_column("challans", sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("challans", sa.Column("paid_inr", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("challans", "paid_inr")
    op.drop_column("challans", "paid_at")
