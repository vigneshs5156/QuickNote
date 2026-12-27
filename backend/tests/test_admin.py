"""Platform admin: managing the stores on the service."""

import pytest

from database import SessionLocal
from services import security
from services.security import hash_password
from tables import PlatformAdmin
from tests.conftest import auth

S: dict = {}


@pytest.fixture(autouse=True)
def _no_signup_throttle():
    security._signups.clear()


def store_login(client, code, username="owner", password="owner-pass-1"):
    return client.post("/api/auth/login", json={"store_code": code, "username": username, "password": password})


def test_admins_and_stores_have_separate_sign_ins(client):
    with SessionLocal() as db:
        db.add(PlatformAdmin(username="support", full_name="Support Desk", password_hash=hash_password("admin-pass-123")))
        db.commit()
    for code, name in (("anna-mobiles", "Anna Mobiles"), ("vel-silks", "Vel Silks")):
        r = client.post("/api/auth/signup", json={"store_name": name, "store_code": code, "full_name": f"{name} Owner",
                                                  "username": "owner", "password": "owner-pass-1"})
        assert r.status_code == 201, r.text
        S[code] = auth(r.json()["token"])

    assert client.get("/api/admin/stores").status_code == 401
    assert client.get("/api/admin/stores", headers=S["anna-mobiles"]).status_code == 401
    assert client.post("/api/admin/login", json={"username": "support", "password": "wrong"}).status_code == 401
    assert client.post("/api/admin/login", json={"username": "owner", "password": "owner-pass-1"}).status_code == 401
    r = client.post("/api/admin/login", json={"username": "Support", "password": "admin-pass-123"})
    assert r.status_code == 200, r.text
    S["admin"] = auth(r.json()["token"])
    assert client.get("/api/admin/me", headers=S["admin"]).json()["full_name"] == "Support Desk"
    assert client.get("/api/products", headers=S["admin"]).status_code == 401  # an admin is not a store user


def test_overview_list_and_search(client):
    admin = S["admin"]
    overview = client.get("/api/admin/overview", headers=admin).json()
    assert overview["stores"] >= 2 and overview["active"] == overview["stores"] and overview["new_last_7_days"] >= 2
    stores = client.get("/api/admin/stores", headers=admin).json()["stores"]
    assert [s["code"] for s in stores][:2] == ["vel-silks", "anna-mobiles"]  # newest first
    anna = next(s for s in stores if s["code"] == "anna-mobiles")
    assert (anna["name"], anna["owner_username"], anna["staff"], anna["products"], anna["bills_last_30_days"]) == ("Anna Mobiles", "owner", 1, 0, 0)
    S["anna_id"], S["vel_id"] = anna["id"], next(s["id"] for s in stores if s["code"] == "vel-silks")
    assert [s["code"] for s in client.get("/api/admin/stores?q=silk", headers=admin).json()["stores"]] == ["vel-silks"]
    assert client.get("/api/admin/stores?status=suspended", headers=admin).json()["stores"] == []


def test_store_detail_shows_its_figures(client):
    anna = S["anna-mobiles"]
    product = client.post("/api/products", headers=anna, json={"name": "Charger", "price": 49900, "opening_stock": 5}).json()
    r = client.post("/api/bills", headers=anna, json={"items": [{"product_id": product["id"], "quantity": 1}],
                                                     "payments": [{"method": "upi", "amount": 49900}]})
    assert r.status_code == 201, r.text
    detail = client.get(f"/api/admin/stores/{S['anna_id']}", headers=S["admin"]).json()
    assert (detail["products"], detail["bills_last_30_days"], detail["sales_last_30_days"], detail["total_bills"]) == (1, 1, 49900, 1)
    assert detail["last_bill_at"] is not None
    assert [u["username"] for u in detail["users"]] == ["owner"]
    assert {e["action"] for e in detail["activity"]} >= {"store.created", "product.created"}
    assert client.get("/api/admin/stores/99999", headers=S["admin"]).status_code == 404


def test_suspend_and_reactivate(client):
    admin, store_id = S["admin"], S["vel_id"]
    assert client.post(f"/api/admin/stores/{store_id}/suspend", headers=admin, json={"reason": ""}).status_code == 422
    r = client.post(f"/api/admin/stores/{store_id}/suspend", headers=admin, json={"reason": "Subscription unpaid"})
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["status_reason"]) == ("suspended", "Subscription unpaid")
    assert client.post(f"/api/admin/stores/{store_id}/suspend", headers=admin, json={"reason": "again"}).status_code == 400
    assert client.get("/api/settings", headers=S["vel-silks"]).status_code == 401  # signed out
    assert store_login(client, "vel-silks").status_code == 403
    assert store_login(client, "anna-mobiles").status_code == 200  # other stores carry on
    assert [s["code"] for s in client.get("/api/admin/stores?status=suspended", headers=admin).json()["stores"]] == ["vel-silks"]

    assert client.post(f"/api/admin/stores/{store_id}/reactivate", headers=admin).json()["status"] == "active"
    r = store_login(client, "vel-silks")
    assert r.status_code == 200
    actions = [e["action"] for e in client.get("/api/audit", headers=auth(r.json()["token"])).json()]
    assert actions[:2] == ["support.store_reactivated", "support.store_suspended"]
    names = {e["user_name"] for e in client.get("/api/audit", headers=auth(r.json()["token"])).json() if e["action"].startswith("support.")}
    assert names == {"QuickNote support"}


def test_reset_password_and_notes(client):
    admin = S["admin"]
    owner_id = client.get(f"/api/admin/stores/{S['anna_id']}", headers=admin).json()["users"][0]["id"]
    assert client.post(f"/api/admin/stores/{S['vel_id']}/users/{owner_id}/reset-password", headers=admin).status_code == 404
    r = client.post(f"/api/admin/stores/{S['anna_id']}/users/{owner_id}/reset-password", headers=admin)
    assert r.status_code == 200, r.text
    temporary = r.json()["password"]
    assert len(temporary) >= 12
    assert store_login(client, "anna-mobiles").status_code == 401
    assert store_login(client, "anna-mobiles", password=temporary).status_code == 200
    assert client.get("/api/settings", headers=S["anna-mobiles"]).status_code == 401  # old sessions ended

    r = client.put(f"/api/admin/stores/{S['anna_id']}/notes", headers=admin, json={"notes": "Paid till March. Call Anna on 98xxx."})
    assert r.json()["notes"] == "Paid till March. Call Anna on 98xxx."
    log = client.get("/api/admin/audit", headers=admin).json()
    assert [e["action"] for e in log[:5]] == ["store.notes_changed", "user.password_reset", "store.reactivated", "store.suspended", "admin.signed_in"]
    assert log[0]["store_code"] == "anna-mobiles" and log[0]["admin_name"] == "Support Desk"
    assert [e["action"] for e in client.get(f"/api/admin/audit?store_id={S['vel_id']}", headers=admin).json()] == ["store.reactivated", "store.suspended"]


def test_admin_sign_out(client):
    assert client.post("/api/admin/logout", headers=S["admin"]).status_code == 204
    assert client.get("/api/admin/me", headers=S["admin"]).status_code == 401
