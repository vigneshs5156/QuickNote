"""GST invoices (HSN, invoice numbers per financial year, B2B buyers), returns on credit notes, and GSTR-1 figures."""

from datetime import datetime, timezone

import pytest

from services import security
from services.gst import credit_note_number, fiscal_year, gstin_checksum_ok, invoice_number
from tests.conftest import auth

S: dict = {}
TODAY = datetime.now(timezone.utc).date().isoformat()
YEAR = fiscal_year()
BUYER = "27AAPFU0939F1ZV"  # a well-formed GSTIN with a correct check digit


@pytest.fixture(autouse=True)
def _no_signup_throttle():
    security._signups.clear()


def test_fiscal_year_and_numbers():
    assert fiscal_year(datetime(2026, 3, 31, 18, 29, tzinfo=timezone.utc)) == "25-26"  # 23:59 on 31 March in India
    assert fiscal_year(datetime(2026, 3, 31, 18, 30, tzinfo=timezone.utc)) == "26-27"  # midnight, 1 April
    assert invoice_number("FM", "25-26", 42) == "FM/25-26/42" and invoice_number("", "25-26", 1) == "25-26/1"
    assert len(invoice_number("ABCD", "25-26", 99999)) <= 16
    assert credit_note_number("25-26", 3) == "CN/25-26/3"
    assert gstin_checksum_ok(BUYER) and not gstin_checksum_ok("27AAPFU0939F1ZW")


def test_setup_store(client):
    r = client.post("/api/auth/signup", json={"store_name": "GST Mart", "store_code": "gst-mart", "full_name": "Gita",
                                               "username": "gita", "password": "gita-pass-1"})
    assert r.status_code == 201, r.text
    owner = auth(r.json()["token"])
    S["owner"] = owner
    r = client.put("/api/settings", headers=owner, json={"name": "GST Mart", "gstin": "33AABCT1332L1ZL", "invoice_prefix": "gm",
                                                          "round_to_rupee": True, "cashier_max_discount_percent": 5})
    assert r.status_code == 200 and r.json()["invoice_prefix"] == "GM"
    assert client.put("/api/settings", headers=owner, json={"name": "GST Mart", "invoice_prefix": "TOO-LONG"}).status_code == 422
    client.post("/api/users", headers=owner, json={"username": "cash1", "full_name": "Cash One", "role": "cashier", "password": "cash1-pass"})
    S["cashier"] = auth(client.post("/api/auth/login", json={"store_code": "gst-mart", "username": "cash1", "password": "cash1-pass"}).json()["token"])

    products = {
        "Ghee 1L": {"price": 60000, "cost": 50000, "gst_rate": 12, "hsn_code": "0405", "opening_stock": 10},
        "Biscuits": {"price": 1000, "cost": 800, "gst_rate": 18, "hsn_code": "19053100", "unit": "pack", "opening_stock": 100},
        "Rice (loose)": {"price": 5000, "cost": 4000, "gst_rate": 0, "unit": "kg", "opening_stock": 100},
    }
    for name, data in products.items():
        r = client.post("/api/products", headers=owner, json={"name": name, **data})
        assert r.status_code == 201, r.text
        S[name] = r.json()["id"]
    assert client.get(f"/api/products?ids={S['Ghee 1L']}", headers=owner).json()["items"][0]["hsn_code"] == "0405"
    bad = client.post("/api/products", headers=owner, json={"name": "Bad HSN", "price": 100, "hsn_code": "12a4"})
    assert bad.status_code == 422


def test_invoice_numbers_and_hsn_on_bills(client):
    cashier = S["cashier"]
    r = client.post("/api/bills", headers=cashier, json={
        "items": [{"product_id": S["Ghee 1L"], "quantity": 2}, {"product_id": S["Biscuits"], "quantity": 3}, {"product_id": S["Rice (loose)"], "quantity": 1.5}],
        "discount_type": "amount", "discount_value": 500, "payments": [{"method": "cash", "amount": 130000}], "cash_tendered": 150000,
        "customer_phone": "9000000001",
    })
    assert r.status_code == 201, r.text
    bill = r.json()
    S["bill"] = bill
    assert bill["invoice_no"] == f"GM/{YEAR}/1" and bill["number"] == 1
    # 120000 + 3000 + 7500 = 130500, less 500 discount = 130000; no round-off.
    assert bill["total"] == 130000
    lines = {item["name"]: item for item in bill["items"]}
    assert lines["Ghee 1L"]["hsn_code"] == "0405" and lines["Rice (loose)"]["hsn_code"] is None
    assert all(item["id"] for item in bill["items"]) and bill["refunded"] == 0 and bill["credit_notes"] == []

    # A business buyer: GSTIN checked, name required.
    b2b = {"items": [{"product_id": S["Biscuits"], "quantity": 10}], "payments": [{"method": "upi", "amount": 10000}]}
    assert client.post("/api/bills", headers=cashier, json={**b2b, "buyer_gstin": "27AAPFU0939F1ZW", "buyer_name": "Hotel"}).status_code == 400
    assert client.post("/api/bills", headers=cashier, json={**b2b, "buyer_gstin": BUYER}).status_code == 400
    assert client.post("/api/bills", headers=cashier, json={**b2b, "buyer_gstin": "not-a-gstin", "buyer_name": "Hotel"}).status_code == 422
    r = client.post("/api/bills", headers=cashier, json={**b2b, "buyer_gstin": BUYER.lower(), "buyer_name": "Hotel Saravana"})
    assert r.status_code == 201, r.text
    S["b2b"] = r.json()
    assert S["b2b"]["invoice_no"] == f"GM/{YEAR}/2" and S["b2b"]["buyer_gstin"] == BUYER
    found = client.get(f"/api/bills?start={TODAY}&end={TODAY}&q=gm/{YEAR}/2", headers=S["owner"]).json()["bills"]
    assert [b["number"] for b in found] == [2]


