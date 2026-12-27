"""Billing, customers, reports and voice entry."""

import logging
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from database import get_db
from models import (
    BillCreate, BillDraft, BillList, BillOut, BillQuote, CollectPayment, CreditNoteCreate, CreditNoteOut, CustomerIn,
    CustomerOut, GstReport, LedgerEntry, Report, TranscribeResponse,
)
from services.billing import bill_out, create_bill, create_credit_note, credit_note_out, price_draft
from services.gst_report import build_gst_report
from services.khata import change_balance
from services.extraction import extract_items, normalize_audio_mime_type, transcribe_and_extract_from_audio
from services.matching import match_extracted_items
from services.reports import build_report, local_day_bounds
from services.security import audit, current_user, is_manager, require_role, voice_requests
from services.subscriptions import check_voice_entry
from services.transcription import transcribe as whisper_transcribe
from tables import Bill, BillItem, CreditNote, Customer, CustomerLedger, User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["sales"])

TZ_OFFSET = Query(default=0, ge=-14 * 60, le=14 * 60, description="The browser's Date.getTimezoneOffset()")


def _check_range(start: date, end: date) -> None:
    if end < start:
        raise HTTPException(status_code=400, detail="End date must not be before start date.")
    if (end - start).days > 366:
        raise HTTPException(status_code=400, detail="Choose a range of at most one year.")


# ── Bills ───────────────────────────────────────────────────────────────────

