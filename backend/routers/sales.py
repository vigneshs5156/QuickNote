"""Billing, customers, reports and voice entry."""

import logging
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from database import get_db
from models import (
    BillCreate, BillDraft, BillList, BillOut, BillQuote, CustomerIn, CustomerOut, Report, TranscribeResponse, VoidRequest,
)
from services.billing import bill_out, create_bill, price_draft, void_bill
from services.extraction import extract_items, normalize_audio_mime_type, transcribe_and_extract_from_audio
from services.matching import match_extracted_items
from services.reports import build_report, local_day_bounds
from services.security import audit, current_user, is_manager, require_role
from services.transcription import transcribe as whisper_transcribe
from tables import Bill, BillItem, Customer, User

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
    logger.info("Bill #%d by %s: ₹%.2f", bill.id, user.username, bill.total / 100)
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
    if term:
        matches = [Bill.id.in_(select(BillItem.bill_id).where(BillItem.name.ilike(f"%{term}%")))]
        if term.isdigit():
            matches.append(Bill.id == int(term))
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


@router.post("/bills/{bill_id}/void", response_model=BillOut)
def cancel_bill(bill_id: int, payload: VoidRequest, user: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    bill = db.get(Bill, bill_id)
    if bill is None:
        raise HTTPException(status_code=404, detail="No such bill.")
    return bill_out(void_bill(db, bill, payload.reason, user), True)


# ── Customers ───────────────────────────────────────────────────────────────

@router.get("/customers", response_model=list[CustomerOut])
def list_customers(q: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Managers see everyone; cashiers can look up by phone at the counter."""
    paid = (Bill.customer_id == Customer.id) & (Bill.status == "paid")
    query = (select(Customer, func.count(Bill.id), func.coalesce(func.sum(Bill.total), 0), func.max(Bill.created_at))
             .outerjoin(Bill, paid).group_by(Customer.id))
    term = q.strip()
    if term:
        query = query.where(or_(Customer.phone.contains(term), Customer.name.ilike(f"%{term}%")))
    elif not is_manager(user):
        return []
    rows = db.execute(query.order_by(func.coalesce(func.sum(Bill.total), 0).desc()).limit(20 if not is_manager(user) else 1000)).all()
    return [CustomerOut(id=c.id, phone=c.phone, name=c.name, visits=visits, total_spent=int(spent),
                        last_visit=last.replace(tzinfo=timezone.utc) if last and last.tzinfo is None else last)
            for c, visits, spent, last in rows]


def _customer_out(db: Session, customer: Customer) -> CustomerOut:
    visits, spent, last = db.execute(
        select(func.count(Bill.id), func.coalesce(func.sum(Bill.total), 0), func.max(Bill.created_at))
        .where(Bill.customer_id == customer.id, Bill.status == "paid")).one()
    return CustomerOut(id=customer.id, phone=customer.phone, name=customer.name, visits=visits, total_spent=int(spent),
                       last_visit=last.replace(tzinfo=timezone.utc) if last and last.tzinfo is None else last)


def _phone_taken(db: Session, phone: str, customer_id: int | None = None) -> None:
    query = select(Customer.id).where(Customer.phone == phone)
    if customer_id is not None:
        query = query.where(Customer.id != customer_id)
    if db.scalar(query) is not None:
        raise HTTPException(status_code=400, detail=f"A customer with phone {phone} already exists.")


@router.post("/customers", response_model=CustomerOut, status_code=201)
def add_customer(payload: CustomerIn, user: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    _phone_taken(db, payload.phone)
    customer = Customer(phone=payload.phone, name=payload.name)
    db.add(customer)
    db.flush()
    audit(db, user, "customer.created", customer_id=customer.id, phone=customer.phone)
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
    audit(db, user, "customer.updated", customer_id=customer.id, phone=customer.phone)
    db.commit()
    return _customer_out(db, customer)


# ── Reports ─────────────────────────────────────────────────────────────────

@router.get("/reports/summary", response_model=Report)
def report(start: date, end: date, tz_offset: int = TZ_OFFSET, _: User = Depends(require_role("manager")),
           db: Session = Depends(get_db)):
    _check_range(start, end)
    return build_report(db, start, end, tz_offset)


# ── Voice ───────────────────────────────────────────────────────────────────

@router.post("/transcribe", response_model=TranscribeResponse)
async def transcribe_audio(file: UploadFile = File(...), _: User = Depends(current_user), db: Session = Depends(get_db)):
    """Speech → products and quantities, matched to the catalogue. Unmatched names are returned for the cashier to fix."""
    audio_bytes = await file.read()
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
