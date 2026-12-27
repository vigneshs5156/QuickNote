"""Razorpay, for stores paying online by UPI, card or net banking.

Set RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET (Dashboard → Account & Settings → API keys; test keys start with
rzp_test_). Set RAZORPAY_WEBHOOK_SECRET and point a webhook for payment.captured and order.paid at
https://<your site>/api/payments/razorpay/webhook, so a payment counts even if the browser closes first.
Without the keys, online payment is switched off and admins record payments by hand.
"""

import hashlib
import hmac
import os

import httpx

API = "https://api.razorpay.com/v1"


class PaymentProviderError(RuntimeError):
    pass


def key_id() -> str:
    return os.getenv("RAZORPAY_KEY_ID", "").strip()


def _secret() -> str:
    return os.getenv("RAZORPAY_KEY_SECRET", "").strip()


def configured() -> bool:
    return bool(key_id() and _secret())


def create_order(amount: int, receipt: str, notes: dict) -> str:
    """Start a payment for `amount` paise. Returns Razorpay's order id."""
    try:
        response = httpx.post(f"{API}/orders", auth=(key_id(), _secret()), timeout=15,
                              json={"amount": amount, "currency": "INR", "receipt": receipt[:40], "notes": notes})
    except httpx.HTTPError as error:
        raise PaymentProviderError("Could not reach Razorpay.") from error
    if response.status_code >= 400:
        raise PaymentProviderError(f"Razorpay refused the order ({response.status_code}): {response.text[:200]}")
    return response.json()["id"]


def _sign(secret: str, message: bytes) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def payment_signature_valid(order_id: str, payment_id: str, signature: str) -> bool:
    """The checkout hands back a signature; only Razorpay and we know the secret it is made with."""
    return bool(_secret()) and hmac.compare_digest(_sign(_secret(), f"{order_id}|{payment_id}".encode()), signature or "")


def webhook_signature_valid(body: bytes, signature: str) -> bool:
    secret = os.getenv("RAZORPAY_WEBHOOK_SECRET", "").strip()
    return bool(secret) and hmac.compare_digest(_sign(secret, body), signature or "")
