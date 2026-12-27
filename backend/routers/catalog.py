"""Products, categories and stock."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from database import get_db
from models import (
    CategoryIn, CategoryOut, ImportResult, ProductCreate, ProductIn, ProductList, ProductOut, StockAdjustment,
    StockMovementOut,
)
from services.catalog import (
    category_counts, create_product, export_products_csv, import_products_csv, move_stock, name_key, product_out,
    update_product,
)
from services.security import audit, current_user, is_manager, require_role
from tables import BillItem, Category, Product, ProductImage, StockMovement, User

router = APIRouter(prefix="/api", tags=["catalogue"])


# ── Categories ──────────────────────────────────────────────────────────────

@router.get("/categories", response_model=list[CategoryOut])
def list_categories(_: User = Depends(current_user), db: Session = Depends(get_db)):
    counts = category_counts(db)
    return [CategoryOut(id=c.id, name=c.name, product_count=counts.get(c.id, 0)) for c in db.scalars(select(Category).order_by(Category.name_key))]


@router.post("/categories", response_model=CategoryOut, status_code=201)
def add_category(payload: CategoryIn, user: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    if db.scalar(select(Category).where(Category.name_key == name_key(payload.name))):
        raise HTTPException(status_code=400, detail="That category already exists.")
    category = Category(name=" ".join(payload.name.split()), name_key=name_key(payload.name))
    db.add(category)
    db.commit()
    return CategoryOut(id=category.id, name=category.name)


@router.patch("/categories/{category_id}", response_model=CategoryOut)
def rename_category(category_id: int, payload: CategoryIn, _: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    category = db.get(Category, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="No such category.")
    if db.scalar(select(Category).where(Category.name_key == name_key(payload.name), Category.id != category_id)):
        raise HTTPException(status_code=400, detail="That category already exists.")
    category.name, category.name_key = " ".join(payload.name.split()), name_key(payload.name)
    db.commit()
    return CategoryOut(id=category.id, name=category.name, product_count=category_counts(db).get(category.id, 0))


@router.delete("/categories/{category_id}", status_code=204)
def delete_category(category_id: int, _: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    """Products in it become uncategorised."""
    category = db.get(Category, category_id)
    if category:
        for product in db.scalars(select(Product).where(Product.category_id == category_id)):
            product.category_id = None
        db.delete(category)
        db.commit()
    return Response(status_code=204)


# ── Products ────────────────────────────────────────────────────────────────

@router.get("/products", response_model=ProductList)
def list_products(q: str = "", category_id: int | None = None, include_inactive: bool = False, low_stock: bool = False,
                  ids: str = "", limit: int = 500, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Search by name or exact barcode, or fetch ids=1,2,3. Cashiers only see products on sale, without cost."""
    query = select(Product)
    if ids:
        try:
            query = query.where(Product.id.in_([int(part) for part in ids.split(",") if part.strip()][:500]))
        except ValueError as error:
            raise HTTPException(status_code=400, detail="ids must be numbers.") from error
    if not (include_inactive and is_manager(user)):
        query = query.where(Product.active.is_(True))
    if q.strip():
        term = q.strip()
        query = query.where(or_(Product.name_key.contains(name_key(term)), Product.barcode == term))
    if category_id is not None:
        query = query.where(Product.category_id == category_id)
    if low_stock:
        query = query.where(Product.track_stock.is_(True), or_(Product.stock <= 0, Product.stock <= Product.reorder_level))
    products = db.scalars(query.order_by(Product.name_key).limit(min(max(limit, 1), 5000))).all()
    return ProductList(items=[product_out(p, is_manager(user)) for p in products])


