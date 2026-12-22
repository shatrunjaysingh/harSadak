"""Our patrol vehicles, camera streams and approvals, field shifts and marks.

Revision ID: 0010
Revises: 0009
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade() -> None:
    op.create_table(
        "vehicles",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("registration", sa.String(16), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("jurisdiction_path", sa.String(64), nullable=False, index=True),
        sa.Column("operator", sa.String(16), nullable=False, server_default="own"),
        sa.Column("authorisation_ref", sa.String(160), nullable=True),
        sa.Column("authorisation_expires", sa.Date(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.add_column("cameras", sa.Column("stream_encrypted", sa.Text(), nullable=True))
    op.add_column("cameras", sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("cameras", sa.Column("ingest", sa.String(8), nullable=False, server_default="stream"))
    op.add_column("cameras", sa.Column("vehicle_id", sa.String(32), sa.ForeignKey("vehicles.id"), nullable=True))
    op.add_column("cameras", sa.Column("mount", sa.String(16), nullable=True))
    op.add_column("cameras", sa.Column("device_approval_expires", sa.Date(), nullable=True))
    op.add_column("gps_fixes", sa.Column("vehicle_id", sa.String(32), sa.ForeignKey("vehicles.id"), nullable=True))
    op.alter_column("gps_fixes", "camera_id", nullable=True)
    op.create_index("ix_gps_fixes_vehicle_at", "gps_fixes", ["vehicle_id", "at"])
    op.create_table(
        "shifts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("officer_id", sa.Uuid(), sa.ForeignKey("officers.id"), nullable=False),
        sa.Column("vehicle_id", sa.String(32), sa.ForeignKey("vehicles.id"), nullable=True),
        sa.Column("jurisdiction_path", sa.String(64), nullable=False, index=True),
        sa.Column("assignment", sa.JSON(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("phone_clock_offset_ms", sa.Float(), nullable=True),
        sa.Column("bodycam_id", sa.String(64), nullable=True),
    )
    op.create_table(
        "shift_marks",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("shift_id", sa.Uuid(), sa.ForeignKey("shifts.id"), nullable=False, index=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("violation", sa.String(24), nullable=False),
        sa.Column("lat", sa.Float(), nullable=True),
        sa.Column("lon", sa.Float(), nullable=True),
        sa.Column("note", sa.String(200), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("shift_marks")
    op.drop_table("shifts")
    op.drop_index("ix_gps_fixes_vehicle_at", "gps_fixes")
    op.alter_column("gps_fixes", "camera_id", nullable=False)
    op.drop_column("gps_fixes", "vehicle_id")
    for c in ("device_approval_expires", "mount", "vehicle_id", "ingest", "enabled", "stream_encrypted"):
        op.drop_column("cameras", c)
    op.drop_table("vehicles")
