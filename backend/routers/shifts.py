"""Cash drawer shifts. A cashier opens a shift with the cash in the drawer, bills as usual, then counts the drawer
and closes it. The difference between counted and expected cash shows up for the owner.

Expected cash = opening cash + cash taken on the cashier's bills during the shift + khata payments they collected
in cash − cash they refunded.
Shifts are optional: billing works the same without one.
"""

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from database import get_db
from models import ShiftClose, ShiftOpen, ShiftOut
from services.reports import local_day_bounds
from services.security import audit, current_user, is_manager, require_role
from tables import Bill, CreditNote, CustomerLedger, Payment, Shift, User

router = APIRouter(prefix="/api/shifts", tags=["shifts"])


def _figures(db: Session, shift: Shift, until: datetime) -> dict:
    window = (Bill.cashier_id == shift.user_id, Bill.status == "paid", Bill.created_at >= shift.opened_at, Bill.created_at < until)
    by_method = dict(db.execute(
        select(Payment.method, func.sum(Payment.amount)).join(Bill).where(*window).group_by(Payment.method)
    ).all())
    bills = db.scalar(select(func.count(Bill.id)).where(*window))
    refunds = db.scalar(select(func.coalesce(func.sum(CreditNote.total), 0)).where(
        CreditNote.user_id == shift.user_id, CreditNote.refund_method == "cash",
        CreditNote.created_at >= shift.opened_at, CreditNote.created_at < until))
    collections = db.scalar(select(func.coalesce(func.sum(-CustomerLedger.amount), 0)).where(
        CustomerLedger.user_id == shift.user_id, CustomerLedger.kind == "payment", CustomerLedger.method == "cash",
        CustomerLedger.created_at >= shift.opened_at, CustomerLedger.created_at < until))
    return {"cash_sales": int(by_method.get("cash") or 0), "upi_sales": int(by_method.get("upi") or 0),
            "card_sales": int(by_method.get("card") or 0), "cash_refunds": int(refunds or 0),
            "cash_collections": int(collections or 0), "bills": int(bills or 0)}


def shift_out(db: Session, shift: Shift) -> ShiftOut:
    if shift.closed_at is None:
        figures = _figures(db, shift, datetime.now(timezone.utc))
        expected = shift.opening_cash + figures["cash_sales"] + figures["cash_collections"] - figures["cash_refunds"]
    else:
        figures = {key: getattr(shift, key) for key in ("cash_sales", "upi_sales", "card_sales", "cash_refunds", "cash_collections", "bills")}
        expected = shift.expected_cash
    return ShiftOut(
        id=shift.id, user_name=shift.user.full_name, opened_at=shift.opened_at, closed_at=shift.closed_at,
        closed_by_name=shift.closed_by.full_name if shift.closed_by else None, opening_cash=shift.opening_cash,
        expected_cash=expected, counted_cash=shift.counted_cash,
        difference=None if shift.counted_cash is None else shift.counted_cash - expected, note=shift.note, **figures,
    )


def _open_shift(db: Session, user_id: int) -> Shift | None:
    return db.scalar(select(Shift).where(Shift.user_id == user_id, Shift.closed_at.is_(None)).order_by(Shift.id.desc()))


@router.get("/current", response_model=ShiftOut | None)
def current_shift(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The signed-in user's open shift with its running totals, or null."""
    shift = _open_shift(db, user.id)
    return shift_out(db, shift) if shift else None


@router.post("/open", response_model=ShiftOut, status_code=201)
def open_shift(payload: ShiftOpen, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if _open_shift(db, user.id):
        raise HTTPException(status_code=409, detail="You already have an open shift. Close it first.")
    shift = Shift(user_id=user.id, opening_cash=payload.opening_cash)
    db.add(shift)
    db.flush()
    audit(db, user, "shift.opened", shift_id=shift.id, opening_cash=payload.opening_cash)
    db.commit()
    return shift_out(db, db.get(Shift, shift.id))


@router.post("/{shift_id}/close", response_model=ShiftOut)
def close_shift(shift_id: int, payload: ShiftClose, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Close with the cash counted. Cashiers close their own shift; managers can close anyone's."""
    shift = db.get(Shift, shift_id)
    if shift is None or (shift.user_id != user.id and not is_manager(user)):
        raise HTTPException(status_code=404, detail="No such shift.")
    if shift.closed_at is not None:
        raise HTTPException(status_code=409, detail="This shift is already closed.")
    now = datetime.now(timezone.utc)
    figures = _figures(db, shift, now)
    for key, value in figures.items():
        setattr(shift, key, value)
    shift.expected_cash = shift.opening_cash + figures["cash_sales"] + figures["cash_collections"] - figures["cash_refunds"]
    shift.counted_cash = payload.counted_cash
    shift.closed_at, shift.closed_by_id, shift.note = now, user.id, payload.note
    difference = payload.counted_cash - shift.expected_cash
    audit(db, user, "shift.closed", shift_id=shift.id, cashier=shift.user.full_name, expected=shift.expected_cash,
          counted=payload.counted_cash, difference=difference)
    db.commit()
    db.refresh(shift)
    return shift_out(db, shift)


@router.get("", response_model=list[ShiftOut])
def list_shifts(start: date, end: date, tz_offset: int = 0, _: User = Depends(require_role("manager")),
                db: Session = Depends(get_db)):
    """Shifts opened in a local date range, newest first, with open ones' running totals."""
    if end < start or (end - start).days > 366:
        raise HTTPException(status_code=400, detail="Choose a range of at most one year.")
    start_utc, end_utc, _offset = local_day_bounds(start, end, tz_offset)
    shifts = db.scalars(select(Shift).where(Shift.opened_at >= start_utc, Shift.opened_at < end_utc).order_by(Shift.id.desc()).limit(1000))
    return [shift_out(db, shift) for shift in shifts]
