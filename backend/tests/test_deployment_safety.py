"""Regression checks for retries and concurrent payment delivery on both database engines."""

import hashlib
import hmac
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import MagicMock

import pytest

from database import _database_url
from services import razorpay, security
from services.mailer import send_email, validate_mail_config
from tests.conftest import auth


def _owner(client, code):
    security._signups.clear()
    response = client.post("/api/auth/signup", json={
        "store_name": code, "store_code": code, "username": "owner",
        "full_name": "Owner", "password": "owner-pass-123",
    })
    assert response.status_code == 201, response.text
    return auth(response.json()["token"])


def _concurrent(first, second):
    barrier = Barrier(2)

    def call(action):
        barrier.wait(timeout=10)
        return action()

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(call, action) for action in (first, second)]
        return [future.result(timeout=30) for future in futures]


def test_bill_retry_does_not_duplicate_stock_or_invoice(client):
    headers = _owner(client, "retry-mart")
    product = client.post("/api/products", headers=headers, json={
        "name": "Flour", "price": 1000, "opening_stock": 10,
    }).json()
    body = {
        "idempotency_key": "sale-retry-1",
        "items": [{"product_id": product["id"], "quantity": 1}],
        "payments": [{"method": "cash", "amount": 1000}],
    }

    def submit():
        return client.post("/api/bills", headers=headers, json=body)

    first, second = _concurrent(submit, submit)
    assert first.status_code == second.status_code == 201, (first.text, second.text)
    assert first.json()["id"] == second.json()["id"]
    assert submit().json()["id"] == first.json()["id"]
    conflict = client.post("/api/bills", headers=headers, json={**body, "customer_name": "Different"})
    assert conflict.status_code == 409
    assert client.get("/api/products", headers=headers).json()["items"][0]["stock"] == 9
    next_bill = client.post("/api/bills", headers=headers, json={**body, "idempotency_key": "sale-retry-2"})
    assert next_bill.status_code == 201
    assert next_bill.json()["number"] == first.json()["number"] + 1


def test_payment_webhook_and_confirmation_race(client, monkeypatch):
    headers = _owner(client, "payment-race")
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_race")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "confirmation-secret")
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", "webhook-secret")
    monkeypatch.setattr(razorpay, "create_order", lambda amount, **kwargs: "order_race")
    plan = next(p for p in client.get("/api/subscription", headers=headers).json()["plans"] if p["code"] == "basic")
    order = client.post("/api/subscription/checkout", headers=headers, json={"plan_id": plan["id"], "billing_period": "monthly"}).json()
    data = {"razorpay_order_id": order["order_id"], "razorpay_payment_id": "pay_race"}
    data["razorpay_signature"] = hmac.new(b"confirmation-secret", b"order_race|pay_race", hashlib.sha256).hexdigest()
    body = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": {
        "id": "pay_race", "order_id": "order_race", "amount": order["amount"],
    }}}}).encode()
    signature = hmac.new(b"webhook-secret", body, hashlib.sha256).hexdigest()

    def confirm():
        return client.post("/api/subscription/confirm", headers=headers, json=data)

    def webhook():
        return client.post("/api/payments/razorpay/webhook", content=body, headers={"X-Razorpay-Signature": signature})

    first, second = _concurrent(confirm, webhook)
    assert first.status_code == second.status_code == 200, (first.text, second.text)
    subscription = client.get("/api/subscription", headers=headers).json()
    assert subscription["days_left"] == 29
    assert len(subscription["payments"]) == 1
    assert confirm().json()["ends_at"] == subscription["ends_at"]
    assert webhook().status_code == 200


def test_production_reset_codes_are_not_logged(monkeypatch, caplog):
    monkeypatch.setenv("K_SERVICE", "quicknote")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    validate_mail_config()
    send_email("owner@example.com", "Password reset", "Your code is 123456")
    assert "123456" not in caplog.text
    assert "owner@example.com" not in caplog.text


def test_gmail_uses_tls_and_authentication(monkeypatch):
    smtp = MagicMock()
    server = smtp.return_value
    monkeypatch.setattr("services.mailer.smtplib.SMTP", smtp)
    for key, value in {
        "K_SERVICE": "quicknote", "SMTP_HOST": "smtp.gmail.com", "SMTP_PORT": "587",
        "SMTP_SECURITY": "starttls", "SMTP_USERNAME": "sender@example.com",
        "SMTP_PASSWORD": "test-only-password", "SMTP_FROM": "QuickNote <sender@example.com>",
    }.items():
        monkeypatch.setenv(key, value)
    validate_mail_config()
    send_email("owner@example.com", "Reset code", "Your code is 123456")
    smtp.assert_called_once_with("smtp.gmail.com", 587, timeout=20)
    assert server.method_calls[0][0] == "starttls"
    server.login.assert_called_once_with("sender@example.com", "test-only-password")
    message = server.send_message.call_args.args[0]
    assert message["To"] == "owner@example.com"
    assert "123456" in message.get_content()


def test_cloud_run_requires_persistent_database(monkeypatch):
    monkeypatch.setenv("K_SERVICE", "quicknote")
    monkeypatch.setenv("DATABASE_URL", "sqlite:////data/quicknote.sqlite3")
    with pytest.raises(RuntimeError, match="PostgreSQL"):
        _database_url()
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@/quicknote?host=/cloudsql/project:region:instance")
    assert _database_url().startswith("postgresql+psycopg://")
