"""A store owner's copy of all their data, as a ZIP of CSV files: to keep, to move to another system, or because
the law gives them the right to it (India's DPDP Act 2023)."""

import csv
import io
import tempfile
import zipfile
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from database import get_db
from services.catalog import export_products_csv, get_settings
from services.security import audit, data_exports, require_role
from tables import (
    AuditLog, Bill, BillItem, CreditNote, CreditNoteItem, Customer, CustomerLedger, Payment, Product, Shift,
    StockMovement, Store, SubscriptionPayment, User,
)
from tenancy import store_id_of

router = APIRouter(prefix="/api", tags=["data"])


def _rupees(paise):
    return "" if paise is None else f"{paise / 100:.2f}"


def _when(moment):
    return moment.isoformat() if moment else ""


def _csv(rows) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    for row in rows:
        writer.writerow(row)
    return ("\ufeff" + out.getvalue()).encode("utf-8")  # the BOM makes Excel read it as UTF-8


def _tables(db: Session):
    """(file name, rows) for every table the store owns. Password hashes and session tokens are left out."""
    settings = get_settings(db)
    store = db.get(Store, store_id_of(db))
    yield "store.csv", [
        ["field", "value"], ["store_code", store.code], ["name", settings.name], ["address", settings.address],
        ["phone", settings.phone], ["gstin", settings.gstin], ["invoice_prefix", settings.invoice_prefix],
        ["receipt_footer", settings.receipt_footer], ["round_to_rupee", settings.round_to_rupee],
        ["cashier_max_discount_percent", float(settings.cashier_max_discount_percent)], ["created_at", _when(store.created_at)],
    ]
    yield "staff.csv", [["id", "username", "full_name", "role", "active", "created_at"]] + [
        [u.id, u.username, u.full_name, u.role, u.active, _when(u.created_at)] for u in db.scalars(select(User).order_by(User.id))
    ]
    yield "customers.csv", [["id", "phone", "name", "created_at", "khata_balance", "credit_limit"]] + [
        [c.id, c.phone, c.name, _when(c.created_at), _rupees(c.balance or 0), _rupees(c.credit_limit)]
        for c in db.scalars(select(Customer).order_by(Customer.id))
    ]
    yield "khata_ledger.csv", [["created_at", "customer_id", "kind", "amount", "balance_after", "method", "bill_id", "note", "user_id"]] + [
        [_when(e.created_at), e.customer_id, e.kind, _rupees(e.amount), _rupees(e.balance_after), e.method or "", e.bill_id or "",
         e.note, e.user_id or ""] for e in db.scalars(select(CustomerLedger).order_by(CustomerLedger.id))
    ]
    yield "shifts.csv", [["opened_at", "user_id", "opening_cash", "closed_at", "cash_sales", "cash_collections", "cash_refunds",
                          "expected_cash", "counted_cash", "upi", "card", "bills", "note"]] + [
        [_when(s.opened_at), s.user_id, _rupees(s.opening_cash), _when(s.closed_at), _rupees(s.cash_sales), _rupees(s.cash_collections),
         _rupees(s.cash_refunds), _rupees(s.expected_cash), _rupees(s.counted_cash), _rupees(s.upi_sales), _rupees(s.card_sales),
         s.bills, s.note] for s in db.scalars(select(Shift).order_by(Shift.id))
    ]
    yield "bills.csv", [["id", "number", "invoice_no", "created_at", "cashier_id", "customer_id", "buyer_gstin", "buyer_name",
                         "subtotal", "discount", "round_off", "total", "gst", "cost", "refunded", "cash_tendered", "change",
                         "status"]] + [
        [b.id, b.number, b.invoice_no or "", _when(b.created_at), b.cashier_id or "", b.customer_id or "", b.buyer_gstin or "",
         b.buyer_name or "", _rupees(b.subtotal), _rupees(b.discount), _rupees(b.round_off), _rupees(b.total),
         _rupees(b.tax_total), _rupees(b.cost_total), _rupees(b.refunded), _rupees(b.cash_tendered), _rupees(b.change_due), b.status]
        for b in db.scalars(select(Bill).order_by(Bill.id).execution_options(yield_per=500))
    ]
    yield "bill_items.csv", [["bill_id", "product_id", "name", "category", "hsn_code", "unit", "quantity", "unit_price", "mrp",
                              "line_total", "discount_share", "gst_rate", "gst", "unit_cost", "returned_quantity"]] + [
        [i.bill_id, i.product_id or "", i.name, i.category_name, i.hsn_code or "", i.unit, float(i.quantity), _rupees(i.unit_price),
         _rupees(i.mrp), _rupees(i.line_total), _rupees(i.discount_share), float(i.gst_rate), _rupees(i.tax_amount),
         _rupees(i.unit_cost), float(i.returned_quantity or 0)]
        for i in db.scalars(select(BillItem).order_by(BillItem.id).execution_options(yield_per=1000))
    ]
    yield "payments.csv", [["bill_id", "method", "amount", "reference"]] + [
        [p.bill_id, p.method, _rupees(p.amount), p.reference] for p in db.scalars(select(Payment).order_by(Payment.id))
    ]
    yield "credit_notes.csv", [["id", "note_no", "bill_id", "created_at", "user_id", "reason", "refund_method", "subtotal",
                                "round_off", "total", "gst", "cost"]] + [
        [n.id, n.note_no, n.bill_id, _when(n.created_at), n.user_id or "", n.reason, n.refund_method, _rupees(n.subtotal),
         _rupees(n.round_off), _rupees(n.total), _rupees(n.tax_total), _rupees(n.cost_total)]
        for n in db.scalars(select(CreditNote).order_by(CreditNote.id))
    ]
    yield "credit_note_items.csv", [["credit_note_id", "bill_item_id", "product_id", "name", "hsn_code", "unit", "quantity",
                                     "amount", "gst_rate", "gst", "restocked"]] + [
        [i.credit_note_id, i.bill_item_id, i.product_id or "", i.name, i.hsn_code or "", i.unit, float(i.quantity),
         _rupees(i.amount), float(i.gst_rate), _rupees(i.tax_amount), i.restocked]
        for i in db.scalars(select(CreditNoteItem).order_by(CreditNoteItem.id))
    ]
    names = dict(db.execute(select(Product.id, Product.name)).all())
    yield "stock_movements.csv", [["created_at", "product_id", "product", "change", "stock_after", "reason", "note", "bill_id", "user_id"]] + [
        [_when(m.created_at), m.product_id, names.get(m.product_id, ""), float(m.change), float(m.stock_after), m.reason, m.note,
         m.bill_id or "", m.user_id or ""]
        for m in db.scalars(select(StockMovement).order_by(StockMovement.id).execution_options(yield_per=1000))
    ]
    yield "activity_log.csv", [["created_at", "user_id", "action", "detail"]] + [
        [_when(e.created_at), e.user_id or "", e.action, e.detail] for e in db.scalars(select(AuditLog).order_by(AuditLog.id))
    ]
    yield "plan_payments.csv", [["created_at", "plan", "period", "amount", "method", "status", "reference", "paid_at"]] + [
        [_when(p.created_at), p.plan.name, p.billing_period, _rupees(p.amount), p.method, p.status, p.reference, _when(p.paid_at)]
        for p in db.scalars(select(SubscriptionPayment).order_by(SubscriptionPayment.id))
    ]


@router.get("/export")
def export_everything(owner: User = Depends(require_role("owner")), db: Session = Depends(get_db)):
    """Everything the store has, as CSV files in one ZIP. Product photos are not included."""
    store = db.get(Store, store_id_of(db))
    if not data_exports.hit(f"store:{store.id}"):
        raise HTTPException(status_code=429, detail="You have exported several times this hour. Please try again later.")
    spool = tempfile.SpooledTemporaryFile(max_size=20 * 1024 * 1024)
    with zipfile.ZipFile(spool, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("products.csv", ("\ufeff" + export_products_csv(db)).encode("utf-8"))
        for name, rows in _tables(db):
            archive.writestr(name, _csv(rows))
        archive.writestr("README.txt", (
            f"QuickNote data export for {store.code}, made {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC.\n"
            "Money is in rupees. Times are UTC (ISO 8601). Each file opens in Excel.\n"
            "products.csv can be imported back on the Products page.\n"
        ).encode("utf-8"))
    audit(db, owner, "store.exported")
    db.commit()
    spool.seek(0)
    filename = f"quicknote-{store.code}-{datetime.now(timezone.utc):%Y%m%d}.zip"
    return StreamingResponse(spool, media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{filename}"'})
