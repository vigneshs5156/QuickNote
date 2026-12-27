"""End-to-end API tests, run in order against one database."""

from datetime import datetime, timedelta, timezone

import pytest

from tests.conftest import auth

STATE: dict = {}
TODAY = datetime.now(timezone.utc).date().isoformat()


CODE = "fresh-mart"


def login(client, username, password, code=CODE):
    return client.post("/api/auth/login", json={"store_code": code, "username": username, "password": password})


def test_signup_and_login(client):
    assert client.get("/api/auth/status").json() == {"signup_enabled": True}
    assert client.get("/api/products").status_code == 401
    r = client.post("/api/auth/signup", json={"store_name": "Fresh Mart", "store_code": "Fresh-Mart", "full_name": "Ravi Owner", "username": "Ravi", "password": "owner-pass-1"})
    assert r.status_code == 201, r.text
    STATE["owner"] = r.json()["token"]
    assert r.json()["user"]["username"] == "ravi"
    taken = {"store_name": "X", "store_code": CODE, "full_name": "Y", "username": "zzz", "password": "12345678"}
    assert client.post("/api/auth/signup", json=taken).status_code == 409
    assert client.post("/api/auth/signup", json={**taken, "store_code": "admin"}).status_code == 400
    assert client.post("/api/auth/signup", json={**taken, "store_code": "-bad code"}).status_code == 422
    settings = client.get("/api/settings", headers=auth(STATE["owner"])).json()
    assert (settings["name"], settings["code"]) == ("Fresh Mart", CODE)
    assert login(client, "ravi", "owner-pass-1").status_code == 200
    assert login(client, "ravi", "owner-pass-1", code="other-store").status_code == 401


def test_staff_accounts_and_roles(client):
    owner = auth(STATE["owner"])
    for username, role in (("meena", "manager"), ("arun", "cashier")):
        r = client.post("/api/users", headers=owner, json={"username": username, "full_name": username.title(), "role": role, "password": f"{username}-pass-1"})
        assert r.status_code == 201, r.text
        STATE[f"{role}_id"] = r.json()["id"]
        STATE[role] = login(client, username, f"{username}-pass-1").json()["token"]
    assert client.get("/api/users", headers=auth(STATE["manager"])).status_code == 403
    assert client.post("/api/categories", headers=auth(STATE["cashier"]), json={"name": "Dairy"}).status_code == 403
    me = client.get("/api/users", headers=owner).json()
    owner_id = next(u["id"] for u in me if u["role"] == "owner")
    r = client.patch(f"/api/users/{owner_id}", headers=owner, json={"role": "manager"})
    assert r.status_code == 400 and "at least one active owner" in r.json()["detail"]


def test_login_lockout(client):
    for _ in range(5):
        assert login(client, "ghost", "nope").status_code == 401
    assert login(client, "ghost", "nope").status_code == 429
    assert login(client, "ghost", "nope", code="another-store").status_code == 401  # locked per store


def test_products_and_categories(client):
    manager = auth(STATE["manager"])
    dairy = client.post("/api/categories", headers=manager, json={"name": "Dairy"}).json()["id"]
    staples = client.post("/api/categories", headers=manager, json={"name": "Staples"}).json()["id"]
    products = [
        {"name": "Amul Butter 100g", "barcode": "8901262010016", "category_id": dairy, "unit": "pcs", "mrp": 6000, "price": 5800, "cost": 4800, "gst_rate": 12, "opening_stock": 20, "reorder_level": 5},
        {"name": "Sugar (loose)", "category_id": staples, "unit": "kg", "price": 4600, "cost": 4000, "gst_rate": 0, "opening_stock": 50},
        {"name": "Tata Salt 1kg", "barcode": "8904043901015", "category_id": staples, "unit": "pcs", "mrp": 2800, "price": 2800, "gst_rate": 5, "opening_stock": 3, "reorder_level": 5},
    ]
    for product in products:
        r = client.post("/api/products", headers=manager, json=product)
        assert r.status_code == 201, r.text
        STATE[product["name"]] = r.json()["id"]
    assert client.post("/api/products", headers=manager, json={**products[0], "name": "Other", "opening_stock": 0}).json()["detail"].startswith("Barcode")
    assert client.post("/api/products", headers=manager, json={**products[0], "barcode": None, "name": "amul  butter 100G"}).status_code == 400
    assert client.post("/api/products", headers=manager, json={"name": "Over MRP", "price": 200, "mrp": 100}).status_code == 400

    cashier = auth(STATE["cashier"])
    found = client.get("/api/products/barcode/8901262010016", headers=cashier).json()
    assert found["name"] == "Amul Butter 100g" and found["cost"] is None and found["stock"] == 20
    assert client.get("/api/products?q=butter", headers=manager).json()["items"][0]["cost"] == 4800
    low = client.get("/api/products?low_stock=true", headers=manager).json()["items"]
    assert [p["name"] for p in low] == ["Tata Salt 1kg"]


