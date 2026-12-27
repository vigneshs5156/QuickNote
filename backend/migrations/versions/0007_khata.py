"""Khata (customer credit): a balance and credit limit per customer, a ledger of every change, and khata payments
taken in cash on cash drawer shifts.

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("customers") as batch:
        batch.add_column(sa.Column("balance", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("credit_limit", sa.Integer(), nullable=True))
    with op.batch_alter_table("shifts") as batch:
        batch.add_column(sa.Column("cash_collections", sa.Integer(), nullable=False, server_default="0"))
    op.create_table(
        "customer_ledger",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("store_id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("balance_after", sa.Integer(), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=True),
        sa.Column("bill_id", sa.Integer(), nullable=True),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["bill_id"], ["bills.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("customer_ledger") as batch:
        batch.create_index("ix_customer_ledger_store_id", ["store_id"])
        batch.create_index("ix_customer_ledger_customer_id", ["customer_id"])
        batch.create_index("ix_customer_ledger_created_at", ["created_at"])


def downgrade() -> None:
    op.drop_table("customer_ledger")
    with op.batch_alter_table("shifts") as batch:
        batch.drop_column("cash_collections")
    with op.batch_alter_table("customers") as batch:
        batch.drop_column("credit_limit")
        batch.drop_column("balance")
