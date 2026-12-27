"""Subscription plans and payments.

Adds the plans (Free, Basic, Pro; admins can change them later), each store's plan and paid-until date,
and the payments stores make. Stores that already exist get a 30-day trial of Pro, so nobody loses
anything on the day of the upgrade.

Revision ID: 0004
Revises: 0003
"""

from datetime import datetime, timedelta, timezone

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

EXISTING_STORE_TRIAL = timedelta(days=30)

# Prices in paise, GST included. max_* None means no limit.
PLANS = [
    {"code": "free", "name": "Free", "sort_order": 0, "monthly_price": 0, "yearly_price": 0, "max_users": 1,
     "max_products": 100, "voice_entry": False, "description": "For a one-person shop getting started."},
    {"code": "basic", "name": "Basic", "sort_order": 1, "monthly_price": 29900, "yearly_price": 299000, "max_users": 3,
     "max_products": 1000, "voice_entry": True, "description": "For a small shop with a couple of helpers."},
    {"code": "pro", "name": "Pro", "sort_order": 2, "monthly_price": 59900, "yearly_price": 599000, "max_users": None,
     "max_products": None, "voice_entry": True, "description": "For busy stores: any number of staff and products."},
]


def upgrade() -> None:
    sqlite = op.get_bind().dialect.name == "sqlite"
    plans = op.create_table(
        "plans",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=40), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("monthly_price", sa.Integer(), nullable=False),
        sa.Column("yearly_price", sa.Integer(), nullable=False),
        sa.Column("max_users", sa.Integer(), nullable=True),
        sa.Column("max_products", sa.Integer(), nullable=True),
        sa.Column("voice_entry", sa.Boolean(), nullable=False),
        sa.Column("offered", sa.Boolean(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_plans_code"),
    )
    op.bulk_insert(plans, [{**plan, "offered": True} for plan in PLANS])

    op.create_table(
        "subscription_payments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("store_id", sa.Integer(), nullable=False),
        sa.Column("plan_id", sa.Integer(), nullable=False),
        sa.Column("billing_period", sa.String(length=8), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("method", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("provider_order_id", sa.String(length=64), nullable=True),
        sa.Column("provider_payment_id", sa.String(length=64), nullable=True),
        sa.Column("reference", sa.String(length=120), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("recorded_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], name="fk_subscription_payments_store_id", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["plan_id"], ["plans.id"], name="fk_subscription_payments_plan_id"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], name="fk_subscription_payments_created_by_id", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["recorded_by_id"], ["platform_admins.id"], name="fk_subscription_payments_recorded_by_id", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider_order_id", name="uq_subscription_payments_order"),
    )
    with op.batch_alter_table("subscription_payments") as batch:
        batch.create_index("ix_subscription_payments_store_id", ["store_id"])
        batch.create_index("ix_subscription_payments_status", ["status"])
        batch.create_index("ix_subscription_payments_created_at", ["created_at"])

    with op.batch_alter_table("stores") as batch:
        batch.add_column(sa.Column("plan_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("billing_period", sa.String(length=8), nullable=False, server_default="monthly"))
        batch.add_column(sa.Column("paid_until", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("trial_ends_at", sa.DateTime(timezone=True), nullable=True))
        batch.create_foreign_key("fk_stores_plan_id", "plans", ["plan_id"], ["id"])

    trial_end = datetime.now(timezone.utc) + EXISTING_STORE_TRIAL
    op.get_bind().execute(
        sa.text("UPDATE stores SET plan_id = (SELECT id FROM plans WHERE code = 'pro'), trial_ends_at = :end"),
        {"end": trial_end.replace(tzinfo=None).isoformat(sep=" ") if sqlite else trial_end},
    )


def downgrade() -> None:
    with op.batch_alter_table("stores") as batch:
        batch.drop_constraint("fk_stores_plan_id", type_="foreignkey")
        batch.drop_column("trial_ends_at")
        batch.drop_column("paid_until")
        batch.drop_column("billing_period")
        batch.drop_column("plan_id")
    op.drop_table("subscription_payments")
    op.drop_table("plans")
