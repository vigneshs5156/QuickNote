"""GST invoices and returns.

- HSN codes on products and bill lines.
- Invoice numbers per financial year ("FM/25-26/42"), with an optional store prefix. Existing bills get numbers
  in their own financial year, in bill order.
- A business buyer's GSTIN and name on a bill (B2B).
- Credit notes: goods taken back against a bill, and the refund.

Revision ID: 0005
Revises: 0004
"""

from datetime import datetime, timedelta, timezone

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

IST = timezone(timedelta(hours=5, minutes=30))


def _fiscal_year(moment) -> str:
    if isinstance(moment, str):
        moment = datetime.fromisoformat(moment)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    local = moment.astimezone(IST)
    start = local.year if local.month >= 4 else local.year - 1
    return f"{start % 100:02d}-{(start + 1) % 100:02d}"


def upgrade() -> None:
    with op.batch_alter_table("products") as batch:
        batch.add_column(sa.Column("hsn_code", sa.String(length=8), nullable=True))
    with op.batch_alter_table("store_settings") as batch:
        batch.add_column(sa.Column("invoice_prefix", sa.String(length=4), nullable=False, server_default=""))
    with op.batch_alter_table("bill_items") as batch:
        batch.add_column(sa.Column("hsn_code", sa.String(length=8), nullable=True))
        batch.add_column(sa.Column("returned_quantity", sa.Numeric(12, 3), nullable=False, server_default="0"))
    with op.batch_alter_table("bills") as batch:
        batch.add_column(sa.Column("invoice_no", sa.String(length=16), nullable=True))
        batch.add_column(sa.Column("buyer_gstin", sa.String(length=15), nullable=True))
        batch.add_column(sa.Column("buyer_name", sa.String(length=120), nullable=True))
        batch.add_column(sa.Column("refunded", sa.Integer(), nullable=False, server_default="0"))

    counters = op.create_table(
        "document_counters",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("store_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("fiscal_year", sa.String(length=5), nullable=False),
        sa.Column("next_number", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("store_id", "kind", "fiscal_year", name="uq_document_counters"),
    )
    with op.batch_alter_table("document_counters") as batch:
        batch.create_index("ix_document_counters_store_id", ["store_id"])

    op.create_table(
        "credit_notes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("store_id", sa.Integer(), nullable=False),
        sa.Column("note_no", sa.String(length=16), nullable=False),
        sa.Column("bill_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("refund_method", sa.String(length=8), nullable=False),
        sa.Column("subtotal", sa.Integer(), nullable=False),
        sa.Column("round_off", sa.Integer(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("tax_total", sa.Integer(), nullable=False),
        sa.Column("cost_total", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["bill_id"], ["bills.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("store_id", "note_no", name="uq_credit_notes_store_no"),
    )
    with op.batch_alter_table("credit_notes") as batch:
        batch.create_index("ix_credit_notes_store_id", ["store_id"])
        batch.create_index("ix_credit_notes_bill_id", ["bill_id"])
        batch.create_index("ix_credit_notes_created_at", ["created_at"])

    op.create_table(
        "credit_note_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("store_id", sa.Integer(), nullable=False),
        sa.Column("credit_note_id", sa.Integer(), nullable=False),
        sa.Column("bill_item_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("category_name", sa.String(length=60), nullable=False),
        sa.Column("unit", sa.String(length=8), nullable=False),
        sa.Column("hsn_code", sa.String(length=8), nullable=True),
        sa.Column("gst_rate", sa.Numeric(5, 2), nullable=False),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("tax_amount", sa.Integer(), nullable=False),
        sa.Column("unit_cost", sa.Integer(), nullable=True),
        sa.Column("restocked", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["credit_note_id"], ["credit_notes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["bill_item_id"], ["bill_items.id"]),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("credit_note_items") as batch:
        batch.create_index("ix_credit_note_items_store_id", ["store_id"])
        batch.create_index("ix_credit_note_items_credit_note_id", ["credit_note_id"])
        batch.create_index("ix_credit_note_items_bill_item_id", ["bill_item_id"])

    # Number the bills already made: a series per store and financial year, in bill order.
    connection = op.get_bind()
    rows = connection.execute(sa.text("SELECT id, store_id, created_at FROM bills ORDER BY store_id, number")).all()
    next_numbers: dict[tuple[int, str], int] = {}
    for bill_id, store_id, created_at in rows:
        year = _fiscal_year(created_at)
        number = next_numbers.get((store_id, year), 1)
        next_numbers[(store_id, year)] = number + 1
        connection.execute(sa.text("UPDATE bills SET invoice_no = :no WHERE id = :id"), {"no": f"{year}/{number}", "id": bill_id})
    if next_numbers:
        op.bulk_insert(counters, [
            {"store_id": store_id, "kind": "invoice", "fiscal_year": year, "next_number": number}
            for (store_id, year), number in next_numbers.items()
        ])


def downgrade() -> None:
    op.drop_table("credit_note_items")
    op.drop_table("credit_notes")
    op.drop_table("document_counters")
    with op.batch_alter_table("bills") as batch:
        batch.drop_column("refunded")
        batch.drop_column("buyer_name")
        batch.drop_column("buyer_gstin")
        batch.drop_column("invoice_no")
    with op.batch_alter_table("bill_items") as batch:
        batch.drop_column("returned_quantity")
        batch.drop_column("hsn_code")
    with op.batch_alter_table("store_settings") as batch:
        batch.drop_column("invoice_prefix")
    with op.batch_alter_table("products") as batch:
        batch.drop_column("hsn_code")
