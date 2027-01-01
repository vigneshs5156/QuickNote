"""Platform admin: the people who run the service look after the stores on it.

Admins sign in with their own accounts (made with manage.py) and see every store. Each change is written to
the admin activity log, and changes a store's owner should know about also go into that store's own log.
"""

import json
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from database import get_db
from models import (
    AdminAuditEntry, AdminForgotPassword, AdminLoginRequest, AdminLoginResponse, AdminOut, AdminPaymentOut,
    AdminResetPassword, AuditEntry, PlanCreate, PlanIn, PlanOut, PlatformOverview, RecordPayment, ResetCodeSent, SetPlan,
    StoreDetail, StoreList, StoreNotes, StoreStaff, StoreSummary, SuspendRequest, TemporaryPassword,
)
from routers.subscription import payment_out, plan_out
from services.mailer import send_email
from services.password_reset import (
    SENT, check_code, codes_per_account, codes_per_address, email_body, new_code, resets_per_address,
)
from services.subscriptions import REMIND_DAYS, apply_payment, end_of_day_in_india, lock_subscription, price, standing
from services.security import (
    admin_audit, authenticate_admin, clear_login_failures, create_admin_session, current_admin, current_token,
    end_admin_session, end_store_sessions, end_user_sessions, hash_password, login_locked_for, record_login_failure,
)
from tables import AdminAuditLog, AdminSession, AuditLog, Bill, Plan, PlatformAdmin, Product, Store, StoreSettings, SubscriptionPayment, User

router = APIRouter(prefix="/api/admin", tags=["platform admin"])

RECENT = timedelta(days=30)


def _admin_out(admin: PlatformAdmin) -> AdminOut:
    return AdminOut(id=admin.id, username=admin.username, full_name=admin.full_name, email=admin.email)


def _store_log(db: Session, store_id: int, action: str, **detail) -> None:
    """An entry in the store's own activity log, so its owner sees what support did."""
    db.add(AuditLog(store_id=store_id, user_id=None, action=action, detail=json.dumps(detail, default=str, ensure_ascii=False)))


def _get_store(db: Session, store_id: int) -> Store:
    store = db.get(Store, store_id)
    if store is None:
        raise HTTPException(status_code=404, detail="No such store.")
    return store


# ── Sign-in ─────────────────────────────────────────────────────────────────

@router.post("/login", response_model=AdminLoginResponse)
def admin_login(payload: AdminLoginRequest, db: Session = Depends(get_db)):
    key = f"admin:{payload.username}"
    wait = login_locked_for(key)
    if wait:
        raise HTTPException(status_code=429, detail=f"Too many wrong attempts. Try again in {wait // 60 + 1} min.")
    admin = authenticate_admin(db, payload.username, payload.password)
    if admin is None:
        record_login_failure(key)
        raise HTTPException(status_code=401, detail="Wrong username or password.")
    clear_login_failures(key)
    token = create_admin_session(db, admin)
    admin_audit(db, admin, "admin.signed_in")
    db.commit()
    return AdminLoginResponse(token=token, admin=_admin_out(admin))


