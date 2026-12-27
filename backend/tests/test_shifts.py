"""Cash drawer shifts: expected cash from bills and cash refunds, and the difference at close."""

from datetime import datetime, timezone

import pytest

from services import security
from tests.conftest import auth

S: dict = {}
TODAY = datetime.now(timezone.utc).date().isoformat()


@pytest.fixture(autouse=True)
def _no_signup_throttle():
    security._signups.clear()


def login(client, username, password):
    return auth(client.post("/api/auth/login", json={"store_code": "drawer-shop", "username": username, "password": password}).json()["token"])


def test_setup(client):
    r = client.post("/api/auth/signup", json={"store_name": "Drawer Shop", "store_code": "drawer-shop", "full_name": "Devi",
                                               "username": "devi", "password": "devi-pass-1"})
    owner = auth(r.json()["token"])
    client.put("/api/settings", headers=owner, json={"name": "Drawer Shop", "round_to_rupee": False, "cashier_max_discount_percent": 5})
    client.post("/api/users", headers=owner, json={"username": "kavi", "full_name": "Kavi", "role": "cashier", "password": "kavi-pass-1"})
    S["owner"], S["cashier"] = owner, login(client, "kavi", "kavi-pass-1")
    S["soap"] = client.post("/api/products", headers=owner, json={"name": "Soap", "price": 4000, "opening_stock": 50}).json()["id"]


def test_open_bill_and_close_with_a_shortfall(client):
    cashier = S["cashier"]
    assert client.get("/api/shifts/current", headers=cashier).json() is None
    shift = client.post("/api/shifts/open", headers=cashier, json={"opening_cash": 100000}).json()
    assert shift["expected_cash"] == 100000 and shift["bills"] == 0
    assert client.post("/api/shifts/open", headers=cashier, json={"opening_cash": 0}).status_code == 409

    item = [{"product_id": S["soap"], "quantity": 2}]  # ₹80
    client.post("/api/bills", headers=cashier, json={"items": item, "payments": [{"method": "cash", "amount": 8000}], "cash_tendered": 10000})
    client.post("/api/bills", headers=cashier, json={"items": item, "payments": [{"method": "upi", "amount": 8000}]})
    client.post("/api/bills", headers=cashier, json={"items": item, "payments": [{"method": "cash", "amount": 3000}, {"method": "card", "amount": 5000}]})
    client.post("/api/bills", headers=S["owner"], json={"items": item, "payments": [{"method": "cash", "amount": 8000}]})  # someone else's

    current = client.get("/api/shifts/current", headers=cashier).json()
    assert (current["cash_sales"], current["upi_sales"], current["card_sales"], current["bills"]) == (11000, 8000, 5000, 3)
    assert current["expected_cash"] == 100000 + 11000

    closed = client.post(f"/api/shifts/{shift['id']}/close", headers=cashier, json={"counted_cash": 110500, "note": "₹5 short"}).json()
    assert closed["difference"] == -500 and closed["closed_by_name"] == "Kavi" and closed["counted_cash"] == 110500
    assert client.post(f"/api/shifts/{shift['id']}/close", headers=cashier, json={"counted_cash": 1}).status_code == 409
    S["shift"] = shift["id"]


def test_managers_see_all_shifts(client):
    assert client.get(f"/api/shifts?start={TODAY}&end={TODAY}", headers=S["cashier"]).status_code == 403
    shifts = client.get(f"/api/shifts?start={TODAY}&end={TODAY}", headers=S["owner"]).json()
    assert [s["id"] for s in shifts] == [S["shift"]] and shifts[0]["difference"] == -500
    actions = [e["action"] for e in client.get("/api/audit", headers=S["owner"]).json()]
    assert "shift.closed" in actions and "shift.opened" in actions


def test_cashiers_cannot_close_others_shifts(client):
    owner_shift = client.post("/api/shifts/open", headers=S["owner"], json={"opening_cash": 0}).json()
    assert client.post(f"/api/shifts/{owner_shift['id']}/close", headers=S["cashier"], json={"counted_cash": 0}).status_code == 404
    assert client.post(f"/api/shifts/{owner_shift['id']}/close", headers=S["owner"], json={"counted_cash": 0}).status_code == 200


def test_setup_progress(client):
    progress = client.get("/api/setup-progress", headers=S["owner"]).json()
    assert progress == {"store_details": False, "gstin": False, "products": 1, "hsn_missing": 1, "staff": 1, "bills": 4,
                        "recovery_email": False}
    assert client.get("/api/setup-progress", headers=S["cashier"]).status_code == 403
