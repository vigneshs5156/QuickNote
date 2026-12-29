"""Open orders: a table orders, eats, orders more from another device, and pays once when it leaves."""

import pytest

from services import security
from tests.conftest import auth

S: dict = {}


@pytest.fixture(autouse=True)
def _no_signup_throttle():
    security._signups.clear()


def login(client, username, password):
    return auth(client.post("/api/auth/login", json={"store_code": "dosa-corner", "username": username, "password": password}).json()["token"])


def test_setup(client):
    r = client.post("/api/auth/signup", json={"store_name": "Dosa Corner", "store_code": "dosa-corner", "full_name": "Mani",
                                               "username": "mani", "password": "mani-pass-1"})
    owner = auth(r.json()["token"])
    client.put("/api/settings", headers=owner, json={"name": "Dosa Corner", "round_to_rupee": False, "cashier_max_discount_percent": 5})
    client.post("/api/users", headers=owner, json={"username": "selvi", "full_name": "Selvi", "role": "cashier", "password": "selvi-pass-1"})
    S["owner"], S["waiter"] = owner, login(client, "selvi", "selvi-pass-1")
    S["dosa"] = client.post("/api/products", headers=owner, json={"name": "Masala Dosa", "price": 6000, "opening_stock": 20}).json()["id"]
    S["tea"] = client.post("/api/products", headers=owner, json={"name": "Tea", "price": 1500, "track_stock": False}).json()["id"]


def test_order_more_from_another_device_then_pay_once(client):
    waiter, counter = S["waiter"], S["owner"]
    created = client.post("/api/open-orders", headers=waiter, json={"label": "Table 3", "items": [{"product_id": S["dosa"], "quantity": 1}]})
    assert created.status_code == 201
    order = created.json()
    assert order["total"] == 6000 and order["version"] == 1 and order["created_by_name"] == "Selvi"

    # The same label can't be open twice, whatever the case.
    assert client.post("/api/open-orders", headers=counter, json={"label": "table 3"}).status_code == 409

    # After eating, they order more. Saved from the counter.
    more = [{"product_id": S["dosa"], "quantity": 2}, {"product_id": S["tea"], "quantity": 2}]
    updated = client.put(f"/api/open-orders/{order['id']}", headers=counter, json={"label": "Table 3", "items": more, "version": 1}).json()
    assert updated["version"] == 2 and updated["total"] == 15000
    assert [(line["name"], line["quantity"]) for line in updated["items"]] == [("Masala Dosa", 2), ("Tea", 2)]

    # The waiter's phone still has version 1: its save is refused rather than wiping the counter's additions.
    stale = client.put(f"/api/open-orders/{order['id']}", headers=waiter, json={"label": "Table 3", "items": [], "version": 1})
    assert stale.status_code == 409

    # Stock hasn't moved: nothing is sold until it is paid.
    assert client.get(f"/api/products?ids={S['dosa']}", headers=counter).json()["items"][0]["stock"] == 20
    assert [o["label"] for o in client.get("/api/open-orders", headers=waiter).json()] == ["Table 3"]

    # Paying with an old version is refused too.
    pay = {"items": more, "payments": [{"method": "cash", "amount": 15000}], "open_order_id": order["id"]}
    assert client.post("/api/bills", headers=counter, json={**pay, "open_order_version": 1}).status_code == 409

    bill = client.post("/api/bills", headers=counter, json={**pay, "open_order_version": 2})
    assert bill.status_code == 201 and bill.json()["total"] == 15000
    assert client.get("/api/open-orders", headers=waiter).json() == []
    assert client.get(f"/api/products?ids={S['dosa']}", headers=counter).json()["items"][0]["stock"] == 18

    # A second device paying the same order gets a clear refusal, not a second bill.
    again = client.post("/api/bills", headers=waiter, json={**pay, "open_order_version": 2})
    assert again.status_code == 409 and "already paid" in again.json()["detail"]


