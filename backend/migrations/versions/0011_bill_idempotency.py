"""Remember bill submission keys so retries cannot charge or deduct stock twice."""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("bills") as batch:
        batch.add_column(sa.Column("idempotency_key", sa.String(64), nullable=True))
        batch.add_column(sa.Column("request_hash", sa.String(64), nullable=True))
        batch.create_unique_constraint("uq_bills_store_idempotency", ["store_id", "idempotency_key"])


def downgrade() -> None:
    with op.batch_alter_table("bills") as batch:
        batch.drop_constraint("uq_bills_store_idempotency", type_="unique")
        batch.drop_column("request_hash")
        batch.drop_column("idempotency_key")
