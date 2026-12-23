"""Messages through Indicus, the helpline lookups and alert phones.

Mobile numbers stay encrypted; a keyed fingerprint (HMAC) sits beside them so the
helpline can find "the notices for this verified mobile" without decrypting every row.

Revision ID: 0012
Revises: 0011
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade() -> None:
    op.add_column("vehicle_lookups", sa.Column("owner_phone_hash", sa.String(64), nullable=True))
    op.create_index("ix_vehicle_lookups_owner_phone_hash", "vehicle_lookups", ["owner_phone_hash"])
    op.add_column("citizen_reports", sa.Column("owner_phone_hash", sa.String(64), nullable=True))
    op.add_column("citizen_reports", sa.Column("reporter_phone_hash", sa.String(64), nullable=True))
    op.create_index("ix_citizen_reports_owner_phone_hash", "citizen_reports", ["owner_phone_hash"])
    op.create_index("ix_citizen_reports_reporter_phone_hash", "citizen_reports", ["reporter_phone_hash"])
    op.add_column("officers", sa.Column("phone_encrypted", sa.Text(), nullable=True))
    op.add_column("officers", sa.Column("phone_hint", sa.String(16), nullable=True))
    op.add_column("officers", sa.Column("camera_alerts", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("outbox", sa.Column("facts", sa.JSON(), nullable=True))
    op.add_column("outbox", sa.Column("channel", sa.String(12), nullable=True))
    op.add_column("outbox", sa.Column("delivery", sa.String(12), nullable=True))
    op.add_column("outbox", sa.Column("next_try_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for c in ("next_try_at", "delivery", "channel", "facts"):
        op.drop_column("outbox", c)
    for c in ("camera_alerts", "phone_hint", "phone_encrypted"):
        op.drop_column("officers", c)
    op.drop_index("ix_citizen_reports_reporter_phone_hash", "citizen_reports")
    op.drop_index("ix_citizen_reports_owner_phone_hash", "citizen_reports")
    op.drop_column("citizen_reports", "reporter_phone_hash")
    op.drop_column("citizen_reports", "owner_phone_hash")
    op.drop_index("ix_vehicle_lookups_owner_phone_hash", "vehicle_lookups")
    op.drop_column("vehicle_lookups", "owner_phone_hash")