@router.post("/bills/quote", response_model=BillQuote)
def quote_bill(payload: BillDraft, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Price a cart without saving it: totals, GST and round-off exactly as the bill will have them."""
    return price_draft(db, payload, user)[1]


@router.post("/bills", response_model=BillOut, status_code=201)
def save_bill(payload: BillCreate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    bill = create_bill(db, payload, user)
    logger.info("Bill %d/#%d by %s: ₹%.2f", bill.store_id, bill.number, user.username, bill.total / 100)
    return bill_out(db.get(Bill, bill.id), is_manager(user))


@router.get("/bills", response_model=BillList)
def list_bills(start: date, end: date, tz_offset: int = TZ_OFFSET, q: str = "", status: str = "all",
               user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Bills in a local date range, newest first. Cashiers can look back two days, to reprint."""
    _check_range(start, end)
    if not is_manager(user):
        earliest = (datetime.now(timezone.utc) - timedelta(minutes=tz_offset)).date() - timedelta(days=1)
        start = max(start, earliest)
    start_utc, end_utc, _ = local_day_bounds(start, end, tz_offset)
    query = select(Bill).where(Bill.created_at >= start_utc, Bill.created_at < end_utc)
    if status in ("paid", "void"):
        query = query.where(Bill.status == status)
    term = q.strip().lstrip("#")
    if q.strip().startswith("#") and term.isdigit():  # "#12" is bill number 12, not any 12 in a phone
        query = query.where(Bill.number == int(term))
    elif "/" in term:  # an invoice number, e.g. FM/25-26/12
        query = query.where(Bill.invoice_no == term.upper())
    elif term:
        matches = [Bill.id.in_(select(BillItem.bill_id).where(BillItem.name.ilike(f"%{term}%")))]
        if term.isdigit():
            matches.append(Bill.number == int(term))
            matches.append(Bill.customer_id.in_(select(Customer.id).where(Customer.phone.contains(term))))
        query = query.where(or_(*matches))
    limit = 2000
    bills = db.scalars(query.order_by(Bill.id.desc()).limit(limit + 1)).all()
    show_cost = is_manager(user)
    return BillList(bills=[bill_out(b, show_cost) for b in bills[:limit]], truncated=len(bills) > limit)


@router.get("/bills/{bill_id}", response_model=BillOut)
def get_bill(bill_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    bill = db.get(Bill, bill_id)
    if bill is None:
        raise HTTPException(status_code=404, detail="No such bill.")
    return bill_out(bill, is_manager(user))


# ── Returns ─────────────────────────────────────────────────────────────────

@router.post("/bills/{bill_id}/returns", response_model=CreditNoteOut, status_code=201)
def return_items(bill_id: int, payload: CreditNoteCreate, user: User = Depends(require_role("manager")),
                 db: Session = Depends(get_db)):
    """Take items back against a bill and refund them, on a credit note. Managers and owners only."""
    bill = db.get(Bill, bill_id)
    if bill is None:
        raise HTTPException(status_code=404, detail="No such bill.")
    note = create_credit_note(db, bill, payload, user)
    logger.info("Credit note %d/%s against bill #%d by %s: ₹%.2f", note.store_id, note.note_no, bill.number, user.username, note.total / 100)
    return credit_note_out(db.get(CreditNote, note.id))


@router.get("/credit-notes", response_model=list[CreditNoteOut])
def list_credit_notes(start: date, end: date, tz_offset: int = TZ_OFFSET, _: User = Depends(require_role("manager")),
                      db: Session = Depends(get_db)):
    _check_range(start, end)
    start_utc, end_utc, _offset = local_day_bounds(start, end, tz_offset)
    notes = db.scalars(select(CreditNote).where(CreditNote.created_at >= start_utc, CreditNote.created_at < end_utc)
                       .order_by(CreditNote.id.desc()).limit(2000))
    return [credit_note_out(note) for note in notes]


@router.get("/credit-notes/{note_id}", response_model=CreditNoteOut)
def get_credit_note(note_id: int, _: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    note = db.get(CreditNote, note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="No such credit note.")
    return credit_note_out(note)


# ── Customers ───────────────────────────────────────────────────────────────

@router.get("/customers", response_model=list[CustomerOut])
def list_customers(q: str = "", owing: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Managers see everyone; cashiers can look up by phone at the counter. owing=true: only khata balances."""
    paid = (Bill.customer_id == Customer.id) & (Bill.status == "paid")
    query = (select(Customer, func.count(Bill.id), func.coalesce(func.sum(Bill.total), 0), func.max(Bill.created_at))
             .outerjoin(Bill, paid).group_by(Customer.id))
    term = q.strip()
    if owing:
        query = query.where(Customer.balance != 0)
    if term:
        query = query.where(or_(Customer.phone.contains(term), Customer.name.ilike(f"%{term}%")))
    elif not is_manager(user):
        return []
    rows = db.execute(query.order_by(func.coalesce(func.sum(Bill.total), 0).desc()).limit(20 if not is_manager(user) else 1000)).all()
    return [CustomerOut(id=c.id, phone=c.phone, name=c.name, visits=visits, total_spent=int(spent),
                        last_visit=last.replace(tzinfo=timezone.utc) if last and last.tzinfo is None else last,
                        balance=c.balance or 0, credit_limit=c.credit_limit)
            for c, visits, spent, last in rows]


def _customer_out(db: Session, customer: Customer) -> CustomerOut:
    visits, spent, last = db.execute(
        select(func.count(Bill.id), func.coalesce(func.sum(Bill.total), 0), func.max(Bill.created_at))
        .where(Bill.customer_id == customer.id, Bill.status == "paid")).one()
    return CustomerOut(id=customer.id, phone=customer.phone, name=customer.name, visits=visits, total_spent=int(spent),
                       last_visit=last.replace(tzinfo=timezone.utc) if last and last.tzinfo is None else last,
                       balance=customer.balance or 0, credit_limit=customer.credit_limit)


def _phone_taken(db: Session, phone: str, customer_id: int | None = None) -> None:
    query = select(Customer.id).where(Customer.phone == phone)
    if customer_id is not None:
        query = query.where(Customer.id != customer_id)
    if db.scalar(query) is not None:
        raise HTTPException(status_code=400, detail=f"A customer with phone {phone} already exists.")


@router.post("/customers", response_model=CustomerOut, status_code=201)
def add_customer(payload: CustomerIn, user: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    _phone_taken(db, payload.phone)
    customer = Customer(phone=payload.phone, name=payload.name, credit_limit=payload.credit_limit)
    db.add(customer)
    db.flush()
    audit(db, user, "customer.created", customer_id=customer.id, phone=customer.phone, credit_limit=payload.credit_limit)
    db.commit()
    return _customer_out(db, customer)


@router.patch("/customers/{customer_id}", response_model=CustomerOut)
def edit_customer(customer_id: int, payload: CustomerIn, user: User = Depends(require_role("manager")),
                  db: Session = Depends(get_db)):
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="No such customer.")
    _phone_taken(db, payload.phone, customer_id)
    customer.phone, customer.name = payload.phone, payload.name
    changes = {}
    if "credit_limit" in payload.model_fields_set and payload.credit_limit != customer.credit_limit:
        changes["credit_limit"] = [customer.credit_limit, payload.credit_limit]
        customer.credit_limit = payload.credit_limit
    audit(db, user, "customer.updated", customer_id=customer.id, phone=customer.phone, **changes)
    db.commit()
    return _customer_out(db, customer)


@router.post("/customers/{customer_id}/payments", response_model=CustomerOut)
def collect_payment(customer_id: int, payload: CollectPayment, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A customer paying off their khata, at the counter. Cash collected counts in the cashier's drawer shift."""
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="No such customer.")
    if payload.amount > max(customer.balance or 0, 0):
        raise HTTPException(status_code=400, detail=f"{customer.name or customer.phone} owes ₹{max(customer.balance or 0, 0) / 100:,.2f}; take at most that.")
    change_balance(db, customer, -payload.amount, "payment", user, method=payload.method, note=payload.note)
    audit(db, user, "customer.paid", customer_id=customer.id, phone=customer.phone, amount=payload.amount, method=payload.method)
    db.commit()
    return _customer_out(db, customer)


@router.get("/customers/{customer_id}/ledger", response_model=list[LedgerEntry])
def customer_ledger(customer_id: int, _: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    if db.get(Customer, customer_id) is None:
        raise HTTPException(status_code=404, detail="No such customer.")
    rows = db.execute(select(CustomerLedger, Bill.number).outerjoin(Bill, CustomerLedger.bill_id == Bill.id)
                      .where(CustomerLedger.customer_id == customer_id).order_by(CustomerLedger.id.desc()).limit(500)).all()
    return [LedgerEntry(id=e.id, created_at=e.created_at, kind=e.kind, amount=e.amount, balance_after=e.balance_after,
                        method=e.method, bill_id=e.bill_id, bill_number=number, note=e.note,
                        user_name=e.user.full_name if e.user else "—") for e, number in rows]


# ── Reports ─────────────────────────────────────────────────────────────────

@router.get("/reports/summary", response_model=Report)
def report(start: date, end: date, tz_offset: int = TZ_OFFSET, _: User = Depends(require_role("manager")),
           db: Session = Depends(get_db)):
    _check_range(start, end)
    return build_report(db, start, end, tz_offset)


@router.get("/reports/gst", response_model=GstReport)
def gst_report(start: date, end: date, _: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    """GSTR-1 figures for Indian dates start to end (usually one month or quarter)."""
    _check_range(start, end)
    return build_gst_report(db, start, end)


# ── Voice ───────────────────────────────────────────────────────────────────

@router.post("/transcribe", response_model=TranscribeResponse)
async def transcribe_audio(file: UploadFile = File(...), user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Speech → products and quantities, matched to the catalogue. Unmatched names are returned for the cashier to fix."""
    audio_bytes = await file.read()
    check_voice_entry(db)
    if not voice_requests.hit(f"store:{user.store_id}"):
        raise HTTPException(status_code=429, detail="Too many voice entries in a minute. Wait a moment, or scan instead.")
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")
    if len(audio_bytes) > 15_000_000:
        raise HTTPException(status_code=413, detail="Recording is too long.")
    mime_type = normalize_audio_mime_type(content_type=file.content_type or "", filename=file.filename or "")
    try:
        transcript, extracted = await transcribe_and_extract_from_audio(audio_bytes=audio_bytes, mime_type=mime_type)
    except Exception as direct_exc:
        logger.warning("Gemini audio failed (%s); falling back to Whisper + text extraction", direct_exc)
        try:
            transcript = await whisper_transcribe(file, audio_bytes=audio_bytes)
            extracted = extract_items(transcript)
        except Exception as fallback_exc:
            logger.exception("Both transcription paths failed")
            raise HTTPException(status_code=503, detail="Voice entry is unavailable right now. Scan or search instead.") from fallback_exc
    return TranscribeResponse(transcript=transcript, items=match_extracted_items(db, extracted))
