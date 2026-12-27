"""Products, categories, stock movements and store settings."""

import csv
import io

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models import ImportResult, ProductCreate, ProductIn, ProductOut
from services.subscriptions import check_room_for_product
from tables import Category, Product, StockMovement, StoreSettings, User

UNITS = {"pcs", "kg", "g", "l", "ml", "pack"}


def name_key(name: str) -> str:
    return " ".join(name.split()).casefold()


def get_settings(db: Session) -> StoreSettings:
    """The signed-in store's settings (queries are limited to that store)."""
    settings = db.scalar(select(StoreSettings))
    if settings is None:
        settings = StoreSettings()
        db.add(settings)
        db.flush()
    return settings


def product_out(product: Product, show_cost: bool) -> ProductOut:
    stock = float(product.stock or 0)
    reorder = float(product.reorder_level) if product.reorder_level is not None else None
    return ProductOut(
        id=product.id, name=product.name, barcode=product.barcode, category_id=product.category_id,
        category_name=product.category.name if product.category else "", unit=product.unit, mrp=product.mrp,
        price=product.price, cost=product.cost if show_cost else None, gst_rate=float(product.gst_rate),
        hsn_code=product.hsn_code,
        track_stock=product.track_stock, stock=stock, reorder_level=reorder,
        low_stock=product.track_stock and (stock <= 0 or (reorder is not None and stock <= reorder)),
        active=product.active,
        image_url=f"/api/products/{product.id}/image?v={product.image_version}" if product.image_version else None,
    )


def move_stock(db: Session, product: Product, change: float, reason: str, user: User | None,
               bill_id: int | None = None, note: str = "") -> None:
    """Change stock atomically in SQL, so two counters selling the same item can't lose an update."""
    product.stock = Product.stock + change
    db.flush()
    db.refresh(product, ["stock"])
    db.add(StockMovement(product_id=product.id, change=change, stock_after=float(product.stock), reason=reason,
                         note=note, bill_id=bill_id, user_id=user.id if user else None))


def category_for(db: Session, name: str) -> Category | None:
    name = " ".join(name.split())
    if not name:
        return None
    category = db.scalar(select(Category).where(Category.name_key == name_key(name)))
    if category is None:
        category = Category(name=name, name_key=name_key(name))
        db.add(category)
        db.flush()
    return category


def _check_product(db: Session, data: ProductIn, product_id: int | None) -> None:
    if data.mrp is not None and data.price > data.mrp:
        raise HTTPException(status_code=400, detail="Selling price cannot be more than MRP.")
    if data.category_id is not None and db.get(Category, data.category_id) is None:
        raise HTTPException(status_code=400, detail="That category no longer exists.")
    clash = db.scalar(select(Product).where(Product.name_key == name_key(data.name), Product.id != (product_id or 0)))
    if clash:
        raise HTTPException(status_code=400, detail=f"Another product is already called {clash.name}.")
    if data.barcode:
        clash = db.scalar(select(Product).where(Product.barcode == data.barcode, Product.id != (product_id or 0)))
        if clash:
            raise HTTPException(status_code=400, detail=f"Barcode {data.barcode} is already used by {clash.name}.")


def apply_product(product: Product, data: ProductIn) -> None:
    product.name = " ".join(data.name.split())
    product.name_key = name_key(data.name)
    product.barcode = data.barcode or None
    product.category_id = data.category_id
    product.unit = data.unit
    product.mrp = data.mrp
    product.price = data.price
    product.cost = data.cost
    product.gst_rate = data.gst_rate
    product.hsn_code = data.hsn_code or None
    product.track_stock = data.track_stock
    product.reorder_level = data.reorder_level
    product.active = data.active


def create_product(db: Session, data: ProductCreate, user: User) -> Product:
    _check_product(db, data, None)
    if data.active:
        check_room_for_product(db)
    product = Product(stock=0)
    apply_product(product, data)
    db.add(product)
    db.flush()
    if data.opening_stock and data.track_stock:
        move_stock(db, product, data.opening_stock, "opening", user)
    return product


def update_product(db: Session, product: Product, data: ProductIn) -> dict:
    _check_product(db, data, product.id)
    if data.active and not product.active:
        check_room_for_product(db)
    before = {"price": product.price, "cost": product.cost, "mrp": product.mrp, "active": product.active}
    apply_product(product, data)
    after = {"price": product.price, "cost": product.cost, "mrp": product.mrp, "active": product.active}
    return {key: [before[key], after[key]] for key in before if before[key] != after[key]}