def test_product_photos(client):
    manager, cashier = auth(STATE["manager"]), auth(STATE["cashier"])
    pid = STATE["Tata Salt 1kg"]
    jpeg = b"\xff\xd8\xff\xe0" + b"0" * 100
    assert client.put(f"/api/products/{pid}/image", headers={**cashier, "Content-Type": "image/jpeg"}, content=jpeg).status_code == 403
    assert client.put(f"/api/products/{pid}/image", headers={**manager, "Content-Type": "image/jpeg"}, content=b"<svg>").status_code == 400
    assert client.put(f"/api/products/{pid}/image", headers={**manager, "Content-Type": "image/gif"}, content=b"GIF89a").status_code == 400
    big = b"\xff\xd8\xff" + b"0" * (2 * 1024 * 1024)
    assert client.put(f"/api/products/{pid}/image", headers={**manager, "Content-Type": "image/jpeg"}, content=big).status_code == 413
    r = client.put(f"/api/products/{pid}/image", headers={**manager, "Content-Type": "image/jpeg"}, content=jpeg)
    assert r.status_code == 200, r.text
    url = r.json()["image_url"]
    assert url == f"/api/products/{pid}/image?v=1"
    served = client.get(url)  # no sign-in: <img> tags can't send the token
    assert served.status_code == 200 and served.content == jpeg and served.headers["content-type"] == "image/jpeg"
    again = client.put(f"/api/products/{pid}/image", headers={**manager, "Content-Type": "image/jpeg"}, content=jpeg + b"1")
    assert again.json()["image_url"].endswith("?v=2")
    assert client.get("/api/products?q=salt", headers=cashier).json()["items"][0]["image_url"].endswith("?v=2")
    removed = client.delete(f"/api/products/{pid}/image", headers=manager)
    assert removed.json()["image_url"] is None and client.get(url).status_code == 404


def test_quote_gst_discount_and_rounding(client):
    cashier = auth(STATE["cashier"])
    draft = {"items": [{"product_id": STATE["Amul Butter 100g"], "quantity": 2}, {"product_id": STATE["Sugar (loose)"], "quantity": 0.75}]}
    q = client.post("/api/bills/quote", headers=cashier, json=draft).json()
    # 2 × 58.00 + 0.75 × 46.00 = 116.00 + 34.50 = 150.50 → rounds to 151.00
    assert q["subtotal"] == 15050 and q["total"] == 15100 and q["round_off"] == 50
    # Butter: 11600 incl. 12% GST → tax 1243; sugar 0%.
    assert q["tax_total"] == 1243
    assert {(t["rate"], t["taxable"], t["tax"]) for t in q["tax_breakup"]} == {(0.0, 3450, 0), (12.0, 10357, 1243)}
    assert q["savings_vs_mrp"] == 400

    r = client.post("/api/bills/quote", headers=cashier, json={**draft, "discount_type": "percent", "discount_value": 10})
    assert r.status_code == 403
    r = client.post("/api/bills/quote", headers=cashier, json={**draft, "discount_type": "percent", "discount_value": 5})
    assert r.json()["discount"] == 753 and sum(i["discount_share"] for i in r.json()["items"]) == 753
    assert client.post("/api/bills/quote", headers=cashier, json={"items": [{"product_id": STATE["Amul Butter 100g"], "quantity": 1.5}]}).status_code == 400


def test_create_bill_payments_and_stock(client):
    cashier = auth(STATE["cashier"])
    draft = {"items": [{"product_id": STATE["Amul Butter 100g"], "quantity": 2}, {"product_id": STATE["Sugar (loose)"], "quantity": 0.75}]}
    bad = client.post("/api/bills", headers=cashier, json={**draft, "payments": [{"method": "cash", "amount": 10000}]})
    assert bad.status_code == 409
    r = client.post("/api/bills", headers=cashier, json={
        **draft, "payments": [{"method": "upi", "amount": 5100, "reference": "UTR123"}, {"method": "cash", "amount": 10000}],
        "cash_tendered": 20000, "customer_phone": "9876543210", "customer_name": "Lakshmi",
    })
    assert r.status_code == 201, r.text
    bill = r.json()
    STATE["bill"] = bill["id"]
    assert bill["number"] == 1
    assert bill["change_due"] == 10000 and bill["cashier_name"] == "Arun" and bill["cost_total"] is None
    assert bill["customer_name"] == "Lakshmi"
    manager = auth(STATE["manager"])
    full = client.get(f"/api/bills/{bill['id']}", headers=manager).json()
    assert full["cost_total"] == 2 * 4800 + 3000 and full["profit"] == 15100 - 1243 - 12600
    assert client.get("/api/products/barcode/8901262010016", headers=manager).json()["stock"] == 18
    sugar = client.get("/api/products?q=sugar", headers=manager).json()["items"][0]
    assert sugar["stock"] == pytest.approx(49.25)

    # A second bill, all cash, from the manager with a bigger discount than a cashier may give.
    r = client.post("/api/bills", headers=manager, json={
        "items": [{"product_id": STATE["Tata Salt 1kg"], "quantity": 3}], "discount_type": "amount", "discount_value": 840,
        "payments": [{"method": "cash", "amount": 7600}],
    })
    assert r.status_code == 201, r.text
    STATE["bill2"] = r.json()["id"]
    assert r.json()["number"] == 2


