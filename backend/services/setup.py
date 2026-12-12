"""Create tables on start-up and bring data over from the earlier QuickNote schema once."""

import json
import logging
from datetime import datetime, timezone

from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

import tables  # noqa: F401  (registers the tables)
from database import Base, SessionLocal, engine
from services.catalog import category_for, get_settings, name_key
from tables import Bill, BillItem, Payment, Product

logger = logging.getLogger(__name__)


def init_db() -> None:
    Base.metadata.create_all(engine)
    _add_missing_columns()
    with SessionLocal() as db:
        get_settings(db)
        _import_legacy(db)
        db.commit()


def _add_missing_columns() -> None:
    """create_all() won't alter existing tables, so add columns introduced after a database was created."""
    columns = {column["name"] for column in inspect(engine).get_columns("products")}
    if "image_version" not in columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE products ADD COLUMN image_version INTEGER"))
        logger.info("Added products.image_version")


def _import_legacy(db: Session) -> None:
    """Earlier versions kept the menu in menu_items and bills as JSON in orders. Copy them in once."""
    existing = set(inspect(engine).get_table_names())
    if "menu_items" not in existing and "orders" not in existing:
        return
    if db.scalar(select(Product.id).limit(1)) is not None:
        return

    category = category_for(db, "General")
    products: dict[str, Product] = {}
    if "menu_items" in existing:
        for name, price, cost, available in db.execute(text("SELECT name, price, cost, available FROM menu_items ORDER BY id")):
            product = Product(
                name=name, name_key=name_key(name), category_id=category.id, unit="pcs", price=int(price) * 100,
                cost=int(cost) * 100 if cost is not None else None, gst_rate=0, track_stock=False, stock=0,
                active=bool(available),
            )
            db.add(product)
            products[name_key(name)] = product
        db.flush()

    imported = 0
    if "orders" in existing:
        for items_json, total, created_at in db.execute(text("SELECT items_json, total, created_at FROM orders ORDER BY id")):
            stamp = datetime.fromisoformat(created_at)
            bill = Bill(created_at=stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc),
                        subtotal=int(total) * 100, total=int(total) * 100, discount=0, round_off=0, tax_total=0)
            cost_total, cost_missing = 0, False
            for raw in json.loads(items_json):
                product = products.get(name_key(raw["name"]))
                unit_cost = raw.get("unit_cost")
                if unit_cost is None and product is not None and product.cost is not None:
                    unit_cost = product.cost // 100
                if unit_cost is None:
                    cost_missing = True
                else:
                    cost_total += int(unit_cost) * 100 * int(raw["quantity"])
                bill.items.append(BillItem(
                    product_id=product.id if product else None, name=raw["name"], category_name="General", unit="pcs",
                    quantity=raw["quantity"], unit_price=int(raw["price"]) * 100, line_total=int(raw["total"]) * 100,
                    gst_rate=0, tax_amount=0, unit_cost=int(unit_cost) * 100 if unit_cost is not None else None,
                ))
            bill.cost_total, bill.cost_missing = cost_total, cost_missing
            bill.payments.append(Payment(method="cash", amount=int(total) * 100))
            db.add(bill)
            imported += 1

    for table in ("menu_items", "orders"):
        if table in existing:
            db.execute(text(f"ALTER TABLE {table} RENAME TO legacy_{table}"))
    logger.info("Imported %d products and %d bills from the earlier schema (old tables kept as legacy_*)", len(products), imported)
