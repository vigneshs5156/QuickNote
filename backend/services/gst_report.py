"""What a store's accountant needs to file GSTR-1 for a period: B2B invoices, B2C supplies by rate, credit notes,
the HSN summary and the document series. Dates are Indian dates, as GST periods are.

All sales are treated as intra-state (CGST + SGST): goods sold over the counter are supplied where the shop is.
"""

from collections import defaultdict
from datetime import date, datetime, time, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from models import B2bInvoice, CreditNoteRow, DocumentSeries, GstRateRow, GstReport, HsnRow
from services.catalog import get_settings
from services.gst import IST, UQC, state_of
from tables import Bill, BillItem, CreditNote, CreditNoteItem


def _bounds(start: date, end: date) -> tuple[datetime, datetime]:
    return datetime.combine(start, time.min, IST), datetime.combine(end + timedelta(days=1), time.min, IST)


def _split(rate: float, taxable: int, tax: int) -> GstRateRow:
    cgst = tax // 2
    return GstRateRow(rate=rate, taxable=taxable, cgst=cgst, sgst=tax - cgst)


def _rates(rows: dict[float, list[int]]) -> list[GstRateRow]:
    return [_split(rate, v[0], v[1]) for rate, v in sorted(rows.items()) if v[0] or v[1]]


