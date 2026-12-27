"""Khata: bills on credit within a limit, payments collected, refunds to the account, and the drawer shift."""

from datetime import datetime, timezone

import pytest

from services import security
from tests.conftest import auth

S: dict = {}
TODAY = datetime.now(timezone.utc).date().isoformat()


@pytest.fixture(autouse=True)
def _no_signup_throttle():
    security._signups.clear()


def bill(client, headers, payments, phone="9000011111", quantity=1):
    return client.post("/api/bills", headers=headers, json={
        "items": [{"product_id": S["rice"], "quantity": quantity}], "payments": payments, "customer_phone": phone})


def test_setup(client):
    r = client.post("/api/auth/signup", json={"store_name": "Khata Kirana", "store_code": "khata-kirana", "full_name": "Kumar",
                                               "username": "kumar", "password": "kumar-pass-1"})
    owner = auth(r.json()["token"])
    client.put("/api/settings", headers=owner, json={"name": "Khata Kirana", "round_to_rupee": False, "cashier_max_discount_percent": 5})
    client.post("/api/users", headers=owner, json={"username": "selvi", "full_name": "Selvi", "role": "cashier", "password": "selvi-pass-1"})
    cashier = auth(client.post("/api/auth/login", json={"store_code": "khata-kirana", "username": "selvi", "password": "selvi-pass-1"}).json()["token"])
    S.update(owner=owner, cashier=cashier)
    S["rice"] = client.post("/api/products", headers=owner, json={"name": "Rice 5kg", "price": 40000, "opening_stock": 50}).json()["id"]


def test_no_credit_without_a_limit(client):
    r = bill(client, S["cashier"], [{"method": "credit", "amount": 40000}])
    assert r.status_code == 400 and "credit limit" in r.json()["detail"]
    r = client.post("/api/bills", headers=S["cashier"], json={"items": [{"product_id": S["rice"], "quantity": 1}],
                                                             "payments": [{"method": "credit", "amount": 40000}]})
    assert r.status_code == 400 and "phone" in r.json()["detail"]
    # A customer who exists but has no limit can't either.
    bill(client, S["cashier"], [{"method": "cash", "amount": 40000}])
    r = bill(client, S["cashier"], [{"method": "credit", "amount": 40000}])
    assert r.status_code == 400 and "isn't allowed credit" in r.json()["detail"]


def test_bills_on_credit_within_the_limit(client):
    customer = client.get("/api/customers?q=9000011111", headers=S["owner"]).json()[0]
    S["customer"] = customer["id"]
    assert client.patch(f"/api/customers/{customer['id']}", headers=S["cashier"], json={"phone": "9000011111", "credit_limit": 100000}).status_code == 403
    r = client.patch(f"/api/customers/{customer['id']}", headers=S["owner"], json={"phone": "9000011111", "name": "Murugan", "credit_limit": 100000})
    assert r.json()["credit_limit"] == 100000 and r.json()["balance"] == 0

    client.post("/api/shifts/open", headers=S["cashier"], json={"opening_cash": 0})
    # Part cash, part credit.
    r = bill(client, S["cashier"], [{"method": "cash", "amount": 10000}, {"method": "credit", "amount": 30000}])
    assert r.status_code == 201, r.text
    S["credit_bill"] = r.json()
    r = bill(client, S["cashier"], [{"method": "credit", "amount": 80000}], quantity=2)
    assert r.status_code == 400 and "Over Murugan's credit limit" in r.json()["detail"]
    stock = client.get(f"/api/products?ids={S['rice']}", headers=S["owner"]).json()["items"][0]["stock"]
    assert stock == 48  # the refused bill took nothing from stock
    assert bill(client, S["cashier"], [{"method": "credit", "amount": 40000}]).status_code == 201
    assert client.get("/api/customers?q=9000011111", headers=S["cashier"]).json()[0]["balance"] == 70000
    owing = client.get("/api/customers?owing=true", headers=S["owner"]).json()
    assert [c["phone"] for c in owing] == ["9000011111"]


def test_collecting_payments(client):
    cid = S["customer"]
    assert client.post(f"/api/customers/{cid}/payments", headers=S["cashier"], json={"amount": 80000}).status_code == 400
    r = client.post(f"/api/customers/{cid}/payments", headers=S["cashier"], json={"amount": 25000, "method": "cash", "note": "Part payment"})
    assert r.status_code == 200 and r.json()["balance"] == 45000
    client.post(f"/api/customers/{cid}/payments", headers=S["cashier"], json={"amount": 5000, "method": "upi"})
    shift = client.get("/api/shifts/current", headers=S["cashier"]).json()
    assert shift["cash_collections"] == 25000 and shift["expected_cash"] == 10000 + 25000  # cash part of the credit bill + cash collected (the earlier bill was before the shift)

    ledger = client.get(f"/api/customers/{cid}/ledger", headers=S["owner"]).json()
    assert [(e["kind"], e["amount"], e["balance_after"]) for e in ledger] == [
        ("payment", -5000, 40000), ("payment", -25000, 45000), ("sale", 40000, 70000), ("sale", 30000, 30000)]
    assert ledger[-1]["bill_number"] == S["credit_bill"]["number"]
    assert client.get(f"/api/customers/{cid}/ledger", headers=S["cashier"]).status_code == 403


def test_refund_to_khata_and_reports(client):
    item = S["credit_bill"]["items"][0]
    r = client.post(f"/api/bills/{S['credit_bill']['id']}/returns", headers=S["owner"], json={
        "items": [{"bill_item_id": item["id"], "quantity": 1}], "reason": "Bad rice", "refund_method": "credit"})
    assert r.status_code == 201, r.text
    assert client.get("/api/customers?q=9000011111", headers=S["owner"]).json()[0]["balance"] == 40000 - 40000
    report = client.get(f"/api/reports/summary?start={TODAY}&end={TODAY}&tz_offset=0", headers=S["owner"]).json()
    payments = {p["name"]: p["revenue"] for p in report["payments"]}
    assert payments["credit"] == 30000 + 40000 - 40000 and payments["cash"] == 40000 + 10000