def test_returns_need_a_manager_and_valid_quantities(client):
    bill = S["bill"]
    ghee = next(i for i in bill["items"] if i["name"] == "Ghee 1L")
    body = {"items": [{"bill_item_id": ghee["id"], "quantity": 1}], "reason": "Leaking pack", "refund_method": "cash"}
    assert client.post(f"/api/bills/{bill['id']}/returns", headers=S["cashier"], json=body).status_code == 403
    too_many = {**body, "items": [{"bill_item_id": ghee["id"], "quantity": 3}]}
    r = client.post(f"/api/bills/{bill['id']}/returns", headers=S["owner"], json=too_many)
    assert r.status_code == 400 and "Only 2" in r.json()["detail"]
    half = {**body, "items": [{"bill_item_id": ghee["id"], "quantity": 0.5}]}
    assert client.post(f"/api/bills/{bill['id']}/returns", headers=S["owner"], json=half).status_code == 400
    other = S["b2b"]["items"][0]["id"]
    wrong_bill = {**body, "items": [{"bill_item_id": other, "quantity": 1}]}
    assert client.post(f"/api/bills/{bill['id']}/returns", headers=S["owner"], json=wrong_bill).status_code == 400


def test_partial_then_full_return_refunds_the_bill_exactly(client):
    owner, bill = S["owner"], S["bill"]
    items = {item["name"]: item for item in bill["items"]}
    ghee = items["Ghee 1L"]
    r = client.post(f"/api/bills/{bill['id']}/returns", headers=owner, json={
        "items": [{"bill_item_id": ghee["id"], "quantity": 1}], "reason": "Leaking pack", "refund_method": "cash", "restock": False,
    })
    assert r.status_code == 201, r.text
    note = r.json()
    assert note["note_no"] == f"CN/{YEAR}/1" and note["invoice_no"] == bill["invoice_no"]
    paid_for_ghee = ghee["line_total"] - ghee["discount_share"]
    assert note["subtotal"] == round(paid_for_ghee / 2)
    assert note["total"] % 100 == 0  # rounded to the rupee, as the store rounds bills
    assert note["items"][0]["tax_amount"] == round(note["items"][0]["amount"] * 12 / 112)
    stock = client.get(f"/api/products?ids={S['Ghee 1L']}", headers=owner).json()["items"][0]["stock"]
    assert stock == 8  # damaged: not put back

    # Everything else comes back: the refunds add up to exactly what was paid.
    rest = [{"bill_item_id": items["Ghee 1L"]["id"], "quantity": 1}, {"bill_item_id": items["Biscuits"]["id"], "quantity": 3},
            {"bill_item_id": items["Rice (loose)"]["id"], "quantity": 1.5}]
    r = client.post(f"/api/bills/{bill['id']}/returns", headers=owner, json={"items": rest, "reason": "Changed mind", "refund_method": "upi"})
    assert r.status_code == 201, r.text
    second = r.json()
    assert note["total"] + second["total"] == bill["total"]
    assert note["tax_total"] + second["tax_total"] == bill["tax_total"]
    assert client.get(f"/api/products?ids={S['Ghee 1L']}", headers=owner).json()["items"][0]["stock"] == 9  # restocked this time
    again = client.post(f"/api/bills/{bill['id']}/returns", headers=owner, json={"items": rest[:1], "reason": "Again", "refund_method": "cash"})
    assert again.status_code == 400 and "already been returned" in again.json()["detail"]

    full = client.get(f"/api/bills/{bill['id']}", headers=owner).json()
    assert full["refunded"] == bill["total"] and [n["note_no"] for n in full["credit_notes"]] == [f"CN/{YEAR}/1", f"CN/{YEAR}/2"]
    assert all(item["returned_quantity"] == item["quantity"] for item in full["items"])
    moves = client.get(f"/api/inventory/movements?product_id={S['Biscuits']}", headers=owner).json()
    assert moves[0]["reason"] == "return" and moves[0]["change"] == 3
    listed = client.get(f"/api/credit-notes?start={TODAY}&end={TODAY}&tz_offset=0", headers=owner).json()
    assert len(listed) == 2
    S["refunds"] = {"cash": note["total"], "upi": second["total"]}


