"""Many stores in one database: each store sees and changes only its own data."""

from datetime import datetime, timezone

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import select

from database import Base, SessionLocal, engine
from services import security
from tables import Product, Store
from tenancy import MissingStore, all_stores, use_store
from tests.conftest import auth

TODAY = datetime.now(timezone.utc).date().isoformat()
S: dict = {}


@pytest.fixture(autouse=True)
def _no_signup_throttle():
    security._signups.clear()


def open_store(client, code: str, name: str) -> dict:
    r = client.post("/api/auth/signup", json={"store_name": name, "store_code": code, "full_name": f"{name} Owner",
                                              "username": "owner", "password": "owner-pass-1"})
    assert r.status_code == 201, r.text
    return auth(r.json()["token"])


def test_two_stores_start_empty_and_apart(client):
    S["tex"] = open_store(client, "kumar-tex", "Kumar Textiles")
    S["tea"] = open_store(client, "raju-tea", "Raju Tea Stall")
    for store in (S["tex"], S["tea"]):
        assert client.get("/api/products", headers=store).json()["items"] == []
        assert client.get("/api/categories", headers=store).json() == []
        assert client.get("/api/customers", headers=store).json() == []
        assert [u["username"] for u in client.get("/api/users", headers=store).json()] == ["owner"]
        assert client.get(f"/api/bills?start={TODAY}&end={TODAY}", headers=store).json()["bills"] == []
        assert client.get(f"/api/reports/summary?start={TODAY}&end={TODAY}", headers=store).json()["kpis"]["bills"] == 0
        assert {e["action"] for e in client.get("/api/audit", headers=store).json()} == {"store.created"}
    assert client.get("/api/settings", headers=S["tex"]).json()["name"] == "Kumar Textiles"


def test_same_names_barcodes_usernames_and_phones_in_each_store(client):
    for store in (S["tex"], S["tea"]):
        category = client.post("/api/categories", headers=store, json={"name": "General"})
        assert category.status_code == 201, category.text
        r = client.post("/api/products", headers=store, json={
            "name": "Tea", "barcode": "1111", "price": 1000, "cost": 600, "category_id": category.json()["id"], "opening_stock": 10})
        assert r.status_code == 201, r.text
        S.setdefault("product", {})[id(store)] = r.json()["id"]
        r = client.post("/api/users", headers=store, json={"username": "cashier", "full_name": "C", "role": "cashier", "password": "cashier-pass"})
        assert r.status_code == 201, r.text
        assert client.post("/api/customers", headers=store, json={"phone": "9000000009"}).status_code == 201
    login = {"store_code": "kumar-tex", "username": "cashier", "password": "cashier-pass"}
    assert client.post("/api/auth/login", json=login).status_code == 200
    assert client.post("/api/auth/login", json={**login, "store_code": "raju-tea"}).status_code == 200


def test_bill_numbers_count_per_store(client):
    for store, expected in ((S["tea"], [1, 2]), (S["tex"], [1])):
        for number in expected:
            r = client.post("/api/bills", headers=store, json={
                "items": [{"product_id": S["product"][id(store)], "quantity": 1}], "payments": [{"method": "cash", "amount": 1000}],
                "customer_phone": "9000000009"})
            assert r.status_code == 201, r.text
            assert r.json()["number"] == number
            S.setdefault("bill", {})[id(store)] = r.json()["id"]
    report = client.get(f"/api/reports/summary?start={TODAY}&end={TODAY}", headers=S["tex"]).json()
    assert (report["kpis"]["bills"], report["kpis"]["revenue"]) == (1, 1000)
    customers = client.get("/api/customers", headers=S["tea"]).json()
    assert [(c["visits"], c["total_spent"]) for c in customers] == [(2, 2000)]


