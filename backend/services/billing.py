"""Pricing, GST, payments and stock for bills. The server prices every bill itself."""

import hashlib
from collections import defaultdict
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from models import (
    BillCreate, BillDraft, BillLineOut, BillOut, BillQuote, CreditNoteCreate, CreditNoteLineOut, CreditNoteOut,
    CreditNoteSummary, PaymentOut, TaxBreakup,
)
from services.catalog import get_settings, move_stock
from services.gst import credit_note_number, fiscal_year, gstin_checksum_ok, invoice_number, take_document_number
from services.khata import change_balance, put_on_credit
from services.security import audit, is_manager
from tables import Bill, BillItem, CreditNote, CreditNoteItem, Customer, OpenOrder, Payment, Product, Store, User
from tenancy import store_id_of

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
                hsn_code=line.product.hsn_code,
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
    # Serialize submissions within a store before reading the cart or allocating a bill number.
    _lock_store(db)
    request_hash = None
    if payload.idempotency_key:
        request_hash = hashlib.sha256(payload.model_dump_json(exclude={"idempotency_key"}).encode()).hexdigest()
        existing = db.scalar(select(Bill).where(Bill.idempotency_key == payload.idempotency_key))
        if existing is not None:
            if existing.request_hash != request_hash or existing.cashier_id != user.id:
                raise HTTPException(status_code=409, detail="This payment attempt belongs to a different bill. Check your bills before retrying.")
            db.commit()
            return existing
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

    if payload.buyer_gstin and not gstin_checksum_ok(payload.buyer_gstin):
        raise HTTPException(status_code=400, detail=f"GSTIN {payload.buyer_gstin} is not valid. Check it for typing mistakes.")
    if payload.buyer_gstin and not payload.buyer_name:
        raise HTTPException(status_code=400, detail="Enter the business name for a GST invoice.")

    credit = sum(payment.amount for payment in payments if payment.method == "credit")
    customer = None
    if payload.customer_phone:
        customer = db.scalar(select(Customer).where(Customer.phone == payload.customer_phone))
        if customer is None and credit:
            raise HTTPException(status_code=400, detail=f"{payload.customer_phone} isn't allowed credit yet. A manager can add them with a credit limit on the Customers page.")
        if customer is None:
            customer = Customer(phone=payload.customer_phone, name=payload.customer_name or "")
            db.add(customer)
        elif payload.customer_name:
            customer.name = payload.customer_name

    cost_total = 0
    cost_missing = False
    number = _next_bill_number(db)  # from here the store row is locked until the bill is saved
    if payload.open_order_id is not None:
        # Checked under the store lock, so two counters paying the same table can't both succeed.
        order = db.get(OpenOrder, payload.open_order_id, populate_existing=True)
        if order is None:
            raise HTTPException(status_code=409, detail="This order was already paid or cancelled on another device.")
        if payload.open_order_version is not None and order.version != payload.open_order_version:
            raise HTTPException(status_code=409, detail="Someone added to this order on another device. Open it again before taking payment.")
        db.delete(order)
    year = fiscal_year()
    invoice_no = invoice_number(get_settings(db).invoice_prefix, year, take_document_number(db, "invoice", year))
    bill = Bill(
        idempotency_key=payload.idempotency_key, request_hash=request_hash,
        number=number, invoice_no=invoice_no, cashier_id=user.id, customer=customer, subtotal=quote.subtotal,
        discount=quote.discount, round_off=quote.round_off, total=quote.total, tax_total=quote.tax_total,
        cash_tendered=payload.cash_tendered if cash else None, change_due=change,
        buyer_gstin=payload.buyer_gstin or None, buyer_name=(payload.buyer_name or None) if payload.buyer_gstin else None,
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
            tax_amount=line.tax_amount, unit_cost=product.cost, hsn_code=product.hsn_code,
        ))
    bill.cost_total = cost_total
    bill.cost_missing = cost_missing
    for payment in payments:
        bill.payments.append(Payment(method=payment.method, amount=payment.amount, reference=payment.reference))
    db.add(bill)
    db.flush()

    if credit:
        put_on_credit(db, customer, credit, user, bill.id)
    for line in lines:
        if line.product.track_stock:
            move_stock(db, line.product, -line.quantity, "sale", user, bill_id=bill.id)
    if quote.discount:
        audit(db, user, "bill.discount", bill_id=bill.id, discount=quote.discount, subtotal=quote.subtotal)
    db.commit()
    return bill