def build_gst_report(db: Session, start: date, end: date) -> GstReport:
    settings = get_settings(db)
    start_utc, end_utc = _bounds(start, end)
    paid_bills = (Bill.status == "paid", Bill.created_at >= start_utc, Bill.created_at < end_utc)
    notes_in_period = (CreditNote.created_at >= start_utc, CreditNote.created_at < end_utc)
    place = f"{settings.gstin[:2]}-{state_of(settings.gstin)}" if settings.gstin else ""

    # B2B: one row per invoice, split by rate.
    b2b = []
    for bill in db.scalars(select(Bill).where(*paid_bills, Bill.buyer_gstin.is_not(None)).order_by(Bill.number)):
        rates: dict[float, list[int]] = defaultdict(lambda: [0, 0])
        for item in bill.items:
            rates[float(item.gst_rate)][0] += item.line_total - item.discount_share - item.tax_amount
            rates[float(item.gst_rate)][1] += item.tax_amount
        b2b.append(B2bInvoice(invoice_no=bill.invoice_no or str(bill.number), date=bill.created_at, buyer_gstin=bill.buyer_gstin,
                              buyer_name=bill.buyer_name or "", place_of_supply=place, value=bill.total, rates=_rates(rates)))

    # B2C (small): totals by rate, less credit notes against B2C bills.
    b2cs: dict[float, list[int]] = defaultdict(lambda: [0, 0])
    net = BillItem.line_total - BillItem.discount_share - BillItem.tax_amount
    for rate, taxable, tax in db.execute(
        select(BillItem.gst_rate, func.sum(net), func.sum(BillItem.tax_amount)).join(Bill)
        .where(*paid_bills, Bill.buyer_gstin.is_(None)).group_by(BillItem.gst_rate)
    ):
        b2cs[float(rate)][0] += int(taxable)
        b2cs[float(rate)][1] += int(tax)

    # Credit notes, and the HSN summary after them.
    hsn: dict[tuple, dict] = {}

    def add_hsn(supply, code, rate, unit, name, quantity, value, taxable, tax, sign):
        key = (supply, code or "", float(rate), UQC.get(unit, "OTH"))
        row = hsn.setdefault(key, {"description": name, "quantity": 0.0, "value": 0, "taxable": 0, "tax": 0})
        row["quantity"] += sign * float(quantity)
        row["value"] += sign * int(value)
        row["taxable"] += sign * int(taxable)
        row["tax"] += sign * int(tax)

    for supply_b2b, code, rate, unit, name, quantity, value, taxable, tax in db.execute(
        select(Bill.buyer_gstin.is_not(None), BillItem.hsn_code, BillItem.gst_rate, BillItem.unit, func.min(BillItem.name),
               func.sum(BillItem.quantity), func.sum(BillItem.line_total - BillItem.discount_share), func.sum(net),
               func.sum(BillItem.tax_amount))
        .join(Bill).where(*paid_bills)
        .group_by(Bill.buyer_gstin.is_not(None), BillItem.hsn_code, BillItem.gst_rate, BillItem.unit)
    ):
        add_hsn("B2B" if supply_b2b else "B2C", code, rate, unit, name, quantity, value, taxable, tax, 1)

    notes_b2b, notes_b2c = [], []
    for note in db.scalars(select(CreditNote).where(*notes_in_period).order_by(CreditNote.id)):
        bill = note.bill
        supply = "B2B" if bill.buyer_gstin else "B2C"
        rates = defaultdict(lambda: [0, 0])
        for item in note.items:
            taxable = item.amount - item.tax_amount
            rates[float(item.gst_rate)][0] += taxable
            rates[float(item.gst_rate)][1] += item.tax_amount
            add_hsn(supply, item.hsn_code, item.gst_rate, item.unit, item.name, item.quantity, item.amount, taxable, item.tax_amount, -1)
            if supply == "B2C":
                b2cs[float(item.gst_rate)][0] -= taxable
                b2cs[float(item.gst_rate)][1] -= item.tax_amount
        row = CreditNoteRow(note_no=note.note_no, date=note.created_at, invoice_no=bill.invoice_no or str(bill.number),
                            invoice_date=bill.created_at, buyer_gstin=bill.buyer_gstin, value=note.total, rates=_rates(rates))
        (notes_b2b if bill.buyer_gstin else notes_b2c).append(row)

    hsn_rows = [
        HsnRow(supply=supply, hsn_code=code, description=v["description"], uqc=uqc, quantity=round(v["quantity"], 3),
               value=v["value"], rate=rate, taxable=v["taxable"], cgst=v["tax"] // 2, sgst=v["tax"] - v["tax"] // 2)
        for (supply, code, rate, uqc), v in sorted(hsn.items()) if v["quantity"] or v["value"]
    ]

    # Table 13: the invoices and credit notes issued in the period.
    documents = []
    in_range = (Bill.created_at >= start_utc, Bill.created_at < end_utc)
    first, last, total, cancelled = db.execute(
        select(func.min(Bill.number), func.max(Bill.number), func.count(Bill.id),
               func.coalesce(func.sum(case((Bill.status == "void", 1), else_=0)), 0)).where(*in_range)
    ).one()
    if total:
        first_no = db.scalar(select(Bill.invoice_no).where(Bill.number == first)) or str(first)
        last_no = db.scalar(select(Bill.invoice_no).where(Bill.number == last)) or str(last)
        documents.append(DocumentSeries(kind="Invoices for outward supply", first=first_no, last=last_no, total=total, cancelled=int(cancelled)))
    notes = db.scalars(select(CreditNote.note_no).where(*notes_in_period).order_by(CreditNote.id)).all()
    if notes:
        documents.append(DocumentSeries(kind="Credit notes", first=notes[0], last=notes[-1], total=len(notes), cancelled=0))

    totals = [0, 0]
    for row in hsn_rows:
        totals[0] += row.taxable
        totals[1] += row.cgst + row.sgst
    missing = db.scalars(select(BillItem.name).join(Bill).where(*paid_bills, BillItem.hsn_code.is_(None)).distinct().order_by(BillItem.name)).all()

    return GstReport(
        start=start.isoformat(), end=end.isoformat(), gstin=settings.gstin, store_name=settings.name,
        b2b=b2b, b2cs=_rates(b2cs), credit_notes_b2b=notes_b2b, credit_notes_b2c=notes_b2c, hsn=hsn_rows,
        documents=documents, totals=_split(0, totals[0], totals[1]), missing_hsn=list(missing),
    )
