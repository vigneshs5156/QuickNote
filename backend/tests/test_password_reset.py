"""Forgotten passwords: owners and platform admins get a 6-digit code by email and choose a new password."""

import re

import pytest

import routers.admin
import routers.auth
from database import SessionLocal
from services import security
from services.security import hash_password
from tables import PasswordReset, PlatformAdmin
from tests.conftest import auth

S: dict = {}
SENT = "If that account has a recovery email"


@pytest.fixture(autouse=True)
def outbox(monkeypatch):
    """Capture emails instead of sending them."""
    security._signups.clear()
    sent: list[dict] = []
    capture = lambda to, subject, body: sent.append({"to": to, "subject": subject, "body": body})  # noqa: E731
    monkeypatch.setattr(routers.auth, "send_email", capture)
    monkeypatch.setattr(routers.admin, "send_email", capture)
    return sent


def code_in(mail: dict) -> str:
    return re.search(r"\b(\d{6})\b", mail["body"]).group(1)


def forgot(client, username="rani", store_code="reset-mart"):
    return client.post("/api/auth/forgot", json={"store_code": store_code, "username": username})


def reset(client, code, password="brand-new-pass", username="rani"):
    return client.post("/api/auth/reset", json={"store_code": "reset-mart", "username": username, "code": code,
                                                "new_password": password})


def login(client, password, username="rani"):
    return client.post("/api/auth/login", json={"store_code": "reset-mart", "username": username, "password": password})


def test_setup(client):
    r = client.post("/api/auth/signup", json={"store_name": "Reset Mart", "store_code": "reset-mart", "full_name": "Rani",
                                               "username": "rani", "password": "rani-pass-1", "email": " Rani@Example.com "})
    assert r.status_code == 201 and r.json()["user"]["email"] == "rani@example.com"
    S["owner"] = auth(r.json()["token"])
    client.post("/api/users", headers=S["owner"], json={"username": "babu", "full_name": "Babu", "role": "manager",
                                                       "password": "babu-pass-1"})
    assert client.get("/api/setup-progress", headers=S["owner"]).json()["recovery_email"] is True
    bad = client.post("/api/auth/signup", json={"store_name": "X", "store_code": "x-mart", "full_name": "X",
                                                 "username": "xx1", "password": "x-pass-123", "email": "not-an-email"})
    assert bad.status_code == 422


def test_same_answer_for_every_account(client, outbox):
    for username, store in [("nobody", "reset-mart"), ("rani", "no-such-store"), ("babu", "reset-mart")]:
        r = forgot(client, username, store)
        assert r.status_code == 202 and r.json()["detail"].startswith(SENT)
    assert outbox == []  # nobody, a wrong store, and a manager (managers ask their owner) get nothing


def test_owner_resets_with_the_code(client, outbox):
    other_device = auth(login(client, "rani-pass-1").json()["token"])
    assert forgot(client).status_code == 202
    assert len(outbox) == 1 and outbox[0]["to"] == "rani@example.com"
    code = code_in(outbox[0])
    assert reset(client, code, password="short").status_code == 422
    assert reset(client, code).status_code == 204
    assert login(client, "rani-pass-1").status_code == 401
    assert login(client, "brand-new-pass").status_code == 200
    assert client.get("/api/auth/me", headers=other_device).status_code == 401  # signed out everywhere
    assert reset(client, code, password="another-pass-1").status_code == 400  # a code works once
    S["owner"] = auth(login(client, "brand-new-pass").json()["token"])
    log = client.get("/api/audit", headers=S["owner"]).json()
    assert any(entry["action"] == "user.password_reset_by_email" for entry in log)


def test_wrong_codes_run_out(client, outbox):
    forgot(client)
    code = code_in(outbox[-1])
    wrong = f"{(int(code) + 1) % 1_000_000:06d}"
    for left in (4, 3, 2, 1):
        r = reset(client, wrong)
        assert r.status_code == 400 and f"{left} tr" in r.json()["detail"]
    assert "expired" in reset(client, wrong).json()["detail"]
    assert reset(client, code).status_code == 400  # even the right code is dead after 5 wrong tries


def test_a_new_code_replaces_the_old_one(client, outbox):
    forgot(client)
    forgot(client)
    first, second = code_in(outbox[-2]), code_in(outbox[-1])
    if first != second:
        assert reset(client, first).status_code == 400
    assert reset(client, second, password="third-pass-1").status_code == 204


def test_expired_code(client, outbox):
    forgot(client)
    with SessionLocal() as db:
        for row in db.query(PasswordReset):
            row.expires_at = row.created_at
        db.commit()
    assert reset(client, code_in(outbox[-1])).status_code == 400


def test_codes_per_account_are_limited(client, outbox):
    for _ in range(5):
        assert forgot(client).status_code == 202
    assert len(outbox) == 3


def test_reset_clears_the_lockout(client, outbox):
    for _ in range(6):
        login(client, "wrong-password")
    assert login(client, "third-pass-1").status_code == 429
    forgot(client)
    assert reset(client, code_in(outbox[-1]), password="fourth-pass-1").status_code == 204
    assert login(client, "fourth-pass-1").status_code == 200


def test_owner_sets_recovery_email(client):
    owner = auth(login(client, "fourth-pass-1").json()["token"])
    r = client.put("/api/auth/email", headers=owner, json={"email": "new@example.com", "password": "wrong"})
    assert r.status_code == 400
    r = client.put("/api/auth/email", headers=owner, json={"email": "new@example.com", "password": "fourth-pass-1"})
    assert r.status_code == 200 and r.json()["email"] == "new@example.com"
    assert client.get("/api/auth/me", headers=owner).json()["email"] == "new@example.com"
    manager = auth(login(client, "babu-pass-1", "babu").json()["token"])
    assert client.put("/api/auth/email", headers=manager, json={"email": "b@example.com", "password": "babu-pass-1"}).status_code == 403
    r = client.put("/api/auth/email", headers=owner, json={"email": "", "password": "fourth-pass-1"})
    assert r.json()["email"] == ""
    assert client.get("/api/setup-progress", headers=owner).json()["recovery_email"] is False


def test_requests_per_address_are_limited(client):
    for _ in range(10):
        forgot(client, "someone")
    assert forgot(client, "someone").status_code == 429


def test_admin_reset(client, outbox):
    with SessionLocal() as db:
        db.add(PlatformAdmin(username="priya", full_name="Priya", email="priya@example.com",
                             password_hash=hash_password("priya-old-password")))
        db.commit()
    token = client.post("/api/admin/login", json={"username": "priya", "password": "priya-old-password"}).json()["token"]
    assert client.get("/api/admin/me", headers=auth(token)).json()["email"] == "priya@example.com"
    assert client.post("/api/admin/forgot", json={"username": "nobody"}).status_code == 202
    assert outbox == []
    assert client.post("/api/admin/forgot", json={"username": "priya"}).status_code == 202
    code = code_in(outbox[-1])
    assert outbox[-1]["to"] == "priya@example.com"
    # Admin passwords need at least 12 characters.
    assert client.post("/api/admin/reset", json={"username": "priya", "code": code, "new_password": "short-pass"}).status_code == 422
    assert client.post("/api/admin/reset", json={"username": "priya", "code": code,
                                                  "new_password": "priya-new-password"}).status_code == 204
    assert client.get("/api/admin/me", headers=auth(token)).status_code == 401
    assert client.post("/api/admin/login", json={"username": "priya", "password": "priya-new-password"}).status_code == 200
