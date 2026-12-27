"""Sign-up of new stores, sign-in, staff accounts and store settings."""

import os

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import get_db
from models import (
    AuditEntry, AuthStatus, LoginRequest, LoginResponse, PasswordChange, SetupProgress, SignupRequest, StoreSettingsIn,
    StoreSettingsOut, UserCreate, UserOut, UserUpdate,
)
from services.catalog import get_settings
from services.subscriptions import check_room_for_user, start_trial
from services.security import (
    audit, authenticate, check_store_open, clear_login_failures, create_session, current_token, current_user,
    end_session, end_user_sessions, hash_password, login_failures_by_address, login_locked_for, record_login_failure,
    require_role, signup_allowed, verify_password,
)
from tables import AuditLog, Bill, Product, Store, StoreSettings, User
from tenancy import store_id_of, use_store

router = APIRouter(prefix="/api", tags=["auth"])


def user_out(user: User) -> UserOut:
    return UserOut(id=user.id, username=user.username, full_name=user.full_name, role=user.role, active=user.active)


def signup_enabled() -> bool:
    """SIGNUP_ENABLED=false closes sign-up, e.g. while stores are only added by invitation."""
    return os.getenv("SIGNUP_ENABLED", "true").strip().lower() not in {"0", "false", "no", "off"}


CODE_TAKEN = "That store code is taken. Please choose another."
# Codes that would clash with the app's own addresses if stores later get their own subdomain or path.
RESERVED_CODES = {"admin", "api", "app", "www", "help", "support", "login", "signup", "static", "assets", "quicknote"}


@router.get("/auth/status", response_model=AuthStatus)
def auth_status():
    return AuthStatus(signup_enabled=signup_enabled())


@router.post("/auth/signup", response_model=LoginResponse, status_code=201)
def signup(payload: SignupRequest, request: Request, db: Session = Depends(get_db)):
    """Open a new store with its owner account, and sign the owner in."""
    if not signup_enabled():
        raise HTTPException(status_code=403, detail="New stores can't be created here. Please contact support.")
    if payload.store_code in RESERVED_CODES:
        raise HTTPException(status_code=400, detail="That store code is reserved. Please choose another.")
    if db.scalar(select(Store.id).where(Store.code == payload.store_code)) is not None:
        raise HTTPException(status_code=409, detail=CODE_TAKEN)
    if not signup_allowed(request.client.host if request.client else "unknown"):
        raise HTTPException(status_code=429, detail="Too many new stores from this network. Try again in an hour.")
    store = Store(code=payload.store_code)
    db.add(store)
    try:
        db.flush()
    except IntegrityError as error:  # someone took the code a moment ago
        db.rollback()
        raise HTTPException(status_code=409, detail=CODE_TAKEN) from error
    use_store(db, store.id)
    start_trial(db, store)
    db.add(StoreSettings(name=payload.store_name))
    user = User(username=payload.username, full_name=payload.full_name, role="owner", password_hash=hash_password(payload.password))
    db.add(user)
    db.flush()
    audit(db, user, "store.created", store=payload.store_name, code=store.code)
    token = create_session(db, user)
    db.commit()
    return LoginResponse(token=token, user=user_out(user))


