"""Area outlines, for finding the zone from a phone's location

Revision ID: 0007
Revises: 0006
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0007'
down_revision: Union[str, Sequence[str], None] = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('jurisdictions', sa.Column('geo', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('jurisdictions', 'geo')
