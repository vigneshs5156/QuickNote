"""Passwords, login sessions, role checks and the audit log. Signing in also picks the request's store."""

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

from fastapi import Depends, Header, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from database import get_db
from tables import AdminAuditLog, AdminSession, AuditLog, PlatformAdmin, Store, User, UserSession
from tenancy import all_stores, use_all_stores, use_store

SESSION_LIFETIME = timedelta(days=7)
ADMIN_SESSION_LIFETIME = timedelta(hours=12)
_SCRYPT = {"n": 2**14, "r": 8, "p": 1}


# ── Passwords ───────────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_b64, digest_b64 = stored.split("$")
        expected = base64.b64decode(digest_b64)
        actual = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt_b64), dklen=len(expected), **_SCRYPT)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# A real hash to compare against when the username doesn't exist, so timing doesn't reveal it.
_DUMMY_HASH = hash_password(secrets.token_hex(8))


# ── Login throttling ────────────────────────────────────────────────────────

_MAX_FAILURES = 5
_LOCK_SECONDS = 300
_failures: dict[str, tuple[int, float]] = {}
_failures_lock = threading.Lock()


def login_locked_for(username: str) -> int:
    """Seconds until this login (store code and username) may try again (0 when not locked)."""
    with _failures_lock:
        count, last = _failures.get(username, (0, 0.0))
    if count >= _MAX_FAILURES:
        remaining = int(last + _LOCK_SECONDS - time.monotonic())
        if remaining > 0:
            return remaining
        with _failures_lock:
            _failures.pop(username, None)
    return 0


def record_login_failure(username: str) -> None:
    with _failures_lock:
        count, _ = _failures.get(username, (0, 0.0))
        _failures[username] = (count + 1, time.monotonic())


def clear_login_failures(username: str) -> None:
    with _failures_lock:
        _failures.pop(username, None)


_SIGNUPS_PER_HOUR = 5
_signups: dict[str, list[float]] = {}


def signup_allowed(client: str) -> bool:
    """At most a few new stores an hour from one address, to slow down scripted sign-ups."""
    now = time.monotonic()
    with _failures_lock:
        recent = [t for t in _signups.get(client, []) if now - t < 3600]
        if len(recent) >= _SIGNUPS_PER_HOUR:
            _signups[client] = recent
            return False
        _signups[client] = recent + [now]
    return True


class RateLimiter:
    """At most `limit` events per key in a sliding window of `seconds`. In memory: per app process, which is
    enough to blunt scripted abuse; put a proxy limit in front for more."""

    def __init__(self, limit: int, seconds: int):
        self.limit, self.seconds = limit, seconds
        self._events: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> list[float]:
        return [t for t in self._events.get(key, []) if now - t < self.seconds]

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._recent(key, time.monotonic())) >= self.limit

    def hit(self, key: str) -> bool:
        """Count an event; False when the key is over its limit (the event is then not counted)."""
        now = time.monotonic()
        with self._lock:
            recent = self._recent(key, now)
            if len(recent) >= self.limit:
                self._events[key] = recent
                return False
            recent.append(now)
            self._events[key] = recent
            if len(self._events) > 50_000:  # forget idle keys so memory stays bounded
                for stale in [k for k, v in self._events.items() if not v or now - v[-1] >= self.seconds]:
                    del self._events[stale]
            return True

    def clear(self) -> None:
        with self._lock:
            self._events.clear()


# Wrong passwords from one network address, across every store and username (slows down password spraying).
login_failures_by_address = RateLimiter(limit=30, seconds=15 * 60)
# Voice entry calls paid speech services: a generous limit per store stops a stuck client running up the bill.
voice_requests = RateLimiter(limit=40, seconds=60)
# Full data exports are heavy: a few an hour per store.
data_exports = RateLimiter(limit=5, seconds=3600)


def authenticate(db: Session, store_code: str, username: str, password: str) -> User | None:
    with all_stores(db):
        user = db.scalar(select(User).join(Store, Store.id == User.store_id)
                         .where(Store.code == store_code, User.username == username))
    if user is None:
        verify_password(password, _DUMMY_HASH)
        return None
    if not verify_password(password, user.password_hash) or not user.active:
        return None
    return user