# ── CSV import / export ─────────────────────────────────────────────────────

CSV_COLUMNS = ["name", "barcode", "category", "unit", "mrp", "price", "cost", "gst_rate", "hsn_code", "stock", "reorder_level", "track_stock", "active"]


def _rupees(paise: int | None) -> str:
    return "" if paise is None else f"{paise / 100:.2f}"


def _paise(value: str, field: str, required: bool = False) -> int | None:
    value = value.strip().replace("₹", "").replace(",", "")
    if not value:
        if required:
            raise ValueError(f"{field} is required")
        return None
    amount = float(value)
    if amount < 0:
        raise ValueError(f"{field} cannot be negative")
    return int(round(amount * 100))


def export_products_csv(db: Session) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_COLUMNS)
    for product in db.scalars(select(Product).order_by(Product.name_key)):
        writer.writerow([
            product.name, product.barcode or "", product.category.name if product.category else "", product.unit,
            _rupees(product.mrp), _rupees(product.price), _rupees(product.cost), f"{float(product.gst_rate):g}",
            product.hsn_code or "",
            f"{float(product.stock):g}", "" if product.reorder_level is None else f"{float(product.reorder_level):g}",
            "yes" if product.track_stock else "no", "yes" if product.active else "no",
        ])
    return out.getvalue()


def import_products_csv(db: Session, text: str, user: User) -> ImportResult:
    """Create or update products by name (or barcode). Prices are in rupees. stock sets the counted stock."""
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    if not reader.fieldnames or "name" not in [f.strip().lower() for f in reader.fieldnames] or "price" not in [f.strip().lower() for f in reader.fieldnames]:
        raise HTTPException(status_code=400, detail="The CSV needs at least 'name' and 'price' columns. Export products to see the format.")
    created = updated = 0
    errors: list[str] = []
    for line_number, raw in enumerate(reader, start=2):
        row = {(key or "").strip().lower(): (value or "").strip() for key, value in raw.items()}
        if not any(row.values()):
            continue
        try:
            with db.begin_nested():
                unit = (row.get("unit") or "pcs").lower()
                if unit not in UNITS:
                    raise ValueError(f"unit must be one of {', '.join(sorted(UNITS))}")
                flag = lambda key, default: (row.get(key) or default).lower() in {"yes", "y", "true", "1"}
                category = category_for(db, row.get("category", ""))
                product = None
                if row.get("barcode"):
                    product = db.scalar(select(Product).where(Product.barcode == row["barcode"]))
                if product is None:
                    product = db.scalar(select(Product).where(Product.name_key == name_key(row.get("name", ""))))
                # An older CSV without the column keeps the codes already set.
                has_hsn = "hsn_code" in row or "hsn" in row
                hsn = (row.get("hsn_code") or row.get("hsn") or "").replace(" ", "") or None
                data = ProductIn(
                    name=row.get("name", ""), barcode=row.get("barcode") or None, category_id=category.id if category else None,
                    unit=unit, mrp=_paise(row.get("mrp", ""), "mrp"), price=_paise(row.get("price", ""), "price", required=True),
                    cost=_paise(row.get("cost", ""), "cost"), gst_rate=float(row.get("gst_rate") or 0),
                    hsn_code=hsn if (has_hsn or product is None) else product.hsn_code,
                    track_stock=flag("track_stock", "yes"),
                    reorder_level=float(row["reorder_level"]) if row.get("reorder_level") else None,
                    active=flag("active", "yes"),
                )
                stock = float(row["stock"]) if row.get("stock") else None
                if product is None:
                    product = create_product(db, ProductCreate(**data.model_dump(), opening_stock=max(stock or 0, 0)), user)
                    created += 1
                else:
                    update_product(db, product, data)
                    if stock is not None and product.track_stock and abs(float(product.stock) - stock) > 1e-9:
                        move_stock(db, product, stock - float(product.stock), "correction", user, note="CSV import")
                    updated += 1
        except HTTPException as error:
            errors.append(f"Row {line_number}: {error.detail}")
        except (ValueError, IntegrityError) as error:
            message = str(error).splitlines()[0]
            errors.append(f"Row {line_number}: {message}")
        if len(errors) >= 50:
            errors.append("Stopped after 50 errors.")
            break
    return ImportResult(created=created, updated=updated, errors=errors)


def category_counts(db: Session) -> dict[int, int]:
    return dict(db.execute(select(Product.category_id, func.count()).where(Product.category_id.is_not(None)).group_by(Product.category_id)).all())
