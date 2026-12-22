"""AI second look on cases

Revision ID: 0005
Revises: 0004
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0005'
down_revision: Union[str, Sequence[str], None] = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('cases', sa.Column('ai_check', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('cases', 'ai_check')
