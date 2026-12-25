"""Data retention (app/services/retention.py): how long each client keeps call recordings and
call details (transcripts, summaries, caller numbers). NULL = keep until deleted by hand.

Revision ID: 0011
Revises: 0010
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("recording_retention_days", sa.Integer(), nullable=True))
    op.add_column("tenants", sa.Column("transcript_retention_days", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("tenants", "transcript_retention_days")
    op.drop_column("tenants", "recording_retention_days")
