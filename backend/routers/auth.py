"""Sign-up of new stores, sign-in, staff accounts and store settings."""

import os

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import get_db
from models import (
    AuditEntry, AuthStatus, ForgotPassword, LoginRequest, LoginResponse, PasswordChange, RecoveryEmail, ResetCodeSent,
    ResetPassword, SetupProgress, SignupRequest, StoreSettingsIn, StoreSettingsOut, UserCreate, UserOut, UserUpdate,
)
from services.catalog import get_settings
from services.mailer import send_email
from services.password_reset import (
    SENT, check_code, codes_per_account, codes_per_address, email_body, new_code, resets_per_address,
)
from services.subscriptions import check_room_for_user, start_trial
from services.security import (
    audit, authenticate, check_store_open, clear_login_failures, create_session, current_token, current_user,
    end_session, end_user_sessions, hash_password, login_failures_by_address, login_locked_for, record_login_failure,
    require_role, signup_allowed, verify_password,
)
from tables import AuditLog, Bill, Product, Store, StoreSettings, User
from tenancy import all_stores, store_id_of, use_store

router = APIRouter(prefix="/api", tags=["auth"])


def user_out(user: User) -> UserOut:
    return UserOut(id=user.id, username=user.username, full_name=user.full_name, role=user.role, active=user.active,
                   email=user.email)


def _address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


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
    if not signup_allowed(_address(request)):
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
    user = User(username=payload.username, full_name=payload.full_name, role="owner", email=payload.email,
                password_hash=hash_password(payload.password))
    db.add(user)
    db.flush()
    audit(db, user, "store.created", store=payload.store_name, code=store.code)
    token = create_session(db, user)
    db.commit()
    return LoginResponse(token=token, user=user_out(user))


@router.post("/auth/login", response_model=LoginResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    key = f"{payload.store_code}:{payload.username}"
    address = _address(request)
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


@router.put("/auth/email", response_model=UserOut)
def set_recovery_email(payload: RecoveryEmail, user: User = Depends(require_role("owner")), db: Session = Depends(get_db)):
    """The owner's recovery email, where a code goes if they forget their password."""
    user = db.merge(user)
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=400, detail="Your password is not correct.")
    if payload.email != user.email:
        user.email = payload.email
        audit(db, user, "user.email_changed", user_id=user.id, email=payload.email or "(removed)")
        db.commit()
    return user_out(user)


# ── Forgotten password (owners): a code by email ────────────────────────────

def _find_owner(db: Session, store_code: str, username: str) -> User | None:
    with all_stores(db):
        user = db.scalar(select(User).join(Store, Store.id == User.store_id)
                         .where(Store.code == store_code, User.username == username))
    return user if user is not None and user.active and user.role == "owner" else None


@router.post("/auth/forgot", response_model=ResetCodeSent, status_code=202)
def forgot_password(payload: ForgotPassword, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Email a reset code to the store owner. The answer is the same whether or not the account exists."""
    if not codes_per_address.hit(_address(request)):
        raise HTTPException(status_code=429, detail="Too many reset requests from this network. Try again in an hour.")
    user = _find_owner(db, payload.store_code, payload.username)
    if user is not None and user.email and codes_per_account.hit(f"user:{user.id}"):
        code = new_code(db, "user", user.id)
        db.commit()
        background.add_task(send_email, user.email, "Your QuickNote password reset code",
                            email_body(user.full_name, code, "store"))
    return ResetCodeSent(detail=SENT)


@router.post("/auth/reset", status_code=204)
def reset_password(payload: ResetPassword, request: Request, db: Session = Depends(get_db)):
    """Set a new password with the emailed code. Signs the owner out on every device."""
    if not resets_per_address.hit(_address(request)):
        raise HTTPException(status_code=429, detail="Too many tries from this network. Try again in an hour.")
    user = _find_owner(db, payload.store_code, payload.username)
    check_code(db, "user", user.id if user else None, payload.code)
    use_store(db, user.store_id)
    user.password_hash = hash_password(payload.new_password)
    end_user_sessions(db, user.id)
    clear_login_failures(f"{payload.store_code}:{payload.username}")
    audit(db, user, "user.password_reset_by_email", user_id=user.id)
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
def setup_progress(user: User = Depends(require_role("owner")), db: Session = Depends(get_db)):
    settings = get_settings(db)
    on_sale = Product.active.is_(True)
    return SetupProgress(
        store_details=bool(settings.address and settings.phone),
        gstin=bool(settings.gstin),
        products=db.scalar(select(func.count(Product.id)).where(on_sale)),
        hsn_missing=db.scalar(select(func.count(Product.id)).where(on_sale, Product.hsn_code.is_(None))),
        staff=db.scalar(select(func.count(User.id)).where(User.active.is_(True), User.role != "owner")),
        bills=db.scalar(select(func.count(Bill.id))),
        recovery_email=bool(user.email),
    )


@router.get("/audit", response_model=list[AuditEntry])
def audit_log(limit: int = 200, _: User = Depends(require_role("owner")), db: Session = Depends(get_db)):
    entries = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(min(max(limit, 1), 1000)))
    return [AuditEntry(id=e.id, created_at=e.created_at,
                       user_name=e.user.full_name if e.user else "QuickNote support" if e.action.startswith("support.") else "System",
                       action=e.action, detail=e.detail) for e in entries]