def check_store_open(store: Store | None) -> None:
    if store is None or store.status != "active":
        raise HTTPException(status_code=403, detail="This store's account is suspended. Please contact support.")


# ── Sessions ────────────────────────────────────────────────────────────────

def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    db.execute(delete(UserSession).where(UserSession.expires_at < now))
    db.add(UserSession(token_hash=_token_hash(token), user_id=user.id, expires_at=now + SESSION_LIFETIME))
    return token


def end_session(db: Session, token: str) -> None:
    db.execute(delete(UserSession).where(UserSession.token_hash == _token_hash(token)))


def end_user_sessions(db: Session, user_id: int) -> None:
    db.execute(delete(UserSession).where(UserSession.user_id == user_id))


def end_store_sessions(db: Session, store_id: int) -> None:
    """Sign every member of a store out, on every device."""
    with all_stores(db):
        db.execute(delete(UserSession).where(UserSession.user_id.in_(select(User.id).where(User.store_id == store_id))))


def _bearer(authorization: str) -> str:
    scheme, _, token = authorization.partition(" ")
    return token.strip() if scheme.lower() == "bearer" else ""


def current_user(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> User:
    """The signed-in user. From here on the request's queries only see that user's store."""
    token = _bearer(authorization)
    if token:
        with all_stores(db):
            session = db.get(UserSession, _token_hash(token))
            if session and session.expires_at > datetime.now(timezone.utc) and session.user.active:
                check_store_open(db.get(Store, session.user.store_id))
                use_store(db, session.user.store_id)
                return session.user
    raise HTTPException(status_code=401, detail="Please sign in.")


def current_token(authorization: str = Header(default="")) -> str:
    return _bearer(authorization)


ROLE_RANK = {"cashier": 1, "manager": 2, "owner": 3}


def require_role(minimum: str):
    """Dependency: the signed-in user must have at least this role."""
    def check(user: User = Depends(current_user)) -> User:
        if ROLE_RANK[user.role] < ROLE_RANK[minimum]:
            raise HTTPException(status_code=403, detail=f"Only a {minimum} or above can do this.")
        return user
    return check


def is_manager(user: User) -> bool:
    return ROLE_RANK[user.role] >= ROLE_RANK["manager"]


# ── Platform admins ─────────────────────────────────────────────────────────

def authenticate_admin(db: Session, username: str, password: str) -> PlatformAdmin | None:
    admin = db.scalar(select(PlatformAdmin).where(PlatformAdmin.username == username))
    if admin is None:
        verify_password(password, _DUMMY_HASH)
        return None
    if not verify_password(password, admin.password_hash) or not admin.active:
        return None
    return admin


def create_admin_session(db: Session, admin: PlatformAdmin) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    db.execute(delete(AdminSession).where(AdminSession.expires_at < now))
    db.add(AdminSession(token_hash=_token_hash(token), admin_id=admin.id, expires_at=now + ADMIN_SESSION_LIFETIME))
    return token


def end_admin_session(db: Session, token: str) -> None:
    db.execute(delete(AdminSession).where(AdminSession.token_hash == _token_hash(token)))


def current_admin(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> PlatformAdmin:
    """The signed-in platform admin. Their requests see every store. Store sign-ins never get this far:
    their tokens live in another table."""
    token = _bearer(authorization)
    if token:
        session = db.get(AdminSession, _token_hash(token))
        if session and session.expires_at > datetime.now(timezone.utc) and session.admin.active:
            use_all_stores(db)
            return session.admin
    raise HTTPException(status_code=401, detail="Please sign in as an admin.")


# ── Audit logs ──────────────────────────────────────────────────────────────

def audit(db: Session, user: User | None, action: str, **detail) -> None:
    db.add(AuditLog(user_id=user.id if user else None, action=action, detail=json.dumps(detail, default=str, ensure_ascii=False)))


def admin_audit(db: Session, admin: PlatformAdmin | None, action: str, store_id: int | None = None, **detail) -> None:
    db.add(AdminAuditLog(admin_id=admin.id if admin else None, store_id=store_id, action=action,
                         detail=json.dumps(detail, default=str, ensure_ascii=False)))