def test_paid_bills_cannot_be_cancelled(client):
    bill_id = STATE["bill2"]
    r = client.post(f"/api/bills/{bill_id}/void", headers=auth(STATE["owner"]), json={"reason": "Customer left"})
    assert r.status_code in (404, 405)
    assert client.get(f"/api/bills/{bill_id}", headers=auth(STATE["manager"])).json()["status"] == "paid"
    salt = client.get("/api/products/barcode/8904043901015", headers=auth(STATE["manager"])).json()
    assert salt["stock"] == 0
    moves = client.get(f"/api/inventory/movements?product_id={STATE['Tata Salt 1kg']}", headers=auth(STATE["manager"])).json()
    assert [m["reason"] for m in moves] == ["sale", "opening"]
    assert moves[0]["bill_number"] == 2


def test_stock_adjustments(client):
    manager = auth(STATE["manager"])
    pid = STATE["Tata Salt 1kg"]
    assert client.post("/api/inventory/adjust", headers=manager, json={"product_id": pid, "reason": "received", "quantity": 24, "note": "Invoice 77"}).json()["stock"] == 24
    assert client.post("/api/inventory/adjust", headers=manager, json={"product_id": pid, "reason": "damaged", "quantity": 2}).json()["stock"] == 22
    assert client.post("/api/inventory/adjust", headers=manager, json={"product_id": pid, "reason": "correction", "quantity": 26}).json()["stock"] == 26
    assert client.post("/api/inventory/adjust", headers=auth(STATE["cashier"]), json={"product_id": pid, "reason": "received", "quantity": 1}).status_code == 403

    untracked = client.post("/api/products", headers=manager, json={"name": "Masala Tea", "price": 1500, "track_stock": False}).json()["id"]
    r = client.post("/api/inventory/adjust", headers=manager, json={"product_id": untracked, "reason": "correction", "quantity": 40})
    assert r.status_code == 400 and "not tracked" in r.json()["detail"]
    r = client.post("/api/inventory/adjust", headers=manager, json={"product_id": untracked, "reason": "correction", "quantity": 40, "start_tracking": True})
    assert r.status_code == 200, r.text
    assert r.json()["track_stock"] is True and r.json()["stock"] == 40


def test_report_numbers(client):
    manager = auth(STATE["manager"])
    assert client.get(f"/api/reports/summary?start={TODAY}&end={TODAY}", headers=auth(STATE["cashier"])).status_code == 403
    r = client.get(f"/api/reports/summary?start={TODAY}&end={TODAY}&tz_offset=0", headers=manager)
    assert r.status_code == 200, r.text
    report = r.json()
    k = report["kpis"]
    assert (k["revenue"], k["tax"], k["cost"], k["bills"], k["voids"], k["void_amount"]) == (22700, 1603, 12600, 2, 0, 0)
    assert k["profit"] == 22700 - 1603 - 12600 and k["items_sold"] == 6
    assert {p["name"]: p["revenue"] for p in report["payments"]} == {"cash": 17600, "upi": 5100}
    assert report["cashiers"] == [{"name": "Arun", "revenue": 15100, "bills": 1, "profit": None}, {"name": "Meena", "revenue": 7600, "bills": 1, "profit": None}]
    assert {c["name"] for c in report["categories"]} == {"Dairy", "Staples"}
    assert sum(point["revenue"] for point in report["trend"]) == 22700
    assert report["items_missing_cost"] == ["Tata Salt 1kg"]


