"""Plans, trials, limits and payments (Razorpay is replaced by a stand-in; signatures are real HMACs)."""

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from database import SessionLocal
from services import razorpay, security
from services.security import hash_password
from tables import PlatformAdmin, Store
from tenancy import all_stores
from tests.conftest import auth

S: dict = {}
KEY_SECRET, WEBHOOK_SECRET = "test-key-secret", "test-webhook-secret"


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    security._signups.clear()
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_123")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", KEY_SECRET)
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", WEBHOOK_SECRET)
    orders = iter(range(1, 1000))
    monkeypatch.setattr(razorpay, "create_order", lambda amount, receipt, notes: f"order_test_{next(orders)}_{amount}")


def sign(order_id, payment_id):
    return hmac.new(KEY_SECRET.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()


def move_store(code, **fields):
    with SessionLocal() as db, all_stores(db):
        store = db.scalar(select(Store).where(Store.code == code))
        for key, value in fields.items():
            setattr(store, key, value)
        db.commit()


def days_until(value):
    return (datetime.fromisoformat(value) - datetime.now(timezone.utc)).total_seconds() / 86400


def pay(client, owner, plan_id, period="monthly"):
    order = client.post("/api/subscription/checkout", headers=owner, json={"plan_id": plan_id, "billing_period": period}).json()
    payment_id = f"pay_{order['order_id']}"
    r = client.post("/api/subscription/confirm", headers=owner, json={
        "razorpay_order_id": order["order_id"], "razorpay_payment_id": payment_id, "razorpay_signature": sign(order["order_id"], payment_id)})
    assert r.status_code == 200, r.text
    return r.json()


def test_new_store_starts_on_a_trial_of_pro(client):
    r = client.post("/api/auth/signup", json={"store_name": "Siva Bakery", "store_code": "siva-bakery", "full_name": "Siva",
                                              "username": "siva", "password": "owner-pass-1"})
    S["owner"] = auth(r.json()["token"])
    sub = client.get("/api/subscription", headers=S["owner"]).json()
    assert (sub["plan"]["code"], sub["state"], sub["days_left"]) == ("pro", "trial", 13)
    assert [p["code"] for p in sub["plans"]] == ["free", "basic", "pro"]
    assert sub["usage"] == {"users": 1, "products": 0} and sub["online_payments"] is True
    S["plans"] = {p["code"]: p for p in sub["plans"]}
    r = client.post("/api/users", headers=S["owner"], json={"username": "cashier", "full_name": "C", "role": "cashier", "password": "cashier-pass"})
    assert r.status_code == 201
    S["cashier_id"] = r.json()["id"]
    cashier = client.post("/api/auth/login", json={"store_code": "siva-bakery", "username": "cashier", "password": "cashier-pass"}).json()["token"]
    assert client.get("/api/subscription", headers=auth(cashier)).status_code == 403


def test_after_the_trial_the_store_is_on_free_and_limited(client):
    owner = S["owner"]
    move_store("siva-bakery", trial_ends_at=datetime.now(timezone.utc) - timedelta(minutes=1))
    sub = client.get("/api/subscription", headers=owner).json()
    assert (sub["plan"]["code"], sub["state"], sub["ends_at"]) == ("free", "free", None)
    # Existing staff keep working, but Free allows one account, so no new ones.
    r = client.post("/api/users", headers=owner, json={"username": "helper", "full_name": "H", "role": "cashier", "password": "helper-pass-1"})
    assert r.status_code == 402 and "Free plan allows 1 staff account" in r.json()["detail"]
    r = client.post("/api/transcribe", headers=owner, files={"file": ("a.webm", b"123", "audio/webm")})
    assert r.status_code == 402 and "Voice entry" in r.json()["detail"]
    # Billing never stops on Free.
    product = client.post("/api/products", headers=owner, json={"name": "Bun", "price": 1000, "track_stock": False}).json()
    assert client.post("/api/bills", headers=owner, json={"items": [{"product_id": product["id"], "quantity": 1}],
                                                          "payments": [{"method": "cash", "amount": 1000}]}).status_code == 201


def test_product_limit(client):
    admin = S.setdefault("admin", _admin(client))
    free = S["plans"]["free"]
    limited = {**{k: free[k] for k in ("name", "description", "monthly_price", "yearly_price", "max_users", "voice_entry", "offered", "sort_order")}, "max_products": 2}
    assert client.put(f"/api/admin/plans/{free['id']}", headers=admin, json=limited).status_code == 200
    owner = S["owner"]
    assert client.post("/api/products", headers=owner, json={"name": "Cake", "price": 5000}).status_code == 201
    r = client.post("/api/products", headers=owner, json={"name": "Puff", "price": 2000})
    assert r.status_code == 402 and "2 products" in r.json()["detail"]
    csv_text = "name,price\nPuff,20\nRusk,30\n"
    result = client.post("/api/products/import", headers={**owner, "Content-Type": "text/csv"}, content=csv_text.encode()).json()
    assert result["created"] == 0 and len(result["errors"]) == 2
    assert client.put(f"/api/admin/plans/{free['id']}", headers=admin, json={**limited, "max_products": 100}).status_code == 200
    assert client.put(f"/api/admin/plans/{free['id']}", headers=admin, json={**limited, "monthly_price": 100}).status_code == 400


def _admin(client):
    with SessionLocal() as db:
        db.add(PlatformAdmin(username="billing", full_name="Billing Desk", password_hash=hash_password("admin-pass-123")))
        db.commit()
    return auth(client.post("/api/admin/login", json={"username": "billing", "password": "admin-pass-123"}).json()["token"])


def test_paying_online(client):
    owner, basic = S["owner"], S["plans"]["basic"]
    assert client.post("/api/subscription/checkout", headers=owner, json={"plan_id": S["plans"]["free"]["id"], "billing_period": "monthly"}).status_code == 400
    order = client.post("/api/subscription/checkout", headers=owner, json={"plan_id": basic["id"], "billing_period": "monthly"}).json()
    assert (order["amount"], order["key_id"], order["description"]) == (29900, "rzp_test_123", "QuickNote Basic, 1 month")
    bad = {"razorpay_order_id": order["order_id"], "razorpay_payment_id": "pay_1", "razorpay_signature": "forged"}
    assert client.post("/api/subscription/confirm", headers=owner, json=bad).status_code == 400
    assert client.get("/api/subscription", headers=owner).json()["state"] == "free"

    good = {**bad, "razorpay_signature": sign(order["order_id"], "pay_1")}
    sub = client.post("/api/subscription/confirm", headers=owner, json=good).json()
    assert (sub["plan"]["code"], sub["state"], sub["billing_period"]) == ("basic", "paid", "monthly")
    assert 29.9 < days_until(sub["ends_at"]) <= 30
    assert [(p["amount"], p["method"], p["reference"]) for p in sub["payments"]] == [(29900, "online", "pay_1")]
    again = client.post("/api/subscription/confirm", headers=owner, json=good).json()  # confirming twice changes nothing
    assert again["ends_at"] == sub["ends_at"] and len(again["payments"]) == 1

    sub = pay(client, owner, basic["id"])  # paying again adds a month to the end
    assert 59.9 < days_until(sub["ends_at"]) <= 60


def test_switching_plans_carries_unused_days_over(client):
    owner, pro = S["owner"], S["plans"]["pro"]
    sub = pay(client, owner, pro["id"], "monthly")
    # About 60 days of Basic (₹299/30 days) left are worth about 30 days of Pro (₹599/30 days), plus the 30 paid for.
    assert sub["plan"]["code"] == "pro" and 59.5 < days_until(sub["ends_at"]) < 60.5


def test_other_stores_cannot_confirm_or_see_these_payments(client):
    r = client.post("/api/auth/signup", json={"store_name": "Other", "store_code": "other-shop", "full_name": "O",
                                              "username": "o-owner", "password": "owner-pass-1"})
    other = auth(r.json()["token"])
    order = client.post("/api/subscription/checkout", headers=S["owner"], json={"plan_id": S["plans"]["basic"]["id"], "billing_period": "yearly"}).json()
    assert order["amount"] == 299000
    confirm = {"razorpay_order_id": order["order_id"], "razorpay_payment_id": "pay_x", "razorpay_signature": sign(order["order_id"], "pay_x")}
    assert client.post("/api/subscription/confirm", headers=other, json=confirm).status_code == 404
    assert client.get("/api/subscription", headers=other).json()["payments"] == []
    S["open_order"] = order


def test_webhook_confirms_payments_the_browser_missed(client):
    order = S["open_order"]

    def hook(amount, signature=None):
        body = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": {"id": "pay_hook", "order_id": order["order_id"], "amount": amount}}}}).encode()
        sig = signature or hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
        return client.post("/api/payments/razorpay/webhook", content=body, headers={"X-Razorpay-Signature": sig, "Content-Type": "application/json"})

    assert hook(299000, signature="forged").status_code == 400
    assert hook(100).json() == {"status": "amount mismatch"}
    assert hook(299000).json() == {"status": "ok"}
    sub = client.get("/api/subscription", headers=S["owner"]).json()
    assert (sub["plan"]["code"], sub["billing_period"]) == ("basic", "yearly")
    assert sub["payments"][0]["reference"] == "pay_hook"
    assert hook(299000).json() == {"status": "ok"}  # Razorpay retries; nothing changes twice
    assert len(client.get("/api/subscription", headers=S["owner"]).json()["payments"]) == 4


def test_grace_period_then_free(client):
    move_store("siva-bakery", paid_until=datetime.now(timezone.utc) - timedelta(days=2))
    sub = client.get("/api/subscription", headers=S["owner"]).json()
    assert (sub["state"], sub["plan"]["code"], sub["days_left"]) == ("grace", "basic", 2)
    move_store("siva-bakery", paid_until=datetime.now(timezone.utc) - timedelta(days=6))
    assert client.get("/api/subscription", headers=S["owner"]).json()["state"] == "free"


def test_admin_records_payments_and_sets_plans(client):
    admin = S["admin"]
    store_id = next(s["id"] for s in client.get("/api/admin/stores?q=siva", headers=admin).json()["stores"])
    r = client.post(f"/api/admin/stores/{store_id}/payments", headers=admin, json={
        "plan_id": S["plans"]["basic"]["id"], "billing_period": "monthly", "amount": 29900, "method": "cash", "reference": "Receipt 14"})
    assert r.status_code == 201, r.text
    detail = r.json()
    assert (detail["plan_name"], detail["plan_state"]) == ("Basic", "paid")
    assert detail["payments"][0]["recorded_by"] == "Billing Desk" and detail["payments"][0]["method"] == "cash"

    r = client.put(f"/api/admin/stores/{store_id}/plan", headers=admin, json={"plan_id": S["plans"]["pro"]["id"], "active_until": "2020-01-01", "reason": "Festival offer"})
    assert r.status_code == 400
    until = (datetime.now(timezone.utc) + timedelta(days=90)).date().isoformat()
    r = client.put(f"/api/admin/stores/{store_id}/plan", headers=admin, json={"plan_id": S["plans"]["pro"]["id"], "active_until": until, "reason": "Festival offer"})
    assert (r.json()["plan_name"], r.json()["plan_state"]) == ("Pro", "paid")
    assert r.json()["paid_until"].endswith(("18:30:00Z", "18:30:00+00:00"))  # end of that day in India

    log = [e["action"] for e in client.get("/api/audit", headers=S["owner"]).json()]
    assert log[:2] == ["support.plan_set", "subscription.paid"]
    overview = client.get("/api/admin/overview", headers=admin).json()
    assert overview["paying"] >= 1 and overview["monthly_revenue"] >= 59900
    payments = client.get("/api/admin/payments", headers=admin).json()
    assert payments[0]["store_code"] == "siva-bakery" and payments[0]["method"] == "cash"
    plans = {p["code"]: p["stores"] for p in client.get("/api/admin/plans", headers=admin).json()}
    assert plans["pro"] >= 1


def test_without_razorpay_keys_online_payment_is_off(client, monkeypatch):
    monkeypatch.delenv("RAZORPAY_KEY_ID")
    assert client.get("/api/subscription", headers=S["owner"]).json()["online_payments"] is False
    r = client.post("/api/subscription/checkout", headers=S["owner"], json={"plan_id": S["plans"]["basic"]["id"], "billing_period": "monthly"})
    assert r.status_code == 503 and "contact support" in r.json()["detail"]
