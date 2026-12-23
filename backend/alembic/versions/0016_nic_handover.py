"""NIC e-Challan hand-over files.

Revision ID: 0016
Revises: 0015
"""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"


def upgrade() -> None:
    op.create_table(
        "nic_batches",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("number", sa.String(32), nullable=False, unique=True),
        sa.Column("rows", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("file_evidence_id", sa.Uuid(), sa.ForeignKey("evidence_files.id"), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("made_by_id", sa.Uuid(), sa.ForeignKey("officers.id"), nullable=False),
        sa.Column("made_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("uploaded_by_id", sa.Uuid(), sa.ForeignKey("officers.id"), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("numbered", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("outbox", sa.Column("nic_batch_id", sa.Uuid(), sa.ForeignKey("nic_batches.id"), nullable=True))
    op.create_index("ix_outbox_nic_batch_id", "outbox", ["nic_batch_id"])
    op.add_column("challans", sa.Column("nic_number", sa.String(40), nullable=True))
    op.create_index("ix_challans_nic_number", "challans", ["nic_number"])


def downgrade() -> None:
    op.drop_index("ix_challans_nic_number", "challans")
    op.drop_column("challans", "nic_number")
    op.drop_index("ix_outbox_nic_batch_id", "outbox")
    op.drop_column("outbox", "nic_batch_id")
    op.drop_table("nic_batches")
