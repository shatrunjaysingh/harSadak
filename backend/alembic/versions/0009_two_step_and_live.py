"""Two-step sign-in; frame clock; live GPS; camera health.

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    op.add_column("officers", sa.Column("totp_secret_encrypted", sa.Text(), nullable=True))
    op.add_column("officers", sa.Column("totp_pending_encrypted", sa.Text(), nullable=True))
    op.add_column("officers", sa.Column("totp_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("officers", sa.Column("totp_last_step", sa.BigInteger(), nullable=True))
    op.add_column("officers", sa.Column("recovery_codes", sa.JSON(), nullable=True))
    op.add_column("detections", sa.Column("clock", sa.JSON(), nullable=True))
    op.add_column("cameras", sa.Column("health", sa.JSON(), nullable=True))
    op.add_column("cameras", sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "gps_fixes",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("camera_id", sa.String(64), sa.ForeignKey("cameras.id"), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lat", sa.Float(), nullable=False),
        sa.Column("lon", sa.Float(), nullable=False),
        sa.Column("accuracy_m", sa.Float(), nullable=True),
        sa.Column("speed_kmh", sa.Float(), nullable=True),
        sa.Column("heading_deg", sa.Float(), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_by", sa.String(64), nullable=True),
    )
    op.create_index("ix_gps_fixes_camera_at", "gps_fixes", ["camera_id", "at"])


def downgrade() -> None:
    op.drop_index("ix_gps_fixes_camera_at", "gps_fixes")
    op.drop_table("gps_fixes")
    for t, c in (("cameras", "last_seen_at"), ("cameras", "health"), ("detections", "clock"),
                 ("officers", "recovery_codes"), ("officers", "totp_last_step"), ("officers", "totp_enabled"),
                 ("officers", "totp_pending_encrypted"), ("officers", "totp_secret_encrypted")):
        op.drop_column(t, c)
