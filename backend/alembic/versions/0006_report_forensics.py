"""Forensic AI verdict on citizen reports

Revision ID: 0006
Revises: 0005
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0006'
down_revision: Union[str, Sequence[str], None] = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('citizen_reports', sa.Column('forensics', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('citizen_reports', 'forensics')