@router.get("/products/barcode/{barcode}", response_model=ProductOut)
def find_by_barcode(barcode: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    product = db.scalar(select(Product).where(Product.barcode == barcode.strip(), Product.active.is_(True)))
    if product is None:
        raise HTTPException(status_code=404, detail=f"No product with barcode {barcode}.")
    return product_out(product, is_manager(user))


@router.get("/products/frequent", response_model=ProductList)
def frequent_products(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Up to 12 best sellers of the last 500 bill lines, for one-tap adding at the counter."""
    recent = select(BillItem.product_id).where(BillItem.product_id.is_not(None)).order_by(BillItem.id.desc()).limit(500).subquery()
    ids = db.scalars(select(recent.c.product_id).group_by(recent.c.product_id).order_by(func.count().desc()).limit(12)).all()
    products = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(ids), Product.active.is_(True)))}
    return ProductList(items=[product_out(products[i], is_manager(user)) for i in ids if i in products])


@router.post("/products", response_model=ProductOut, status_code=201)
def add_product(payload: ProductCreate, user: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    product = create_product(db, payload, user)
    audit(db, user, "product.created", product_id=product.id, name=product.name, price=product.price)
    db.commit()
    return product_out(product, True)


@router.put("/products/{product_id}", response_model=ProductOut)
def edit_product(product_id: int, payload: ProductIn, user: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="No such product.")
    changes = update_product(db, product, payload)
    if changes:
        audit(db, user, "product.updated", product_id=product.id, name=product.name, changes=changes)
    db.commit()
    db.refresh(product)
    return product_out(product, True)


@router.delete("/products/{product_id}", status_code=204)
def delete_product(product_id: int, user: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    """Deletes a product that was never sold; a sold one is hidden instead, so old bills stay intact."""
    product = db.get(Product, product_id)
    if product is None:
        return Response(status_code=204)
    if db.scalar(select(BillItem.id).where(BillItem.product_id == product_id).limit(1)):
        product.active = False
        audit(db, user, "product.hidden", product_id=product.id, name=product.name)
    else:
        audit(db, user, "product.deleted", product_id=product.id, name=product.name)
        db.delete(product)
    db.commit()
    return Response(status_code=204)


# ── Product photos ──────────────────────────────────────────────────────────

IMAGE_TYPES = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG", "image/webp": b"RIFF"}
MAX_IMAGE_BYTES = 2 * 1024 * 1024


@router.put("/products/{product_id}/image", response_model=ProductOut)
async def upload_product_image(product_id: int, request: Request, user: User = Depends(require_role("manager")),
                               db: Session = Depends(get_db)):
    """Raw image body (JPEG, PNG or WebP, up to 2 MB). The web app shrinks photos before sending them."""
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="No such product.")
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    data = await request.body()
    magic = IMAGE_TYPES.get(content_type)
    if magic is None or not data.startswith(magic) or (content_type == "image/webp" and data[8:12] != b"WEBP"):
        raise HTTPException(status_code=400, detail="Use a JPEG, PNG or WebP photo.")
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="That photo is too large (2 MB at most).")
    image = db.get(ProductImage, product_id)
    if image is None:
        db.add(ProductImage(product_id=product_id, content_type=content_type, data=data))
    else:
        image.content_type, image.data = content_type, data
    product.image_version = (product.image_version or 0) + 1
    audit(db, user, "product.image_changed", product_id=product.id, name=product.name)
    db.commit()
    db.refresh(product)
    return product_out(product, True)


@router.delete("/products/{product_id}/image", response_model=ProductOut)
def delete_product_image(product_id: int, user: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="No such product.")
    image = db.get(ProductImage, product_id)
    if image is not None:
        db.delete(image)
    product.image_version = None
    audit(db, user, "product.image_removed", product_id=product.id, name=product.name)
    db.commit()
    db.refresh(product)
    return product_out(product, True)


@router.get("/products/{product_id}/image", include_in_schema=False)
def product_image(product_id: int, db: Session = Depends(get_db)):
    """No sign-in needed: <img> tags can't send the token, and product photos aren't private.
    The URL carries ?v=<version>, so browsers may cache each version for good."""
    image = db.get(ProductImage, product_id)
    if image is None:
        raise HTTPException(status_code=404, detail="No photo.")
    return Response(content=image.data, media_type=image.content_type,
                    headers={"Cache-Control": "public, max-age=31536000, immutable"})


@router.get("/products/export.csv")
def export_products(_: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    return Response(content="﻿" + export_products_csv(db), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="products.csv"'})


@router.post("/products/import", response_model=ImportResult)
async def import_products(request: Request, user: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    """Body: CSV text (UTF-8). Rows that fail are skipped and listed; the rest are saved."""
    body = await request.body()
    if len(body) > 5_000_000:
        raise HTTPException(status_code=413, detail="The file is too large (5 MB max).")
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        text = body.decode("latin-1")
    result = import_products_csv(db, text, user)
    audit(db, user, "product.import", created=result.created, updated=result.updated, errors=len(result.errors))
    db.commit()
    return result


# ── Stock ───────────────────────────────────────────────────────────────────

@router.post("/inventory/adjust", response_model=ProductOut)
def adjust_stock(payload: StockAdjustment, user: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    product = db.get(Product, payload.product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="No such product.")
    if not product.track_stock:
        if not payload.start_tracking:
            raise HTTPException(status_code=400, detail=f"Stock is not tracked for {product.name}. Turn it on in the product first.")
        # Untracked products never had their stock kept up to date, so counting starts from zero.
        product.track_stock, product.stock = True, 0
        db.flush()
        audit(db, user, "product.tracking_started", product_id=product.id, name=product.name)
    if payload.reason == "received":
        change = payload.quantity
    elif payload.reason == "damaged":
        change = -payload.quantity
    else:
        change = payload.quantity - float(product.stock)
    if change == 0:
        raise HTTPException(status_code=400, detail="That doesn't change the stock.")
    move_stock(db, product, change, payload.reason, user, note=payload.note)
    audit(db, user, "stock.adjusted", product_id=product.id, name=product.name, reason=payload.reason, change=change)
    db.commit()
    db.refresh(product)
    return product_out(product, True)


@router.get("/inventory/movements", response_model=list[StockMovementOut])
def stock_movements(product_id: int | None = None, limit: int = 200, _: User = Depends(require_role("manager")),
                    db: Session = Depends(get_db)):
    query = select(StockMovement, Product.name, Product.unit).join(Product)
    if product_id is not None:
        query = query.where(StockMovement.product_id == product_id)
    rows = db.execute(query.order_by(StockMovement.id.desc()).limit(min(max(limit, 1), 1000))).all()
    return [
        StockMovementOut(id=m.id, product_id=m.product_id, product_name=name, unit=unit, change=float(m.change),
                         stock_after=float(m.stock_after), reason=m.reason, note=m.note, bill_id=m.bill_id,
                         bill_number=m.bill.number if m.bill else None,
                         user_name=m.user.full_name if m.user else "System", created_at=m.created_at)
        for m, name, unit in rows
    ]
