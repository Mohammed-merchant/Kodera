"""Reminder calls: the agent calls the patient before the appointment
(app/services/reminders.py). Two columns on appointments say whether that call was placed.

Revision ID: 0009
Revises: 0008
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # None = not yet; "called" = the call was placed; "failed" / "skipped" = it was not.
    op.add_column("appointments", sa.Column("reminder_status", sa.String(20), nullable=True))
    op.add_column("appointments", sa.Column("reminder_call_sid", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("appointments", "reminder_call_sid")
    op.drop_column("appointments", "reminder_status")
