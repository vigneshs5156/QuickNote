"""Many stores in one database.

Adds a stores table and a store_id to every table that belongs to a store. Usernames, category and product
names, barcodes and customer phones become unique within a store instead of across the whole database, and
bills get a number that counts up within each store.

An existing database becomes store 1. Its store code comes from the store name ("Fresh Mart" → fresh-mart);
staff type it when they sign in. Bill numbers carry on from the old bill ids, so printed receipts still match.

Revision ID: 0002
Revises: 0001
"""

import logging
import re
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

logger = logging.getLogger("alembic.runtime.migration")

STORE_TABLES = [
    "users", "store_settings", "categories", "products", "customers", "bills", "bill_items", "payments",
    "stock_movements", "audit_log",
]

# table: [(column that was unique on its own, or None), new constraint name, its columns]
UNIQUES = {
    "users": [("username", "uq_users_store_username", ["store_id", "username"])],
    "store_settings": [(None, "uq_store_settings_store", ["store_id"])],
    "categories": [("name_key", "uq_categories_store_name", ["store_id", "name_key"])],
    "products": [
        ("name_key", "uq_products_store_name", ["store_id", "name_key"]),
        ("barcode", "uq_products_store_barcode", ["store_id", "barcode"]),
    ],
    "customers": [("phone", "uq_customers_store_phone", ["store_id", "phone"])],
    "bills": [(None, "uq_bills_store_number", ["store_id", "number"])],
}

# SQLite leaves the old unique constraints unnamed; batch mode names them by this pattern so they can be dropped.
NAMING = {"uq": "uq_%(table_name)s_%(column_0_name)s"}


def _store_code(name: str) -> str:
    code = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")[:30].strip("-")
    return code if len(code) >= 3 else "store-1"


def _old_unique(bind, table: str, column: str) -> str | None:
    for constraint in sa.inspect(bind).get_unique_constraints(table):
        if constraint["column_names"] == [column]:
            return constraint["name"] or f"uq_{table}_{column}"
    return None


def upgrade() -> None:
    bind = op.get_bind()
    sqlite = bind.dialect.name == "sqlite"

    op.create_table(
        "stores",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("next_bill_number", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_stores_code"),
    )

    has_data = any(bind.execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first()
                   for table in ("users", "products", "bills", "customers"))
    if has_data:
        name = bind.execute(sa.text("SELECT name FROM store_settings ORDER BY id LIMIT 1")).scalar() or ""
        next_bill = (bind.execute(sa.text("SELECT MAX(id) FROM bills")).scalar() or 0) + 1
        now = datetime.now(timezone.utc)
        stores = sa.table("stores", sa.column("id", sa.Integer), sa.column("code", sa.String),
                          sa.column("status", sa.String), sa.column("next_bill_number", sa.Integer),
                          sa.column("created_at", sa.DateTime(timezone=True)))
        op.bulk_insert(stores, [{"id": 1, "code": _store_code(name), "status": "active", "next_bill_number": next_bill,
                                 "created_at": now.replace(tzinfo=None) if sqlite else now}])
        if not sqlite:
            op.execute("SELECT setval(pg_get_serial_sequence('stores', 'id'), 1)")
        op.execute("DELETE FROM store_settings WHERE id <> (SELECT MIN(id) FROM store_settings)")
        logger.info("Existing data is now store 1 with store code %r", _store_code(name))
    else:
        # Earlier versions created a settings row before anyone signed up; it belongs to no store.
        op.execute("DELETE FROM store_settings")

    for table in STORE_TABLES:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("store_id", sa.Integer(), nullable=True))
            if table == "bills":
                batch.add_column(sa.Column("number", sa.Integer(), nullable=True))
        if has_data:
            op.execute(f"UPDATE {table} SET store_id = 1")
        if table == "bills":
            op.execute("UPDATE bills SET number = id")

        old_uniques = {column: _old_unique(bind, table, column) for column, _, _ in UNIQUES.get(table, []) if column}
        with op.batch_alter_table(table, naming_convention=NAMING) as batch:
            batch.alter_column("store_id", existing_type=sa.Integer(), nullable=False)
            batch.create_index(f"ix_{table}_store_id", ["store_id"])
            batch.create_foreign_key(f"fk_{table}_store_id", "stores", ["store_id"], ["id"], ondelete="CASCADE")
            if table == "bills":
                batch.alter_column("number", existing_type=sa.Integer(), nullable=False)
                batch.drop_index("bills_status_created")
                batch.create_index("bills_store_status_created", ["store_id", "status", "created_at"])
            for column, name, columns in UNIQUES.get(table, []):
                if old_uniques.get(column):
                    batch.drop_constraint(old_uniques[column], type_="unique")
                batch.create_unique_constraint(name, columns)


def downgrade() -> None:
    raise NotImplementedError("Going back to one store per database would mix stores together. Restore a backup instead.")
