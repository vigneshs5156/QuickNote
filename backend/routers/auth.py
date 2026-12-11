"""Sign-in, first-run setup, staff accounts and store settings."""

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from database import get_db
from models import (
    AuditEntry, AuthStatus, LoginRequest, LoginResponse, PasswordChange, SetupRequest, StoreSettingsIn,
    StoreSettingsOut, UserCreate, UserOut, UserUpdate,
)
from services.catalog import get_settings
from services.security import (
    audit, authenticate, clear_login_failures, create_session, current_token, current_user, end_session,
    end_user_sessions, hash_password, login_locked_for, record_login_failure, require_role, verify_password,
)
from tables import AuditLog, User

router = APIRouter(prefix="/api", tags=["auth"])


def user_out(user: User) -> UserOut:
    return UserOut(id=user.id, username=user.username, full_name=user.full_name, role=user.role, active=user.active)


@router.get("/auth/status", response_model=AuthStatus)
def auth_status(db: Session = Depends(get_db)):
    """Whether the first owner account still needs creating."""
    return AuthStatus(needs_setup=db.scalar(select(func.count(User.id))) == 0, store_name=get_settings(db).name)


@router.post("/auth/setup", response_model=LoginResponse, status_code=201)
def first_run_setup(payload: SetupRequest, db: Session = Depends(get_db)):
    """Create the owner account. Only works while there are no users at all."""
    if db.scalar(select(func.count(User.id))):
        raise HTTPException(status_code=409, detail="This store is already set up. Please sign in.")
    user = User(username=payload.username, full_name=payload.full_name, role="owner", password_hash=hash_password(payload.password))
    db.add(user)
    get_settings(db).name = payload.store_name
    db.flush()
    audit(db, user, "store.setup", store=payload.store_name)
    token = create_session(db, user)
    db.commit()
    return LoginResponse(token=token, user=user_out(user))


@router.post("/auth/login", response_model=LoginResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    wait = login_locked_for(payload.username)
    if wait:
        raise HTTPException(status_code=429, detail=f"Too many wrong attempts. Try again in {wait // 60 + 1} min.")
    user = authenticate(db, payload.username, payload.password)
    if user is None:
        record_login_failure(payload.username)
        raise HTTPException(status_code=401, detail="Wrong username or password.")
    clear_login_failures(payload.username)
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
    return StoreSettingsOut(name=s.name, address=s.address, phone=s.phone, gstin=s.gstin, receipt_footer=s.receipt_footer,
                            round_to_rupee=s.round_to_rupee, cashier_max_discount_percent=float(s.cashier_max_discount_percent))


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


@router.get("/audit", response_model=list[AuditEntry])
def audit_log(limit: int = 200, _: User = Depends(require_role("owner")), db: Session = Depends(get_db)):
    entries = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(min(max(limit, 1), 1000)))
    return [AuditEntry(id=e.id, created_at=e.created_at, user_name=e.user.full_name if e.user else "System",
                       action=e.action, detail=e.detail) for e in entries]
