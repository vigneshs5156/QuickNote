"""Open orders, for food shops: a table or customer orders, eats, orders more, and pays when they leave.

Each new order gets the day's next number (Order #1, #2… restarting at the shop's midnight) and can also carry an
optional label ("Table 3", "Ravi"). Any device in the store can add to it. Each save
carries the version the device last saw, so two phones adding to the same table can't silently overwrite each
other. Paying goes through POST /api/bills with open_order_id; that saves the bill and deletes the order in one
transaction, so an order can't be paid twice. Stock moves only when the bill is paid.
"""

import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import case, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import get_db
from models import BillDraft, BillItemIn, OpenOrderIn, OpenOrderLine, OpenOrderOut, OpenOrderUpdate
from services.billing import price_draft
from services.security import audit, current_user
from tables import OpenOrder, Product, Store, User
from tenancy import store_id_of

router = APIRouter(prefix="/api/open-orders", tags=["open orders"])

STALE = "Someone changed this order on another device. Open it again to see the latest items."


def _merged(items: list[BillItemIn]) -> list[dict]:
    """One line per product, in the order they were first added."""
    quantities: dict[int, float] = {}
    for item in items:
        quantities[item.product_id] = round(quantities.get(item.product_id, 0) + item.quantity, 3)
    return [{"product_id": product_id, "quantity": quantity} for product_id, quantity in quantities.items()]


def _check_products(db: Session, items: list[dict]) -> None:
    ids = {item["product_id"] for item in items}
    found = set(db.scalars(select(Product.id).where(Product.id.in_(ids), Product.active.is_(True)))) if ids else set()
    missing = ids - found
    if missing:
        raise HTTPException(status_code=400, detail=f"Product #{min(missing)} is not for sale any more. Remove it from the order.")


def order_title(order: OpenOrder) -> str:
    if not order.number:
        return order.label
    return f"Order #{order.number} · {order.label}" if order.label else f"Order #{order.number}"


def _label_key(label: str) -> str | None:
    return label.lower() if label else None


def _next_order_number(db: Session, tz_offset_minutes: int) -> tuple[int, str]:
    """Take the next order number for the shop's local day; the count starts again at 1 on a new day. Done in one
    UPDATE, which locks the store row until the order is saved, so two devices never get the same number."""
    day = (datetime.now(timezone.utc) - timedelta(minutes=tz_offset_minutes)).date().isoformat()
    store_id = store_id_of(db)
    db.execute(
        update(Store).where(Store.id == store_id).values(
            next_order_number=case((Store.order_day == day, Store.next_order_number + 1), else_=2), order_day=day,
        ).execution_options(synchronize_session=False)
    )
    return db.scalar(select(Store.next_order_number).where(Store.id == store_id)) - 1, day


def order_out(db: Session, order: OpenOrder, user: User) -> OpenOrderOut:
    items = json.loads(order.items or "[]")
    products = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_([i["product_id"] for i in items])))} if items else {}
    lines = [
        OpenOrderLine(product_id=item["product_id"], quantity=item["quantity"],
                      name=products[item["product_id"]].name if item["product_id"] in products else f"Product #{item['product_id']}",
                      unit=products[item["product_id"]].unit if item["product_id"] in products else "pcs")
        for item in items
    ]
    total: int | None = 0
    if items:
        try:
            draft = BillDraft(items=[BillItemIn(**item) for item in items], discount_type=order.discount_type,
                              discount_value=order.discount_value or 0)
            total = price_draft(db, draft, user)[1].total
        except HTTPException:
            total = None
    return OpenOrderOut(
        id=order.id, number=order.number, label=order.label, title=order_title(order), items=lines, discount_type=order.discount_type,
        discount_value=float(order.discount_value or 0), customer_phone=order.customer_phone,
        customer_name=order.customer_name, total=total, version=order.version, created_at=order.created_at,
        updated_at=order.updated_at, created_by_name=order.created_by.full_name if order.created_by else "",
        updated_by_name=order.updated_by.full_name if order.updated_by else "",
    )


def _label_taken(label: str) -> HTTPException:
    return HTTPException(status_code=409, detail=f"An open order called “{label}” already exists. Open that one, or use another name.")


@router.get("", response_model=list[OpenOrderOut])
def list_orders(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Every unpaid order in the store, oldest first: the table that has waited longest comes first."""
    orders = db.scalars(select(OpenOrder).order_by(OpenOrder.created_at, OpenOrder.id)).all()
    return [order_out(db, order, user) for order in orders]


@router.get("/{order_id}", response_model=OpenOrderOut)
def get_order(order_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    order = db.get(OpenOrder, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="This order was paid or cancelled.")
    return order_out(db, order, user)


@router.post("", response_model=OpenOrderOut, status_code=201)
def create_order(payload: OpenOrderIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    key = _label_key(payload.label)
    if key and db.scalar(select(OpenOrder.id).where(OpenOrder.label_key == key)) is not None:
        raise _label_taken(payload.label)
    items = _merged(payload.items)
    _check_products(db, items)
    number, day = _next_order_number(db, payload.tz_offset)
    order = OpenOrder(
        number=number, order_day=day, label=payload.label, label_key=key, items=json.dumps(items), discount_type=payload.discount_type,
        discount_value=payload.discount_value, customer_phone=payload.customer_phone, customer_name=payload.customer_name,
        created_by_id=user.id, updated_by_id=user.id,
    )
    db.add(order)
    try:
        db.commit()
    except IntegrityError as error:  # another device opened the same label a moment ago
        db.rollback()
        raise _label_taken(payload.label) from error
    return order_out(db, db.get(OpenOrder, order.id), user)


@router.put("/{order_id}", response_model=OpenOrderOut)
def update_order(order_id: int, payload: OpenOrderUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if db.get(OpenOrder, order_id) is None:
        raise HTTPException(status_code=404, detail="This order was paid or cancelled.")
    key = _label_key(payload.label)
    if key and db.scalar(select(OpenOrder.id).where(OpenOrder.label_key == key, OpenOrder.id != order_id)) is not None:
        raise _label_taken(payload.label)
    items = _merged(payload.items)
    _check_products(db, items)
    # Compare-and-set in one statement: only one of two devices saving the same version wins.
    result = db.execute(
        update(OpenOrder).where(OpenOrder.id == order_id, OpenOrder.version == payload.version).values(
            label=payload.label, label_key=key, items=json.dumps(items), discount_type=payload.discount_type,
            discount_value=payload.discount_value, customer_phone=payload.customer_phone,
            customer_name=payload.customer_name, version=OpenOrder.version + 1,
            updated_at=datetime.now(timezone.utc), updated_by_id=user.id,
        ).execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail=STALE)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise _label_taken(payload.label) from error
    db.expire_all()
    return order_out(db, db.get(OpenOrder, order_id), user)


@router.delete("/{order_id}", status_code=204)
def cancel_order(order_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Drop an unpaid order, e.g. opened by mistake. Logged, since food may already have been served."""
    order = db.get(OpenOrder, order_id)
    if order is None:
        return Response(status_code=204)
    out = order_out(db, order, user)
    audit(db, user, "order.cancelled", label=order_title(order), items=", ".join(f"{line.quantity:g} {line.name}" for line in out.items),
          total=out.total)
    db.delete(order)
    db.commit()
    return Response(status_code=204)
