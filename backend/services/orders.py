"""SQLite storage and recent ordering frequency for submitted orders."""

import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from models import MenuItem, Order, OrderItem

_DB_PATH = Path(__file__).resolve().parent.parent / "orders.sqlite3"


def initialize_orders() -> None:
    with closing(sqlite3.connect(_DB_PATH)) as connection, connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY,
                items_json TEXT NOT NULL,
                total INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        connection.execute("CREATE INDEX IF NOT EXISTS orders_by_date ON orders (created_at)")


def save_order(items: list[OrderItem]) -> Order:
    total = sum(item.total for item in items)
    created_at = datetime.now(timezone.utc).isoformat()
    items_json = json.dumps([item.model_dump() for item in items])
    with closing(sqlite3.connect(_DB_PATH)) as connection, connection:
        cursor = connection.execute(
            "INSERT INTO orders (items_json, total, created_at) VALUES (?, ?, ?)",
            (items_json, total, created_at),
        )
        order = Order(id=cursor.lastrowid, items=items, total=total, created_at=created_at)
    return order


def list_orders() -> list[Order]:
    with closing(sqlite3.connect(_DB_PATH)) as connection:
        return [
            Order(id=order_id, items=json.loads(items_json), total=total, created_at=created_at)
            for order_id, items_json, total, created_at in connection.execute(
                "SELECT id, items_json, total, created_at FROM orders ORDER BY id"
            )
        ]


def frequently_ordered(menu: list[MenuItem]) -> list[MenuItem]:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    counts: Counter[str] = Counter()
    with closing(sqlite3.connect(_DB_PATH)) as connection:
        for (items_json,) in connection.execute(
            "SELECT items_json FROM orders WHERE created_at >= ?", (cutoff,)
        ):
            counts.update({
                item["name"].casefold()
                for item in json.loads(items_json)
                if item["quantity"] > 0
            })

    candidates = [item for item in menu if counts[item.name.casefold()]]
    return sorted(candidates, key=lambda item: (-counts[item.name.casefold()], item.name.casefold()))[:3]
