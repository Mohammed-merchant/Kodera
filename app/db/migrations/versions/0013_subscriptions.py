"""Online payments (Razorpay subscriptions): subscriptions, the Razorpay plan id of each plan,
and the payment id of each invoice (a payment is recorded once).

Revision ID: 0013
Revises: 0012
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("plans", sa.Column("razorpay_plan_id", sa.String(40), nullable=True))
    op.add_column("invoices", sa.Column("payment_id", sa.String(40), nullable=True))
    op.create_unique_constraint("uq_invoices_payment_id", "invoices", ["payment_id"])
    op.create_table(
        "subscriptions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("razorpay_subscription_id", sa.String(40), nullable=False, unique=True),
        sa.Column("plan_key", sa.String(32), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="created"),
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("tenants.id", ondelete="SET NULL"),
            nullable=True,
            unique=True,
        ),
        sa.Column("business_name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(200), nullable=False),
        sa.Column("phone", sa.String(32), nullable=False, server_default=""),
        sa.Column("industry", sa.String(40), nullable=False, server_default="other"),
        sa.Column("current_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("subscriptions")
    op.drop_constraint("uq_invoices_payment_id", "invoices")
    op.drop_column("invoices", "payment_id")
    op.drop_column("plans", "razorpay_plan_id")