def test_cancel_is_logged(client):
    order = client.post("/api/open-orders", headers=S["waiter"], json={"label": "Ravi", "items": [{"product_id": S["tea"], "quantity": 1}]}).json()
    assert client.delete(f"/api/open-orders/{order['id']}", headers=S["waiter"]).status_code == 204
    assert client.get(f"/api/open-orders/{order['id']}", headers=S["waiter"]).status_code == 404
    entry = next(e for e in client.get("/api/audit", headers=S["owner"]).json() if e["action"] == "order.cancelled")
    assert "Ravi" in entry["detail"] and "1 Tea" in entry["detail"]


def test_orders_belong_to_their_store(client):
    order = client.post("/api/open-orders", headers=S["owner"], json={"label": "Table 9"}).json()
    other = auth(client.post("/api/auth/signup", json={"store_name": "Other Cafe", "store_code": "other-cafe", "full_name": "Arun",
                                                        "username": "arun", "password": "arun-pass-1"}).json()["token"])
    assert client.get("/api/open-orders", headers=other).json() == []
    assert client.get(f"/api/open-orders/{order['id']}", headers=other).status_code == 404
    assert client.put(f"/api/open-orders/{order['id']}", headers=other, json={"label": "x", "version": 1}).status_code == 404


def test_hidden_product_cant_be_ordered(client):
    gone = client.post("/api/products", headers=S["owner"], json={"name": "Old Sweet", "price": 1000, "track_stock": False}).json()["id"]
    client.delete(f"/api/products/{gone}", headers=S["owner"])
    r = client.post("/api/open-orders", headers=S["waiter"], json={"label": "Table 5", "items": [{"product_id": gone, "quantity": 1}]})
    assert r.status_code == 400


def test_orders_are_numbered_each_day_and_the_name_is_optional(client, monkeypatch):
    from datetime import datetime, timezone
    import routers.orders as orders

    class Clock(datetime):
        now_value = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)

        @classmethod
        def now(cls, tz=None):
            return cls.now_value

    monkeypatch.setattr(orders, "datetime", Clock)
    owner = auth(client.post("/api/auth/signup", json={"store_name": "Idli Shop", "store_code": "idli-shop", "full_name": "Kala",
                                                        "username": "kala", "password": "kala-pass-1"}).json()["token"])
    tea = client.post("/api/products", headers=owner, json={"name": "Tea", "price": 1500, "track_stock": False}).json()["id"]
    line = [{"product_id": tea, "quantity": 1}]

    first = client.post("/api/open-orders", headers=owner, json={"items": line, "tz_offset": -330})
    assert first.status_code == 201
    assert (first.json()["number"], first.json()["label"], first.json()["title"]) == (1, "", "Order #1")
    second = client.post("/api/open-orders", headers=owner, json={"label": "Table 3", "items": line, "tz_offset": -330}).json()
    assert (second["number"], second["title"]) == (2, "Order #2 · Table 3")
    # Several unnamed orders can be open at once.
    third = client.post("/api/open-orders", headers=owner, json={"label": "  ", "tz_offset": -330}).json()
    assert third["title"] == "Order #3"

    # Paying an order doesn't free its number for reuse.
    pay = {"items": line, "payments": [{"method": "cash", "amount": 1500}], "open_order_id": first.json()["id"]}
    assert client.post("/api/bills", headers=owner, json=pay).status_code == 201
    assert client.post("/api/open-orders", headers=owner, json={"tz_offset": -330}).json()["number"] == 4

    # Saving an unnamed order keeps it unnamed; giving it a name later works too.
    renamed = client.put(f"/api/open-orders/{third['id']}", headers=owner, json={"label": "Ravi", "items": line, "version": 1}).json()
    assert renamed["title"] == "Order #3 · Ravi" and renamed["number"] == 3

    # 19:00 UTC is past midnight in India: a new day starts again from 1.
    Clock.now_value = datetime(2026, 12, 29, 19, 0, tzinfo=timezone.utc)
    assert client.post("/api/open-orders", headers=owner, json={"tz_offset": -330}).json()["number"] == 1
    assert client.post("/api/open-orders", headers=owner, json={"tz_offset": -330}).json()["number"] == 2