def _client(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _find_admin(db: Session, username: str) -> PlatformAdmin | None:
    admin = db.scalar(select(PlatformAdmin).where(PlatformAdmin.username == username))
    return admin if admin is not None and admin.active else None


@router.post("/forgot", response_model=ResetCodeSent, status_code=202)
def admin_forgot_password(payload: AdminForgotPassword, request: Request, background: BackgroundTasks,
                          db: Session = Depends(get_db)):
    """Email a reset code to the admin's recovery email (set with manage.py). Same answer whether or not it exists."""
    if not codes_per_address.hit(_client(request)):
        raise HTTPException(status_code=429, detail="Too many reset requests from this network. Try again in an hour.")
    admin = _find_admin(db, payload.username)
    if admin is not None and admin.email and codes_per_account.hit(f"admin:{admin.id}"):
        code = new_code(db, "admin", admin.id)
        admin_audit(db, admin, "admin.reset_code_sent")
        db.commit()
        background.add_task(send_email, admin.email, "Your QuickNote admin password reset code",
                            email_body(admin.full_name, code, "QuickNote admin"))
    return ResetCodeSent(detail=SENT)


@router.post("/reset", status_code=204)
def admin_reset_password(payload: AdminResetPassword, request: Request, db: Session = Depends(get_db)):
    """Set a new admin password with the emailed code. Signs the admin out everywhere."""
    if not resets_per_address.hit(_client(request)):
        raise HTTPException(status_code=429, detail="Too many tries from this network. Try again in an hour.")
    admin = _find_admin(db, payload.username)
    check_code(db, "admin", admin.id if admin else None, payload.code)
    admin.password_hash = hash_password(payload.new_password)
    db.execute(delete(AdminSession).where(AdminSession.admin_id == admin.id))
    clear_login_failures(f"admin:{payload.username}")
    admin_audit(db, admin, "admin.password_reset")
    db.commit()
    return Response(status_code=204)


@router.post("/logout", status_code=204)
def admin_logout(token: str = Depends(current_token), db: Session = Depends(get_db)):
    if token:
        end_admin_session(db, token)
        db.commit()
    return Response(status_code=204)


@router.get("/me", response_model=AdminOut)
def admin_me(admin: PlatformAdmin = Depends(current_admin)):
    return _admin_out(admin)


# ── Stores ──────────────────────────────────────────────────────────────────

@router.get("/overview", response_model=PlatformOverview)
def overview(_: PlatformAdmin = Depends(current_admin), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    counts = dict(db.execute(select(Store.status, func.count()).group_by(Store.status)).all())
    bills, sales = db.execute(select(func.count(Bill.id), func.coalesce(func.sum(Bill.total), 0))
                              .where(Bill.status == "paid", Bill.created_at >= now - RECENT)).one()
    paying = on_trial = trials_ending = monthly_revenue = 0
    for store in db.scalars(select(Store).where(Store.status == "active", or_(Store.paid_until.is_not(None), Store.trial_ends_at.is_not(None)))):
        now_standing = standing(db, store, now)
        if now_standing.state in ("paid", "grace"):
            paying += 1
            monthly_revenue += price(store.plan, store.billing_period) // (12 if store.billing_period == "yearly" else 1)
        elif now_standing.state == "trial":
            on_trial += 1
            trials_ending += now_standing.ends_at < now + timedelta(days=REMIND_DAYS)
    return PlatformOverview(
        stores=sum(counts.values()), active=counts.get("active", 0), suspended=counts.get("suspended", 0),
        paying=paying, on_trial=on_trial, trials_ending_soon=trials_ending, monthly_revenue=monthly_revenue,
        new_last_7_days=db.scalar(select(func.count(Store.id)).where(Store.created_at >= now - timedelta(days=7))),
        billing_last_7_days=db.scalar(select(func.count(func.distinct(Bill.store_id))).where(Bill.created_at >= now - timedelta(days=7))),
        bills_last_30_days=bills, sales_last_30_days=int(sales),
    )


def _summaries(db: Session, rows: list[tuple[Store, StoreSettings | None]]) -> list[StoreSummary]:
    """Figures for a page of stores, a handful of grouped queries rather than several per store."""
    ids = [store.id for store, _ in rows]
    since = datetime.now(timezone.utc) - RECENT
    owners: dict[int, User] = {}
    for user in db.scalars(select(User).where(User.store_id.in_(ids), User.role == "owner").order_by(User.active.desc(), User.id)):
        owners.setdefault(user.store_id, user)
    staff = dict(db.execute(select(User.store_id, func.count()).where(User.store_id.in_(ids), User.active.is_(True)).group_by(User.store_id)).all())
    products = dict(db.execute(select(Product.store_id, func.count()).where(Product.store_id.in_(ids), Product.active.is_(True)).group_by(Product.store_id)).all())
    recent = {store_id: (count, int(total)) for store_id, count, total in db.execute(
        select(Bill.store_id, func.count(), func.coalesce(func.sum(Bill.total), 0))
        .where(Bill.store_id.in_(ids), Bill.status == "paid", Bill.created_at >= since).group_by(Bill.store_id))}
    last_bill = dict(db.execute(select(Bill.store_id, func.max(Bill.created_at)).where(Bill.store_id.in_(ids)).group_by(Bill.store_id)).all())

    out = []
    for store, settings in rows:
        owner = owners.get(store.id)
        last = last_bill.get(store.id)
        now_standing = standing(db, store)
        out.append(StoreSummary(
            plan_name=now_standing.plan.name, plan_state=now_standing.state, plan_ends_at=now_standing.ends_at,
            id=store.id, code=store.code, name=settings.name if settings else store.code, phone=settings.phone if settings else "",
            status=store.status, created_at=store.created_at, owner_name=owner.full_name if owner else None,
            owner_username=owner.username if owner else None, staff=staff.get(store.id, 0), products=products.get(store.id, 0),
            bills_last_30_days=recent.get(store.id, (0, 0))[0], sales_last_30_days=recent.get(store.id, (0, 0))[1],
            last_bill_at=last.replace(tzinfo=timezone.utc) if last and last.tzinfo is None else last,
        ))
    return out


@router.get("/stores", response_model=StoreList)
def list_stores(q: str = "", status: str = "all", _: PlatformAdmin = Depends(current_admin), db: Session = Depends(get_db)):
    """Newest first. Search by store name, code, phone or owner username."""
    query = select(Store, StoreSettings).outerjoin(StoreSettings, StoreSettings.store_id == Store.id)
    if status in ("active", "suspended"):
        query = query.where(Store.status == status)
    term = q.strip().lower()
    if term:
        owners = select(User.store_id).where(User.username.contains(term))
        query = query.where(or_(Store.code.contains(term), func.lower(StoreSettings.name).contains(term),
                                StoreSettings.phone.contains(term), Store.id.in_(owners)))
    limit = 500
    rows = db.execute(query.order_by(Store.created_at.desc(), Store.id.desc()).limit(limit + 1)).all()
    return StoreList(stores=_summaries(db, [tuple(row) for row in rows[:limit]]), truncated=len(rows) > limit)


def _detail(db: Session, store: Store) -> StoreDetail:
    settings = db.scalar(select(StoreSettings).where(StoreSettings.store_id == store.id))
    summary = _summaries(db, [(store, settings)])[0]
    bills, sales = db.execute(select(func.count(Bill.id), func.coalesce(func.sum(Bill.total), 0))
                              .where(Bill.store_id == store.id, Bill.status == "paid")).one()
    users = db.scalars(select(User).where(User.store_id == store.id).order_by(User.active.desc(), User.role.desc(), User.full_name))
    activity = db.scalars(select(AuditLog).where(AuditLog.store_id == store.id).order_by(AuditLog.id.desc()).limit(30))
    return StoreDetail(
        **summary.model_dump(), address=settings.address if settings else "", gstin=settings.gstin if settings else "",
        status_reason=store.status_reason, status_changed_at=store.status_changed_at, notes=store.notes,
        total_bills=bills, total_sales=int(sales),
        plan_id=store.plan_id, billing_period=store.billing_period, paid_until=store.paid_until, trial_ends_at=store.trial_ends_at,
        payments=[payment_out(p) for p in db.scalars(
            select(SubscriptionPayment).where(SubscriptionPayment.store_id == store.id, SubscriptionPayment.status == "paid")
            .order_by(SubscriptionPayment.id.desc()).limit(50))],
        users=[StoreStaff(id=u.id, username=u.username, full_name=u.full_name, role=u.role, active=u.active, created_at=u.created_at) for u in users],
        activity=[AuditEntry(id=e.id, created_at=e.created_at, user_name=e.user.full_name if e.user else "QuickNote support",
                             action=e.action, detail=e.detail) for e in activity],
    )


@router.get("/stores/{store_id}", response_model=StoreDetail)
def store_detail(store_id: int, _: PlatformAdmin = Depends(current_admin), db: Session = Depends(get_db)):
    return _detail(db, _get_store(db, store_id))


@router.put("/stores/{store_id}/notes", response_model=StoreDetail)
def save_notes(store_id: int, payload: StoreNotes, admin: PlatformAdmin = Depends(current_admin), db: Session = Depends(get_db)):
    store = _get_store(db, store_id)
    store.notes = payload.notes
    admin_audit(db, admin, "store.notes_changed", store_id=store.id)
    db.commit()
    return _detail(db, store)


@router.post("/stores/{store_id}/suspend", response_model=StoreDetail)
def suspend_store(store_id: int, payload: SuspendRequest, admin: PlatformAdmin = Depends(current_admin), db: Session = Depends(get_db)):
    """Signs everyone in the store out and stops them signing in. Their data is kept."""
    store = _get_store(db, store_id)
    if store.status == "suspended":
        raise HTTPException(status_code=400, detail="This store is already suspended.")
    store.status, store.status_reason, store.status_changed_at = "suspended", payload.reason, datetime.now(timezone.utc)
    end_store_sessions(db, store.id)
    admin_audit(db, admin, "store.suspended", store_id=store.id, reason=payload.reason)
    _store_log(db, store.id, "support.store_suspended", reason=payload.reason)
    db.commit()
    return _detail(db, store)


@router.post("/stores/{store_id}/reactivate", response_model=StoreDetail)
def reactivate_store(store_id: int, admin: PlatformAdmin = Depends(current_admin), db: Session = Depends(get_db)):
    store = _get_store(db, store_id)
    if store.status == "active":
        raise HTTPException(status_code=400, detail="This store is already active.")
    store.status, store.status_reason, store.status_changed_at = "active", "", datetime.now(timezone.utc)
    admin_audit(db, admin, "store.reactivated", store_id=store.id)
    _store_log(db, store.id, "support.store_reactivated")
    db.commit()
    return _detail(db, store)


@router.post("/stores/{store_id}/users/{user_id}/reset-password", response_model=TemporaryPassword)
def reset_password(store_id: int, user_id: int, admin: PlatformAdmin = Depends(current_admin), db: Session = Depends(get_db)):
    """For a locked-out owner. Returns a temporary password once; it isn't stored anywhere readable.
    The person should change it under Settings after signing in."""
    user = db.get(User, user_id)
    if user is None or user.store_id != store_id:
        raise HTTPException(status_code=404, detail="No such person in this store.")
    password = secrets.token_urlsafe(9)
    user.password_hash = hash_password(password)
    end_user_sessions(db, user.id)
    admin_audit(db, admin, "user.password_reset", store_id=store_id, user_id=user.id, username=user.username)
    _store_log(db, store_id, "support.password_reset", user_id=user.id, username=user.username)
    db.commit()
    return TemporaryPassword(username=user.username, password=password)


# ── Subscriptions ───────────────────────────────────────────────────────────

@router.post("/stores/{store_id}/payments", response_model=StoreDetail, status_code=201)
def record_payment(store_id: int, payload: RecordPayment, admin: PlatformAdmin = Depends(current_admin), db: Session = Depends(get_db)):
    """A payment taken outside the app. Extends the store's plan just as an online payment would."""
    store = _get_store(db, store_id)
    plan = db.get(Plan, payload.plan_id)
    if plan is None:
        raise HTTPException(status_code=400, detail="No such plan.")
    store = lock_subscription(db, store.id)
    payment = SubscriptionPayment(store_id=store.id, plan=plan, billing_period=payload.billing_period, amount=payload.amount,
                                  method=payload.method, reference=payload.reference, note=payload.note, recorded_by_id=admin.id)
    db.add(payment)
    apply_payment(db, store, payment)
    admin_audit(db, admin, "payment.recorded", store_id=store.id, plan=plan.name, period=payload.billing_period,
                total=payload.amount, method=payload.method, reference=payload.reference)
    _store_log(db, store.id, "subscription.paid", plan=plan.name, period=payload.billing_period, total=payload.amount,
               via=payload.method)
    db.commit()
    return _detail(db, store)


@router.put("/stores/{store_id}/plan", response_model=StoreDetail)
def set_plan(store_id: int, payload: SetPlan, admin: PlatformAdmin = Depends(current_admin), db: Session = Depends(get_db)):
    """Put a store on a plan until the end of a date (Indian time), with no payment."""
    store = _get_store(db, store_id)
    plan = db.get(Plan, payload.plan_id)
    if plan is None:
        raise HTTPException(status_code=400, detail="No such plan.")
    until = end_of_day_in_india(payload.active_until)
    if until <= datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Choose a date from today on.")
    store = lock_subscription(db, store.id)
    before = standing(db, store)
    store.plan, store.paid_until = plan, until
    admin_audit(db, admin, "plan.set", store_id=store.id, plan=plan.name, until=payload.active_until.isoformat(),
                reason=payload.reason, before=f"{before.plan.name} ({before.state})")
    _store_log(db, store.id, "support.plan_set", plan=plan.name, until=payload.active_until.isoformat())
    db.commit()
    return _detail(db, store)


@router.get("/payments", response_model=list[AdminPaymentOut])
def all_payments(limit: int = 300, _: PlatformAdmin = Depends(current_admin), db: Session = Depends(get_db)):
    rows = db.execute(select(SubscriptionPayment, Store.code).join(Store, Store.id == SubscriptionPayment.store_id)
                      .where(SubscriptionPayment.status == "paid")
                      .order_by(SubscriptionPayment.paid_at.desc()).limit(min(max(limit, 1), 1000))).all()
    return [AdminPaymentOut(**payment_out(payment).model_dump(), store_id=payment.store_id, store_code=code) for payment, code in rows]


# ── Plans ───────────────────────────────────────────────────────────────────

@router.get("/plans", response_model=list[PlanOut])
def list_plans(_: PlatformAdmin = Depends(current_admin), db: Session = Depends(get_db)):
    plans = db.scalars(select(Plan).order_by(Plan.sort_order, Plan.id)).all()
    counts: dict[int, int] = {}
    for store in db.scalars(select(Store).where(Store.status == "active")):
        plan_id = standing(db, store).plan.id
        counts[plan_id] = counts.get(plan_id, 0) + 1
    return [plan_out(plan, counts.get(plan.id, 0)) for plan in plans]


@router.post("/plans", response_model=PlanOut, status_code=201)
def create_plan(payload: PlanCreate, admin: PlatformAdmin = Depends(current_admin), db: Session = Depends(get_db)):
    if db.scalar(select(Plan.id).where(Plan.code == payload.code)) is not None:
        raise HTTPException(status_code=400, detail="A plan with that code already exists.")
    plan = Plan(**payload.model_dump())
    db.add(plan)
    db.flush()
    admin_audit(db, admin, "plan.created", **payload.model_dump())
    db.commit()
    return plan_out(plan)


@router.put("/plans/{plan_id}", response_model=PlanOut)
def update_plan(plan_id: int, payload: PlanIn, admin: PlatformAdmin = Depends(current_admin), db: Session = Depends(get_db)):
    """Changes apply to every store on the plan straight away. New prices apply to the next payment."""
    plan = db.get(Plan, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="No such plan.")
    if plan.code == "free" and (payload.monthly_price or payload.yearly_price):
        raise HTTPException(status_code=400, detail="The Free plan is what stores fall back to; it must stay free.")
    changes = {key: [getattr(plan, key), value] for key, value in payload.model_dump().items() if getattr(plan, key) != value}
    for key, value in payload.model_dump().items():
        setattr(plan, key, value)
    if changes:
        admin_audit(db, admin, "plan.updated", plan=plan.code, changes=changes)
    db.commit()
    return plan_out(plan)


@router.get("/audit", response_model=list[AdminAuditEntry])
def admin_activity(limit: int = 200, store_id: int | None = None, _: PlatformAdmin = Depends(current_admin),
                   db: Session = Depends(get_db)):
    query = select(AdminAuditLog).order_by(AdminAuditLog.id.desc()).limit(min(max(limit, 1), 1000))
    if store_id is not None:
        query = query.where(AdminAuditLog.store_id == store_id)
    return [AdminAuditEntry(id=e.id, created_at=e.created_at, admin_name=e.admin.full_name if e.admin else "—",
                            store_id=e.store_id, store_code=e.store.code if e.store else None, action=e.action, detail=e.detail)
            for e in db.scalars(query)]
