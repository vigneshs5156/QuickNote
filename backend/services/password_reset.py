"""Resetting a forgotten password with a 6-digit code sent to the account's recovery email.

- Only store owners and platform admins can do this; managers and cashiers ask their owner, as before.
- Asking for a code always gets the same answer, whether or not the account exists or has an email, so the form
  can't be used to find out who has an account. The email is sent after the response, so timing doesn't tell either.
- A code lasts 10 minutes and allows 5 wrong tries. Asking again replaces the old code. An account gets at most
  3 codes per 15 minutes and a network address at most 10 an hour, so a mailbox can't be flooded.
- A successful reset signs the account out everywhere and clears any sign-in lockout.
"""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from services.security import RateLimiter
from tables import PasswordReset

CODE_LIFETIME = timedelta(minutes=10)
MAX_ATTEMPTS = 5

codes_per_account = RateLimiter(limit=3, seconds=15 * 60)
codes_per_address = RateLimiter(limit=10, seconds=3600)
resets_per_address = RateLimiter(limit=30, seconds=3600)  # tries at typing a code, across accounts

SENT = "If that account has a recovery email, a 6-digit code is on its way. It works for 10 minutes."
BAD_CODE = "That code is wrong or has expired. Ask for a new one."


def _hash(kind: str, account_id: int, code: str) -> str:
    return hashlib.sha256(f"{kind}:{account_id}:{code}".encode()).hexdigest()


def new_code(db: Session, kind: str, account_id: int) -> str:
    """Make a fresh code for the account, replacing any earlier one. The caller commits and emails it."""
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.execute(delete(PasswordReset).where(PasswordReset.account_kind == kind, PasswordReset.account_id == account_id))
    db.add(PasswordReset(account_kind=kind, account_id=account_id, code_hash=_hash(kind, account_id, code),
                         expires_at=datetime.now(timezone.utc) + CODE_LIFETIME))
    return code


def check_code(db: Session, kind: str, account_id: int | None, code: str) -> None:
    """Raise 400 unless the code is the account's current one. A wrong code counts as a try and is committed."""
    reset = None
    if account_id is not None:
        reset = db.scalar(select(PasswordReset).where(PasswordReset.account_kind == kind,
                                                      PasswordReset.account_id == account_id))
    if reset is None or reset.expires_at <= datetime.now(timezone.utc) or reset.attempts >= MAX_ATTEMPTS:
        raise HTTPException(status_code=400, detail=BAD_CODE)
    if not hmac.compare_digest(reset.code_hash, _hash(kind, account_id, code.strip())):
        reset.attempts += 1
        left = MAX_ATTEMPTS - reset.attempts
        db.commit()
        raise HTTPException(status_code=400, detail=f"Wrong code. {left} {'try' if left == 1 else 'tries'} left." if left
                            else BAD_CODE)
    db.delete(reset)


def email_body(name: str, code: str, where: str) -> str:
    return (f"Hello {name},\n\n"
            f"Your QuickNote password reset code is {code}\n\n"
            f"Type it on the {where} sign-in page within 10 minutes to choose a new password.\n\n"
            "If you didn't ask for this, ignore this email: your password stays the same.\n")

