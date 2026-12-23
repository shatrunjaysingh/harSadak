"""Case numbers from a sequence, carrying on from the count used before.

Revision ID: 0022
Revises: 0021
"""

from alembic import op

revision = "0022"
down_revision = "0021"


def upgrade() -> None:
    op.execute("CREATE SEQUENCE IF NOT EXISTS case_number_seq")
    # The next number is the old count + 1, as before.
    op.execute("SELECT setval('case_number_seq', GREATEST((SELECT count(*) FROM cases), 1), "
               "(SELECT count(*) FROM cases) > 0)")


def downgrade() -> None:
    op.execute("DROP SEQUENCE IF EXISTS case_number_seq")