def test_reports_are_after_returns(client):
    owner = S["owner"]
    k = client.get(f"/api/reports/summary?start={TODAY}&end={TODAY}&tz_offset=0", headers=owner).json()
    report = k
    k = report["kpis"]
    # The first bill was returned in full; only the B2B bill (₹100, 18% GST) is left.
    assert k["revenue"] == 10000 and k["returns"] == 2 and k["return_amount"] == S["bill"]["total"]
    assert k["tax"] == S["b2b"]["tax_total"] and k["cost"] == 8000
    payments = {p["name"]: p["revenue"] for p in report["payments"]}
    assert payments == {"cash": S["bill"]["total"] - S["refunds"]["cash"], "upi": 10000 - S["refunds"]["upi"]}
    assert sum(point["revenue"] for point in report["trend"]) == 10000
    assert sum(row["tax"] for row in report["gst"]) == S["b2b"]["tax_total"]


def test_gst_report(client):
    owner = S["owner"]
    assert client.get(f"/api/reports/gst?start={TODAY}&end={TODAY}", headers=S["cashier"]).status_code == 403
    r = client.get(f"/api/reports/gst?start={TODAY}&end={TODAY}", headers=owner)
    assert r.status_code == 200, r.text
    gst = r.json()
    assert gst["gstin"] == "33AABCT1332L1ZL"
    [invoice] = gst["b2b"]
    assert invoice["buyer_gstin"] == BUYER and invoice["value"] == 10000 and invoice["place_of_supply"] == "33-Tamil Nadu"
    assert invoice["rates"][0]["rate"] == 18 and invoice["rates"][0]["cgst"] + invoice["rates"][0]["sgst"] == S["b2b"]["tax_total"]
    # B2C was fully returned, so B2C supplies net to nothing.
    assert all(row["taxable"] == 0 and row["cgst"] + row["sgst"] == 0 for row in gst["b2cs"])
    assert len(gst["credit_notes_b2c"]) == 2 and gst["credit_notes_b2b"] == []
    hsn = {(row["supply"], row["hsn_code"]): row for row in gst["hsn"]}
    assert hsn[("B2B", "19053100")]["quantity"] == 10 and hsn[("B2B", "19053100")]["uqc"] == "PAC"
    assert ("B2C", "0405") not in hsn  # sold and returned: nothing left to report
    assert gst["totals"]["taxable"] == 10000 - S["b2b"]["tax_total"]
    docs = {d["kind"]: d for d in gst["documents"]}
    assert docs["Invoices for outward supply"]["first"] == f"GM/{YEAR}/1" and docs["Invoices for outward supply"]["total"] == 2
    assert docs["Credit notes"]["total"] == 2
    assert gst["missing_hsn"] == ["Rice (loose)"]


def test_stores_cannot_return_each_others_bills(client):
    r = client.post("/api/auth/signup", json={"store_name": "Other GST", "store_code": "other-gst", "full_name": "O",
                                               "username": "other", "password": "other-pass-1"})
    other = auth(r.json()["token"])
    bill = S["b2b"]
    body = {"items": [{"bill_item_id": bill["items"][0]["id"], "quantity": 1}], "reason": "Not mine", "refund_method": "cash"}
    assert client.post(f"/api/bills/{bill['id']}/returns", headers=other, json=body).status_code == 404
    assert client.get(f"/api/credit-notes?start={TODAY}&end={TODAY}", headers=other).json() == []
    assert client.get(f"/api/reports/gst?start={TODAY}&end={TODAY}", headers=other).json()["b2b"] == []


def test_owner_can_export_all_data(client):
    import io
    import zipfile
    assert client.get("/api/export", headers=S["cashier"]).status_code == 403
    r = client.get("/api/export", headers=S["owner"])
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    archive = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(archive.namelist())
    assert {"products.csv", "bills.csv", "bill_items.csv", "credit_notes.csv", "customers.csv", "staff.csv", "README.txt"} <= names
    bills = archive.read("bills.csv").decode("utf-8-sig")
    assert f"GM/{YEAR}/1" in bills and "Hotel Saravana" in bills
    staff = archive.read("staff.csv").decode("utf-8-sig")
    assert "gita" in staff and "scrypt" not in staff  # never the password hashes
    assert "9000000001" in archive.read("customers.csv").decode("utf-8-sig")
    assert "other-gst" not in bills  # only this store


def test_service_info_and_security_headers(client):
    r = client.get("/api/service")
    assert r.status_code == 200 and r.json()["company_name"]
    assert r.headers["x-request-id"] and r.headers["x-content-type-options"] == "nosniff"
    assert client.get("/api/health", headers={"X-Request-ID": "abc123"}).headers["x-request-id"] == "abc123"


def test_wrong_passwords_from_one_address_are_limited(client):
    for attempt in range(30):
        r = client.post("/api/auth/login", json={"store_code": f"shop-{attempt}", "username": "nobody", "password": "wrong-pass"})
        assert r.status_code == 401
    r = client.post("/api/auth/login", json={"store_code": "gst-mart", "username": "gita", "password": "gita-pass-1"})
    assert r.status_code == 429 and "network" in r.json()["detail"]
