"""Camera location register and per-frame locations

Revision ID: 0008
Revises: 0007
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0008'
down_revision: Union[str, Sequence[str], None] = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('cameras', sa.Column('road', sa.String(200), nullable=True))
    op.add_column('cameras', sa.Column('heading_deg', sa.Float(), nullable=True))
    op.add_column('cameras', sa.Column('location_accuracy_m', sa.Float(), nullable=True))
    op.add_column('cameras', sa.Column('location_note', sa.String(300), nullable=True))
    op.add_column('cameras', sa.Column('surveyed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('cameras', sa.Column('surveyed_by_id', sa.Uuid(), sa.ForeignKey('officers.id'), nullable=True))
    op.add_column('detections', sa.Column('location', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('detections', 'location')
    for c in ('surveyed_by_id', 'surveyed_at', 'location_note', 'location_accuracy_m', 'heading_deg', 'road'):
        op.drop_column('cameras', c)