def _next_bill_number(db: Session) -> int:
    """Take the store's next bill number. The increment happens in SQL, and the row stays locked until the bill
    is saved, so two counters billing at once never get the same number and no number is skipped."""
    store = db.get(Store, store_id_of(db))
    store.next_bill_number = Store.next_bill_number + 1
    db.flush()
    db.refresh(store, ["next_bill_number"])
    return store.next_bill_number - 1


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
        number=bill.number,
        invoice_no=bill.invoice_no,
        buyer_gstin=bill.buyer_gstin,
        buyer_name=bill.buyer_name,
        refunded=bill.refunded or 0,
        credit_notes=[CreditNoteSummary(id=n.id, note_no=n.note_no, created_at=n.created_at, total=n.total,
                                        refund_method=n.refund_method) for n in bill.credit_notes],
        created_at=bill.created_at,
        cashier_name=bill.cashier.full_name if bill.cashier else "—",
        customer_phone=bill.customer.phone if bill.customer else None,
        customer_name=(bill.customer.name or None) if bill.customer else None,
        items=[
            BillLineOut(
                id=item.id, product_id=item.product_id, name=item.name, unit=item.unit, quantity=float(item.quantity),
                unit_price=item.unit_price, mrp=item.mrp, line_total=item.line_total, discount_share=item.discount_share,
                gst_rate=float(item.gst_rate), tax_amount=item.tax_amount, unit_cost=item.unit_cost if show_cost else None,
                hsn_code=item.hsn_code, returned_quantity=float(item.returned_quantity or 0),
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


# ── Returns (credit notes) ──────────────────────────────────────────────────

def _lock_store(db: Session) -> None:
    """Serialize bills and credit notes within the store for the rest of the transaction."""
    store_id = store_id_of(db)
    db.execute(update(Store).where(Store.id == store_id).values(next_bill_number=Store.next_bill_number))


def create_credit_note(db: Session, bill: Bill, payload: CreditNoteCreate, user: User) -> CreditNote:
    """Take goods back against a paid bill and pay the customer back. The refund for each line is its share of
    what was paid for it (after the bill discount), so GST comes back exactly as it was charged."""
    if bill.status != "paid":
        raise HTTPException(status_code=400, detail="Only paid bills can have returns.")
    if payload.refund_method == "credit" and bill.customer is None:
        raise HTTPException(status_code=400, detail="This bill has no customer, so the refund can't go to a khata.")
    _lock_store(db)
    for item in bill.items:
        db.refresh(item, ["returned_quantity"])
    db.refresh(bill, ["refunded"])

    lines = {item.id: item for item in bill.items}
    wanted: dict[int, float] = defaultdict(float)
    for line in payload.items:
        if line.bill_item_id not in lines:
            raise HTTPException(status_code=400, detail="That item is not on this bill.")
        wanted[line.bill_item_id] += line.quantity

    previous = {
        bill_item_id: (int(amount), int(tax))
        for bill_item_id, amount, tax in db.execute(
            select(CreditNoteItem.bill_item_id, func.sum(CreditNoteItem.amount), func.sum(CreditNoteItem.tax_amount))
            .where(CreditNoteItem.bill_item_id.in_(list(wanted))).group_by(CreditNoteItem.bill_item_id))
    }

    year = fiscal_year()
    note = CreditNote(
        note_no=credit_note_number(year, take_document_number(db, "credit_note", year)), bill_id=bill.id,
        user_id=user.id, reason=payload.reason, refund_method=payload.refund_method, subtotal=0, total=0,
    )
    for bill_item_id, quantity in wanted.items():
        item = lines[bill_item_id]
        quantity = round(quantity, 3)
        sold = float(item.quantity)
        remaining = round(sold - float(item.returned_quantity or 0), 3)
        if remaining <= 0:
            raise HTTPException(status_code=400, detail=f"All of {item.name} has already been returned.")
        if quantity > remaining + 1e-9:
            raise HTTPException(status_code=400, detail=f"Only {remaining:g} {item.unit} of {item.name} can still be returned.")
        if item.unit in WHOLE_UNITS and quantity != int(quantity):
            raise HTTPException(status_code=400, detail=f"{item.name} is sold by the {item.unit}; return a whole number.")
        paid = item.line_total - item.discount_share
        rate = float(item.gst_rate)
        if abs(quantity - remaining) < 1e-9:  # the rest of the line: whatever is left, so nothing is lost to rounding
            done_amount, done_tax = previous.get(bill_item_id, (0, 0))
            amount, tax = paid - done_amount, item.tax_amount - done_tax
        else:
            amount = _round_half_up(paid * quantity / sold)
            tax = _round_half_up(amount * rate / (100 + rate)) if rate else 0
        item.returned_quantity = round(float(item.returned_quantity or 0) + quantity, 3)
        note.items.append(CreditNoteItem(
            bill_item_id=item.id, product_id=item.product_id, name=item.name, category_name=item.category_name,
            unit=item.unit, hsn_code=item.hsn_code, gst_rate=rate, quantity=quantity, amount=amount, tax_amount=tax,
            unit_cost=item.unit_cost, restocked=payload.restock,
        ))

    subtotal = sum(line.amount for line in note.items)
    left_to_refund = bill.total - (bill.refunded or 0)
    everything_back = all(float(item.returned_quantity or 0) >= float(item.quantity) - 1e-9 for item in bill.items)
    if everything_back:
        total = left_to_refund  # gives back the bill's round-off too, so the whole bill is refunded exactly
    else:
        total = _round_half_up(subtotal / 100) * 100 if get_settings(db).round_to_rupee else subtotal
        total = min(total, left_to_refund)
    note.subtotal = subtotal
    note.round_off = total - subtotal
    note.total = total
    note.tax_total = sum(line.tax_amount for line in note.items)
    note.cost_total = sum(_round_half_up(line.unit_cost * line.quantity) for line in note.items if line.unit_cost is not None)
    bill.refunded = (bill.refunded or 0) + total
    db.add(note)
    db.flush()
    if payload.refund_method == "credit":  # taken off what they owe (or kept as an advance)
        change_balance(db, bill.customer, -total, "refund", user, bill_id=bill.id, note=note.note_no)

    if payload.restock:
        for line in note.items:
            product = db.get(Product, line.product_id) if line.product_id else None
            if product is not None and product.track_stock:
                move_stock(db, product, line.quantity, "return", user, bill_id=bill.id, note=f"{note.note_no}: {payload.reason}")
    audit(db, user, "bill.returned", bill_id=bill.id, bill_number=bill.number, credit_note=note.note_no, refund=total,
          method=payload.refund_method, reason=payload.reason)
    db.commit()
    return note


def credit_note_out(note: CreditNote) -> CreditNoteOut:
    bill = note.bill
    breakup: dict[float, list[int]] = defaultdict(lambda: [0, 0])
    for item in note.items:
        breakup[float(item.gst_rate)][0] += item.amount - item.tax_amount
        breakup[float(item.gst_rate)][1] += item.tax_amount
    return CreditNoteOut(
        id=note.id, note_no=note.note_no, created_at=note.created_at, bill_id=bill.id, bill_number=bill.number,
        invoice_no=bill.invoice_no, bill_date=bill.created_at, user_name=note.user.full_name if note.user else "—",
        reason=note.reason, refund_method=note.refund_method,
        customer_phone=bill.customer.phone if bill.customer else None,
        customer_name=(bill.customer.name or None) if bill.customer else None,
        buyer_gstin=bill.buyer_gstin, buyer_name=bill.buyer_name,
        items=[CreditNoteLineOut(name=i.name, unit=i.unit, hsn_code=i.hsn_code, gst_rate=float(i.gst_rate),
                                 quantity=float(i.quantity), amount=i.amount, tax_amount=i.tax_amount, restocked=i.restocked)
               for i in note.items],
        subtotal=note.subtotal, round_off=note.round_off, total=note.total, tax_total=note.tax_total,
        tax_breakup=[TaxBreakup(rate=rate, taxable=v[0], tax=v[1]) for rate, v in sorted(breakup.items())],
    )