@router.post("/auth/login", response_model=LoginResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    key = f"{payload.store_code}:{payload.username}"
    address = request.client.host if request.client else "unknown"
    wait = login_locked_for(key)
    if wait:
        raise HTTPException(status_code=429, detail=f"Too many wrong attempts. Try again in {wait // 60 + 1} min.")
    if login_failures_by_address.blocked(address):
        raise HTTPException(status_code=429, detail="Too many wrong passwords from this network. Try again in 15 minutes.")
    user = authenticate(db, payload.store_code, payload.username, payload.password)
    if user is None:
        record_login_failure(key)
        login_failures_by_address.hit(address)
        raise HTTPException(status_code=401, detail="Wrong store code, username or password.")
    clear_login_failures(key)
    check_store_open(db.get(Store, user.store_id))
    use_store(db, user.store_id)
    token = create_session(db, user)
    db.commit()
    return LoginResponse(token=token, user=user_out(user))


@router.post("/auth/logout", status_code=204)
def logout(token: str = Depends(current_token), db: Session = Depends(get_db)):
    if token:
        end_session(db, token)
        db.commit()
    return Response(status_code=204)


@router.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user_out(user)


@router.post("/auth/password", status_code=204)
def change_password(payload: PasswordChange, user: User = Depends(current_user), db: Session = Depends(get_db)):
    user = db.merge(user)
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Your current password is not correct.")
    user.password_hash = hash_password(payload.new_password)
    audit(db, user, "user.password_changed", user_id=user.id)
    db.commit()
    return Response(status_code=204)


# ── Staff (owner only) ──────────────────────────────────────────────────────

@router.get("/users", response_model=list[UserOut])
def list_users(_: User = Depends(require_role("owner")), db: Session = Depends(get_db)):
    return [user_out(u) for u in db.scalars(select(User).order_by(User.active.desc(), User.full_name))]


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(payload: UserCreate, owner: User = Depends(require_role("owner")), db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.username == payload.username)):
        raise HTTPException(status_code=400, detail="That username is taken.")
    check_room_for_user(db)
    user = User(username=payload.username, full_name=payload.full_name, role=payload.role, password_hash=hash_password(payload.password))
    db.add(user)
    db.flush()
    audit(db, owner, "user.created", user_id=user.id, username=user.username, role=user.role)
    db.commit()
    return user_out(user)


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: int, payload: UserUpdate, owner: User = Depends(require_role("owner")), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="No such user.")
    if payload.active and not user.active:
        check_room_for_user(db)
    losing_owner = user.role == "owner" and ((payload.role and payload.role != "owner") or payload.active is False)
    if losing_owner:
        owners = db.scalar(select(func.count(User.id)).where(User.role == "owner", User.active.is_(True)))
        if owners <= 1:
            raise HTTPException(status_code=400, detail="The store needs at least one active owner.")
    changes = {}
    for field in ("full_name", "role", "active"):
        value = getattr(payload, field)
        if value is not None and value != getattr(user, field):
            changes[field] = [getattr(user, field), value]
            setattr(user, field, value)
    if payload.password:
        user.password_hash = hash_password(payload.password)
        changes["password"] = "reset"
    if payload.password or payload.active is False or "role" in changes:
        end_user_sessions(db, user.id)  # sign them out everywhere
    if changes:
        audit(db, owner, "user.updated", user_id=user.id, username=user.username, changes=changes)
    db.commit()
    return user_out(user)


# ── Store settings ──────────────────────────────────────────────────────────

def _settings_out(db: Session) -> StoreSettingsOut:
    s = get_settings(db)
    code = db.get(Store, store_id_of(db)).code
    return StoreSettingsOut(code=code, name=s.name, address=s.address, phone=s.phone, gstin=s.gstin, receipt_footer=s.receipt_footer,
                            invoice_prefix=s.invoice_prefix or "", round_to_rupee=s.round_to_rupee,
                            cashier_max_discount_percent=float(s.cashier_max_discount_percent))


@router.get("/settings", response_model=StoreSettingsOut)
def read_settings(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return _settings_out(db)


@router.put("/settings", response_model=StoreSettingsOut)
def save_settings(payload: StoreSettingsIn, owner: User = Depends(require_role("owner")), db: Session = Depends(get_db)):
    settings = get_settings(db)
    for field, value in payload.model_dump().items():
        setattr(settings, field, value)
    audit(db, owner, "settings.updated", **payload.model_dump())
    db.commit()
    return _settings_out(db)


@router.get("/setup-progress", response_model=SetupProgress)
def setup_progress(_: User = Depends(require_role("owner")), db: Session = Depends(get_db)):
    settings = get_settings(db)
    on_sale = Product.active.is_(True)
    return SetupProgress(
        store_details=bool(settings.address and settings.phone),
        gstin=bool(settings.gstin),
        products=db.scalar(select(func.count(Product.id)).where(on_sale)),
        hsn_missing=db.scalar(select(func.count(Product.id)).where(on_sale, Product.hsn_code.is_(None))),
        staff=db.scalar(select(func.count(User.id)).where(User.active.is_(True), User.role != "owner")),
        bills=db.scalar(select(func.count(Bill.id))),
    )


@router.get("/audit", response_model=list[AuditEntry])
def audit_log(limit: int = 200, _: User = Depends(require_role("owner")), db: Session = Depends(get_db)):
    entries = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(min(max(limit, 1), 1000)))
    return [AuditEntry(id=e.id, created_at=e.created_at,
                       user_name=e.user.full_name if e.user else "QuickNote support" if e.action.startswith("support.") else "System",
                       action=e.action, detail=e.detail) for e in entries]
