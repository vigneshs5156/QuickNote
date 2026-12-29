"""Open orders get a number that restarts each day; the table or customer name becomes optional.

Revision ID: 0010
Revises: 0009
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("stores") as batch:
        batch.add_column(sa.Column("order_day", sa.String(length=10), nullable=False, server_default=""))
        batch.add_column(sa.Column("next_order_number", sa.Integer(), nullable=False, server_default="1"))
    with op.batch_alter_table("open_orders") as batch:
        batch.add_column(sa.Column("number", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("order_day", sa.String(length=10), nullable=False, server_default=""))
        batch.alter_column("label_key", existing_type=sa.String(length=40), nullable=True)


def downgrade() -> None:
    op.execute("UPDATE open_orders SET label = 'Order ' || CAST(number AS VARCHAR) || ' ' || order_day WHERE label = ''")
    op.execute("UPDATE open_orders SET label_key = LOWER(label) WHERE label_key IS NULL")
    with op.batch_alter_table("open_orders") as batch:
        batch.alter_column("label_key", existing_type=sa.String(length=40), nullable=False)
        batch.drop_column("order_day")
        batch.drop_column("number")
    with op.batch_alter_table("stores") as batch:
        batch.drop_column("next_order_number")
        batch.drop_column("order_day")