def test_one_store_cannot_reach_another_stores_rows(client):
    tex, tea = S["tex"], S["tea"]
    tea_product, tea_bill = S["product"][id(tea)], S["bill"][id(tea)]
    tea_category = client.get("/api/categories", headers=tea).json()[0]["id"]
    tea_customer = client.get("/api/customers", headers=tea).json()[0]["id"]
    tea_cashier = next(u["id"] for u in client.get("/api/users", headers=tea).json() if u["username"] == "cashier")
    product = {"name": "Stolen", "price": 1}

    assert client.get(f"/api/bills/{tea_bill}", headers=tex).status_code == 404
    assert client.get(f"/api/products?ids={tea_product}", headers=tex).json()["items"] == []
    assert client.put(f"/api/products/{tea_product}", headers=tex, json=product).status_code == 404
    assert client.post("/api/inventory/adjust", headers=tex, json={"product_id": tea_product, "reason": "received", "quantity": 5}).status_code == 404
    assert client.put(f"/api/products/{tea_product}/image", headers={**tex, "Content-Type": "image/jpeg"}, content=b"\xff\xd8\xff0").status_code == 404
    assert client.get(f"/api/inventory/movements?product_id={tea_product}", headers=tex).json() == []
    assert client.patch(f"/api/categories/{tea_category}", headers=tex, json={"name": "Mine"}).status_code == 404
    assert client.patch(f"/api/customers/{tea_customer}", headers=tex, json={"phone": "9111111111"}).status_code == 404
    assert client.patch(f"/api/users/{tea_cashier}", headers=tex, json={"active": False}).status_code == 404
    assert client.post("/api/products", headers=tex, json={**product, "category_id": tea_category}).status_code == 400
    sale = {"items": [{"product_id": tea_product, "quantity": 1}], "payments": [{"method": "cash", "amount": 1000}]}
    assert client.post("/api/bills/quote", headers=tex, json=sale).status_code == 400
    assert client.post("/api/bills", headers=tex, json=sale).status_code == 400
    # Deleting or emptying someone else's rows silently does nothing.
    assert client.delete(f"/api/products/{tea_product}", headers=tex).status_code == 204
    assert client.delete(f"/api/categories/{tea_category}", headers=tex).status_code == 204

    still = client.get(f"/api/products?ids={tea_product}", headers=tea).json()["items"][0]
    assert (still["name"], still["stock"], still["category_id"]) == ("Tea", 8, tea_category)
    assert client.get(f"/api/bills/{tea_bill}", headers=tea).status_code == 200
    assert all(u["active"] for u in client.get("/api/users", headers=tea).json())
    assert [p["id"] for p in client.get("/api/products/frequent", headers=tex).json()["items"]] == [S["product"][id(tex)]]
    exported = client.get("/api/products/export.csv", headers=tex).text
    assert exported.count("\n") == 2  # header and Kumar Textiles' own Tea


def test_suspended_store_is_locked_out(client):
    with SessionLocal() as db, all_stores(db):
        db.scalar(select(Store).where(Store.code == "raju-tea")).status = "suspended"
        db.commit()
    assert client.get("/api/products", headers=S["tea"]).status_code == 403
    r = client.post("/api/auth/login", json={"store_code": "raju-tea", "username": "owner", "password": "owner-pass-1"})
    assert r.status_code == 403 and "suspended" in r.json()["detail"]
    assert client.get("/api/products", headers=S["tex"]).status_code == 200


def test_signup_can_be_closed_and_is_throttled(client, monkeypatch):
    monkeypatch.setenv("SIGNUP_ENABLED", "false")
    assert client.get("/api/auth/status").json() == {"signup_enabled": False}
    assert client.post("/api/auth/signup", json={"store_name": "X", "store_code": "closed-shop", "full_name": "X",
                                                 "username": "xxx", "password": "12345678"}).status_code == 403
    monkeypatch.delenv("SIGNUP_ENABLED")
    for n in range(security._SIGNUPS_PER_HOUR):
        open_store(client, f"spam-{n}", "Spam")
    assert client.post("/api/auth/signup", json={"store_name": "X", "store_code": "one-too-many", "full_name": "X",
                                                 "username": "xxx", "password": "12345678"}).status_code == 429


def test_queries_without_a_store_are_refused():
    with SessionLocal() as db:
        with pytest.raises(MissingStore):
            db.scalars(select(Product)).all()
        with pytest.raises(MissingStore):
            db.get(Product, 1)
        db.add(Product(name="Orphan", name_key="orphan", price=1))
        with pytest.raises(MissingStore):
            db.flush()
        db.rollback()
        with all_stores(db):
            assert len(db.scalars(select(Product)).all()) > 2


def test_a_session_cannot_save_into_another_store():
    with SessionLocal() as db:
        with all_stores(db):
            tex = db.scalar(select(Store).where(Store.code == "kumar-tex")).id
            other = db.scalar(select(Product).where(Product.store_id != tex))
        use_store(db, tex)
        other.price = 1
        with pytest.raises(MissingStore):
            db.flush()
        db.rollback()
        db.add(Product(store_id=other.store_id, name="Sneaky", name_key="sneaky", price=1))
        with pytest.raises(MissingStore):
            db.flush()


def test_migrations_match_the_tables(client):
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    assert diff == []