def test_bill_listing_and_customers(client):
    cashier = auth(STATE["cashier"])
    bills = client.get(f"/api/bills?start={TODAY}&end={TODAY}", headers=cashier).json()["bills"]
    assert len(bills) == 2 and all(b["cost_total"] is None for b in bills)
    assert [b["id"] for b in client.get(f"/api/bills?start={TODAY}&end={TODAY}&q=9876", headers=cashier).json()["bills"]] == [STATE["bill"]]
    assert [b["id"] for b in client.get(f"/api/bills?start={TODAY}&end={TODAY}&q=salt", headers=cashier).json()["bills"]] == [STATE["bill2"]]
    assert [b["id"] for b in client.get(f"/api/bills?start={TODAY}&end={TODAY}&q=%232", headers=cashier).json()["bills"]] == [STATE["bill2"]]
    customers = client.get("/api/customers", headers=auth(STATE["manager"])).json()
    assert customers[0]["phone"] == "9876543210" and customers[0]["visits"] == 1 and customers[0]["total_spent"] == 15100
    assert client.get("/api/customers", headers=cashier).json() == []


def test_add_and_edit_customers(client):
    manager = auth(STATE["manager"])
    r = client.post("/api/customers", headers=manager, json={"phone": "9000000001", "name": "Lakshmi"})
    assert r.status_code == 201, r.text
    assert r.json()["visits"] == 0
    cid = r.json()["id"]
    assert client.post("/api/customers", headers=manager, json={"phone": "9000000001"}).status_code == 400
    assert client.post("/api/customers", headers=manager, json={"phone": "abc"}).status_code == 422
    assert client.post("/api/customers", headers=auth(STATE["cashier"]), json={"phone": "9000000002"}).status_code == 403
    r = client.patch(f"/api/customers/{cid}", headers=manager, json={"phone": "9000000003", "name": "Lakshmi R"})
    assert r.json()["name"] == "Lakshmi R" and r.json()["phone"] == "9000000003"
    assert any(c["id"] == cid for c in client.get("/api/customers?q=Lakshmi", headers=manager).json())


def test_csv_import_export(client):
    manager = auth(STATE["manager"])
    csv_text = (
        "name,barcode,category,unit,mrp,price,cost,gst_rate,stock,reorder_level\n"
        "Aashirvaad Atta 5kg,8901725181222,Staples,pcs,\"₹285.00\",270,240,5,10,4\n"
        "Tata Salt 1kg,8904043901015,Staples,pcs,28,27.50,,5,30,5\n"
        "Broken,,,box,10,5,,,,\n"
        ",,,,,,,,,\n"
    )
    r = client.post("/api/products/import", headers={**manager, "Content-Type": "text/csv"}, content=csv_text.encode())
    result = r.json()
    assert (result["created"], result["updated"]) == (1, 1) and len(result["errors"]) == 1 and "unit" in result["errors"][0]
    salt = client.get("/api/products/barcode/8904043901015", headers=manager).json()
    assert salt["price"] == 2750 and salt["stock"] == 30
    exported = client.get("/api/products/export.csv", headers=manager).text
    assert "Aashirvaad Atta 5kg,8901725181222,Staples,pcs,285.00,270.00,240.00,5,,10,4,yes,yes" in exported


def test_settings_and_audit(client):
    owner = auth(STATE["owner"])
    r = client.put("/api/settings", headers=owner, json={"name": "Fresh Mart", "address": "12 Main Rd", "phone": "044-1234", "gstin": "33abcde1234f1z5", "receipt_footer": "Visit again", "round_to_rupee": False, "cashier_max_discount_percent": 10})
    assert r.json()["gstin"] == "33ABCDE1234F1Z5"
    assert client.put("/api/settings", headers=auth(STATE["manager"]), json=r.json()).status_code == 403
    q = client.post("/api/bills/quote", headers=auth(STATE["cashier"]), json={"items": [{"product_id": STATE["Sugar (loose)"], "quantity": 0.333}], "discount_type": "percent", "discount_value": 10}).json()
    assert q["round_off"] == 0 and q["total"] == 1532 - 153
    actions = {entry["action"] for entry in client.get("/api/audit", headers=owner).json()}
    assert {"store.created", "user.created", "stock.adjusted", "settings.updated", "product.import", "bill.discount"} <= actions


def test_deactivated_user_is_signed_out(client):
    owner = auth(STATE["owner"])
    client.patch(f"/api/users/{STATE['cashier_id']}", headers=owner, json={"active": False})
    assert client.get("/api/auth/me", headers=auth(STATE["cashier"])).status_code == 401
    assert login(client, "arun", "arun-pass-1").status_code == 401


def test_delete_hides_sold_products(client):
    manager = auth(STATE["manager"])
    assert client.delete(f"/api/products/{STATE['Amul Butter 100g']}", headers=manager).status_code == 204
    assert client.get("/api/products/barcode/8901262010016", headers=manager).status_code == 404
    hidden = client.get("/api/products?include_inactive=true&q=butter", headers=manager).json()["items"]
    assert hidden[0]["active"] is False
    bill = client.get(f"/api/bills/{STATE['bill']}", headers=manager).json()
    assert bill["items"][0]["name"] == "Amul Butter 100g"
