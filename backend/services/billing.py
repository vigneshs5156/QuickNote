"""Pricing, GST, payments and stock for bills. The server prices every bill itself."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from models import BillCreate, BillDraft, BillLineOut, BillOut, BillQuote, PaymentOut, TaxBreakup
from services.catalog import get_settings, move_stock
from services.security import audit, is_manager
from tables import Bill, BillItem, Customer, Payment, Product, User

WHOLE_UNITS = {"pcs", "pack"}


@dataclass
class PricedLine:
    product: Product
    quantity: float
    line_total: int
    discount_share: int = 0
    tax_amount: int = 0


def _round_half_up(value: float) -> int:
    return int(value + 0.5) if value >= 0 else -int(-value + 0.5)


def price_draft(db: Session, draft: BillDraft, user: User) -> tuple[list[PricedLine], BillQuote]:
    quantities: dict[int, float] = defaultdict(float)
    for item in draft.items:
        quantities[item.product_id] += item.quantity

    products = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(quantities)))}
    lines = []
    for product_id, quantity in quantities.items():
        product = products.get(product_id)
        if product is None or not product.active:
            raise HTTPException(status_code=400, detail=f"Product #{product_id} is not for sale any more. Remove it from the bill.")
        if product.unit in WHOLE_UNITS and quantity != int(quantity):
            raise HTTPException(status_code=400, detail=f"{product.name} is sold by the {product.unit}; use a whole number.")
        quantity = round(quantity, 3)
        lines.append(PricedLine(product, quantity, _round_half_up(product.price * quantity)))

    subtotal = sum(line.line_total for line in lines)
    if draft.discount_type == "percent":
        if draft.discount_value > 100:
            raise HTTPException(status_code=400, detail="Discount cannot be more than 100%.")
        discount = _round_half_up(subtotal * draft.discount_value / 100)
    else:
        discount = _round_half_up(draft.discount_value)
    if discount > subtotal:
        raise HTTPException(status_code=400, detail="Discount cannot be more than the bill amount.")

    settings = get_settings(db)
    if discount and not is_manager(user) and subtotal:
        limit = float(settings.cashier_max_discount_percent)
        if discount > _round_half_up(subtotal * limit / 100):
            raise HTTPException(status_code=403, detail=f"Cashiers can give up to {limit:g}% discount. Ask a manager.")

    # Spread the bill discount over the lines by value, so GST is charged on what was paid.
    if discount and subtotal:
        shares = [discount * line.line_total // subtotal for line in lines]
        leftover = discount - sum(shares)
        for index in sorted(range(len(lines)), key=lambda i: -lines[i].line_total)[:leftover]:
            shares[index] += 1
        for line, share in zip(lines, shares):
            line.discount_share = share

    breakup: dict[float, list[int]] = defaultdict(lambda: [0, 0])
    for line in lines:
        rate = float(line.product.gst_rate)
        paid = line.line_total - line.discount_share
        line.tax_amount = _round_half_up(paid * rate / (100 + rate)) if rate else 0
        breakup[rate][0] += paid - line.tax_amount
        breakup[rate][1] += line.tax_amount

    before_round = subtotal - discount
    total = _round_half_up(before_round / 100) * 100 if settings.round_to_rupee else before_round
    savings = discount + sum(
        max(0, _round_half_up(line.product.mrp * line.quantity) - line.line_total) for line in lines if line.product.mrp
    )

    quote = BillQuote(
        items=[
            BillLineOut(
                product_id=line.product.id, name=line.product.name, unit=line.product.unit, quantity=line.quantity,
                unit_price=line.product.price, mrp=line.product.mrp, line_total=line.line_total,
                discount_share=line.discount_share, gst_rate=float(line.product.gst_rate), tax_amount=line.tax_amount,
            )
            for line in lines
        ],
        subtotal=subtotal,
        discount=discount,
        round_off=total - before_round,
        total=total,
        tax_total=sum(line.tax_amount for line in lines),
        tax_breakup=[TaxBreakup(rate=rate, taxable=values[0], tax=values[1]) for rate, values in sorted(breakup.items())],
        savings_vs_mrp=savings,
    )
    return lines, quote


def create_bill(db: Session, payload: BillCreate, user: User) -> Bill:
    lines, quote = price_draft(db, payload, user)

    payments = [payment for payment in payload.payments if payment.amount > 0 or len(payload.payments) == 1]
    if len({payment.method for payment in payments}) != len(payments):
        raise HTTPException(status_code=400, detail="Use each payment method once.")
    paid = sum(payment.amount for payment in payments)
    if paid != quote.total:
        raise HTTPException(status_code=409, detail=f"Payments add up to ₹{paid / 100:.2f} but the bill is ₹{quote.total / 100:.2f}.")
    cash = sum(payment.amount for payment in payments if payment.method == "cash")
    change = 0
    if payload.cash_tendered is not None and cash:
        if payload.cash_tendered < cash:
            raise HTTPException(status_code=400, detail="Cash received is less than the cash due.")
        change = payload.cash_tendered - cash

    customer = None
    if payload.customer_phone:
        customer = db.scalar(select(Customer).where(Customer.phone == payload.customer_phone))
        if customer is None:
            customer = Customer(phone=payload.customer_phone, name=payload.customer_name or "")
            db.add(customer)
        elif payload.customer_name:
            customer.name = payload.customer_name

    cost_total = 0
    cost_missing = False
    bill = Bill(
        cashier_id=user.id, customer=customer, subtotal=quote.subtotal, discount=quote.discount,
        round_off=quote.round_off, total=quote.total, tax_total=quote.tax_total,
        cash_tendered=payload.cash_tendered if cash else None, change_due=change,
    )
    for line in lines:
        product = line.product
        if product.cost is None:
            cost_missing = True
        else:
            cost_total += _round_half_up(product.cost * line.quantity)
        bill.items.append(BillItem(
            product_id=product.id, name=product.name, category_name=product.category.name if product.category else "",
            unit=product.unit, quantity=line.quantity, unit_price=product.price, mrp=product.mrp,
            line_total=line.line_total, discount_share=line.discount_share, gst_rate=float(product.gst_rate),
            tax_amount=line.tax_amount, unit_cost=product.cost,
        ))
    bill.cost_total = cost_total
    bill.cost_missing = cost_missing
    for payment in payments:
        bill.payments.append(Payment(method=payment.method, amount=payment.amount, reference=payment.reference))
    db.add(bill)
    db.flush()

    for line in lines:
        if line.product.track_stock:
            move_stock(db, line.product, -line.quantity, "sale", user, bill_id=bill.id)
    if quote.discount:
        audit(db, user, "bill.discount", bill_id=bill.id, discount=quote.discount, subtotal=quote.subtotal)
    db.commit()
    return bill


def void_bill(db: Session, bill: Bill, reason: str, user: User) -> Bill:
    if bill.status == "void":
        raise HTTPException(status_code=409, detail="This bill is already cancelled.")
    bill.status = "void"
    bill.void_reason = reason
    bill.voided_by_id = user.id
    bill.voided_at = datetime.now(timezone.utc)
    for item in bill.items:
        product = db.get(Product, item.product_id) if item.product_id else None
        if product and product.track_stock:
            move_stock(db, product, item.quantity, "void", user, bill_id=bill.id, note=reason)
    audit(db, user, "bill.void", bill_id=bill.id, total=bill.total, reason=reason)
    db.commit()
    db.refresh(bill)
    return bill


def bill_out(bill: Bill, show_cost: bool) -> BillOut:
    breakup: dict[float, list[int]] = defaultdict(lambda: [0, 0])
    savings = bill.discount
    for item in bill.items:
        rate = float(item.gst_rate)
        breakup[rate][0] += item.line_total - item.discount_share - item.tax_amount
        breakup[rate][1] += item.tax_amount
        if item.mrp:
            savings += max(0, _round_half_up(item.mrp * item.quantity) - item.line_total)
    return BillOut(
        id=bill.id,
        created_at=bill.created_at,
        cashier_name=bill.cashier.full_name if bill.cashier else "—",
        customer_phone=bill.customer.phone if bill.customer else None,
        customer_name=(bill.customer.name or None) if bill.customer else None,
        items=[
            BillLineOut(
                product_id=item.product_id, name=item.name, unit=item.unit, quantity=float(item.quantity),
                unit_price=item.unit_price, mrp=item.mrp, line_total=item.line_total, discount_share=item.discount_share,
                gst_rate=float(item.gst_rate), tax_amount=item.tax_amount, unit_cost=item.unit_cost if show_cost else None,
            )
            for item in bill.items
        ],
        subtotal=bill.subtotal,
        discount=bill.discount,
        round_off=bill.round_off,
        total=bill.total,
        tax_total=bill.tax_total,
        tax_breakup=[TaxBreakup(rate=rate, taxable=v[0], tax=v[1]) for rate, v in sorted(breakup.items())],
        savings_vs_mrp=savings,
        payments=[PaymentOut(method=p.method, amount=p.amount, reference=p.reference) for p in bill.payments],
        cash_tendered=bill.cash_tendered,
        change_due=bill.change_due,
        status=bill.status,
        void_reason=bill.void_reason,
        voided_by_name=bill.voided_by.full_name if bill.voided_by else None,
        voided_at=bill.voided_at,
        cost_total=bill.cost_total if show_cost else None,
        profit=(bill.total - bill.tax_total - bill.cost_total) if show_cost else None,
        cost_missing=bill.cost_missing if show_cost else False,
    )
