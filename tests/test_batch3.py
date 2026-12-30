"""Batch 3: inventory, harvests & sales, expenses, revenue, financial summaries."""
import threading
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest

from test_batch1 import API, bearer, mkuser, ok
from test_batch2 import PW2, ctx, day, item_state, mkcycle, mkitem, rec, sql, upload
from app.utils.timeutil import today as nairobi_today


def mkitem_api(client, c, name, qty=0, cost=None, reorder=0, category_id=1, unit="KG", **kw):
    body = {"farm_id": c["farm"], "category_id": category_id, "item_name": name, "unit_of_measure": unit, "reorder_level": reorder}
    if qty:
        body.update(opening_quantity=qty, opening_unit_cost=cost)
    body.update(kw)
    return ok(client.post(f"{API}/inventory/items", headers=c["admin"], json=body), 201)


def tx(client, c, who="admin", expect=201, **body):
    body.setdefault("farm_id", c["farm"])
    r = client.post(f"{API}/inventory/transactions", headers=c[who] if isinstance(who, str) else who, json=body)
    assert r.status_code == expect, r.get_json()
    return r.get_json()["data"] if expect < 300 else r.get_json()


def recon(app, item):
    return sql(app, "SELECT COUNT(*) AS n FROM v_inventory_reconciliation WHERE item_id = %s", (item,))[0]["n"]


# ====================================================================== inventory items
def test_item_crud_and_roles(client, auth, app):
    c = ctx(client, auth)
    it = mkitem_api(client, c, "CAN Fertilizer", 100, 50, reorder=20, brand_name="Yara", storage_location="Store A")
    assert it["current_quantity"] == 100 and it["average_unit_cost"] == 50 and it["stock_value"] == 5000 and it["category_name"] == "Fertilizers" and it["is_low_stock"] is False
    iid = it["item_id"]
    assert recon(app, iid) == 0
    body = {"farm_id": c["farm"], "category_id": 1, "item_name": "CAN Fertilizer", "brand_name": "Yara", "unit_of_measure": "KG"}
    assert client.post(f"{API}/inventory/items", headers=c["admin"], json=body).status_code == 409
    assert client.post(f"{API}/inventory/items", headers=c["owner"], json={**body, "item_name": "X"}).status_code == 403        # owner: oversight only
    assert client.post(f"{API}/inventory/items", headers=c["agro"], json={**body, "item_name": "X"}).status_code == 403
    for bad in ({"category_id": 999}, {"unit_of_measure": "parsec"}, {"opening_quantity": 5}, {"reorder_level": -1}, {"item_name": ""}):
        assert client.post(f"{API}/inventory/items", headers=c["admin"], json={**body, "item_name": "Y", **bad}).status_code == 422, bad
    assert client.get(f"{API}/inventory/items", headers=c["agro"]).status_code == 403                                           # agronomists do not see stock
    assert [i["item_id"] for i in ok(client.get(f"{API}/inventory/items", headers=c["owner"]) if False else client.get(f"{API}/inventory/items?farm_id={c['farm']}&q=can", headers=c["owner"]))] == [iid]
    mkitem_api(client, c, "Mancozeb", 2, 900, reorder=5, category_id=4)
    assert [i["item_name"] for i in ok(client.get(f"{API}/inventory/items?farm_id={c['farm']}&low_stock=true", headers=c["admin"]))] == ["Mancozeb"]
    assert [i["item_name"] for i in ok(client.get(f"{API}/inventory/items?farm_id={c['farm']}&category_id=4", headers=c["admin"]))] == ["Mancozeb"]
    assert client.get(f"{API}/inventory/items?sort_by=password", headers=c["admin"]).status_code == 400
    d = ok(client.get(f"{API}/inventory/items/{iid}", headers=c["owner"]))
    assert len(d["recent_transactions"]) == 1 and d["recent_transactions"][0]["transaction_type"] == "STOCK_IN"
    u = ok(client.put(f"{API}/inventory/items/{iid}", headers=c["admin"], json={"reorder_level": 30, "current_quantity": 99999, "average_unit_cost": 1}))
    assert u["reorder_level"] == 30 and u["current_quantity"] == 100 and u["average_unit_cost"] == 50                           # quantity/cost cannot be edited
    assert client.put(f"{API}/inventory/items/{iid}", headers=c["admin"], json={"unit_of_measure": "L"}).status_code == 409
    assert client.put(f"{API}/inventory/items/{iid}", headers=c["admin"], json={}).status_code == 400
    assert client.put(f"{API}/inventory/items/{iid}", headers=c["owner"], json={"reorder_level": 1}).status_code == 403
    assert client.delete(f"{API}/inventory/items/{iid}", headers=c["admin"]).status_code == 409                                # stock on hand
    empty = mkitem_api(client, c, "Unused item")
    assert client.delete(f"{API}/inventory/items/{empty['item_id']}", headers=c["admin"]).status_code == 200
    assert client.get(f"{API}/inventory/items/{empty['item_id']}", headers=c["admin"]).status_code == 404
    other = ctx(client, auth)
    assert client.get(f"{API}/inventory/items/{iid}", headers=other["admin"]).status_code == 403
    assert client.get(f"{API}/inventory/items?farm_id={c['farm']}", headers=other["admin"]).status_code == 403


def test_stock_in_average_cost_expiry_and_rules(client, auth, app):
    c = ctx(client, auth)
    it = mkitem_api(client, c, "Urea", reorder=0)
    iid = it["item_id"]
    sup = ok(client.post(f"{API}/inventory/suppliers", headers=c["admin"], json={"farm_id": c["farm"], "supplier_name": "AgroVet Ltd", "phone_number": "+254700111222", "county_id": 32}), 201)
    a = tx(client, c, item_id=iid, transaction_type="STOCK_IN", quantity=10, unit_cost=100, supplier_id=sup["supplier_id"], reference_number="INV-001", expiry_date="2030-06-01")
    assert a["balance_after"] == 10 and a["supplier_name"] == "AgroVet Ltd" and a["item"]["expiry_date"] == "2030-06-01"
    b = tx(client, c, item_id=iid, transaction_type="STOCK_IN", quantity=10, unit_cost=200, expiry_date="2029-01-31")
    assert b["item"]["average_unit_cost"] == 150 and b["item"]["current_quantity"] == 20 and b["item"]["expiry_date"] == "2029-01-31"     # earliest expiry wins
    assert tx(client, c, item_id=iid, transaction_type="STOCK_IN", quantity=1, unit_cost=1, expiry_date="2031-01-01")["item"]["expiry_date"] == "2029-01-31"
    base = dict(item_id=iid, transaction_type="STOCK_IN", quantity=1, unit_cost=100)
    assert tx(client, c, expect=409, **{**base, "reference_number": "INV-001"})["success"] is False                              # duplicate reference
    for bad in ({"unit_cost": None}, {"quantity": 0}, {"quantity": -1}, {"transaction_date": (nairobi_today() + timedelta(days=1)).isoformat()},
                {"supplier_id": str(uuid.uuid4())}, {"item_id": str(uuid.uuid4())}, {"expiry_date": "2000-01-01"}, {"transaction_type": "SELL"}):
        body = {**base, **bad}
        r = client.post(f"{API}/inventory/transactions", headers=c["admin"], json={"farm_id": c["farm"], **{k: v for k, v in body.items() if v is not None}})
        assert r.status_code in (404, 422), (bad, r.status_code, r.get_json())
    for who in ("owner", "agro"):
        assert tx(client, c, who=who, expect=403, **base)["success"] is False
    assert recon(app, iid) == 0
    sups = ok(client.get(f"{API}/inventory/suppliers?farm_id={c['farm']}", headers=c["owner"]))
    assert len(sups) == 1
    assert client.post(f"{API}/inventory/suppliers", headers=c["admin"], json={"farm_id": c["farm"], "supplier_name": "AgroVet Ltd"}).status_code == 409
    assert ok(client.put(f"{API}/inventory/suppliers/{sup['supplier_id']}", headers=c["admin"], json={"contact_person": "Mary"}))["contact_person"] == "Mary"
    assert client.post(f"{API}/inventory/suppliers", headers=c["owner"], json={"farm_id": c["farm"], "supplier_name": "Nope"}).status_code == 403


def test_stock_out_never_negative_and_low_stock_notification(client, auth, app):
    c = ctx(client, auth)
    iid = mkitem_api(client, c, "Copper", 10, 40, reorder=5)["item_id"]
    out = lambda q, **kw: tx(client, c, item_id=iid, transaction_type="STOCK_OUT", quantity=q, remarks="Issued to field team", **kw)
    assert tx(client, c, expect=422, item_id=iid, transaction_type="STOCK_OUT", quantity=1)["success"] is False                    # purpose required
    r = tx(client, c, expect=422, item_id=iid, transaction_type="STOCK_OUT", quantity=10.001, remarks="x")
    assert "Insufficient stock" in r["message"] and item_state(app, iid)["q"] == 10
    assert out(3)["balance_after"] == 7 and sql(app, "SELECT COUNT(*) AS n FROM notifications WHERE related_id = %s", (iid,))[0]["n"] == 0
    out(3)                                                                                                                          # 7 -> 4 crosses the reorder level of 5
    notes = sql(app, "SELECT user_id, notification_type, priority FROM notifications WHERE related_id = %s", (iid,))
    assert {(n["user_id"], n["notification_type"]) for n in notes} == {(c["admin_id"], "LOW_STOCK"), (sql(app, "SELECT owner_user_id AS o FROM farms WHERE farm_id=%s", (c["farm"],))[0]["o"], "LOW_STOCK")}
    out(1)
    assert sql(app, "SELECT COUNT(*) AS n FROM notifications WHERE related_id = %s", (iid,))[0]["n"] == 2                          # no repeat while already below
    cyc = mkcycle(client, c)["cycle_id"]
    t = out(1, cycle_id=cyc)
    assert t["cycle_id"] == cyc and t["unit_cost"] == 40 and t["quantity_delta"] == -1
    assert tx(client, c, expect=422, item_id=iid, transaction_type="STOCK_OUT", quantity=1, remarks="x", cycle_id=str(uuid.uuid4()))["success"] is False
    assert tx(client, c, who="agro", expect=403, item_id=iid, transaction_type="STOCK_OUT", quantity=1, remarks="x")["success"] is False
    assert recon(app, iid) == 0
    # the scheduled job reports the item once a day
    from app.services.alert_service import generate_inventory_alerts
    with app.app_context():
        generate_inventory_alerts()
    assert sql(app, "SELECT COUNT(*) AS n FROM notifications WHERE related_id = %s", (iid,))[0]["n"] == 2                          # already notified today by the movement itself: no duplicate


def test_concurrent_issues_cannot_overdraw(client, auth, app):
    c = ctx(client, auth)
    iid = mkitem_api(client, c, "Scarce input", 10, 5)["item_id"]
    results = []
    def worker():
        cl = app.test_client()
        r = cl.post(f"{API}/inventory/transactions", headers=c["admin"], json={"farm_id": c["farm"], "item_id": iid, "transaction_type": "STOCK_OUT", "quantity": 6, "remarks": "race"})
        results.append(r.status_code)
    threads = [threading.Thread(target=worker) for _ in range(4)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert sorted(results) == [201, 422, 422, 422]
    assert item_state(app, iid)["q"] == 4 and recon(app, iid) == 0


def test_return_rules(client, auth, app):
    c = ctx(client, auth)
    iid = mkitem_api(client, c, "Seed", 50, 30)["item_id"]
    other = mkitem_api(client, c, "Other", 5, 10)["item_id"]
    out = tx(client, c, item_id=iid, transaction_type="STOCK_OUT", quantity=20, remarks="Issued")
    tx(client, c, item_id=iid, transaction_type="STOCK_IN", quantity=50, unit_cost=60)                       # average moves to 45
    assert item_state(app, iid)["c"] == Decimal("48.75")                                                # (30 x 30 + 50 x 60) / 80
    r = tx(client, c, item_id=iid, transaction_type="RETURN", quantity=5, linked_transaction_id=out["transaction_id"])
    assert r["unit_cost"] == 30 and r["quantity_delta"] == 5 and r["item"]["current_quantity"] == 85                # returned at the ORIGINAL cost
    assert round(float(r["item"]["average_unit_cost"]), 4) == round((80 * 48.75 + 5 * 30) / 85, 4)
    assert tx(client, c, expect=422, item_id=iid, transaction_type="RETURN", quantity=16, linked_transaction_id=out["transaction_id"])["success"] is False    # only 15 left to return
    tx(client, c, item_id=iid, transaction_type="RETURN", quantity=15, linked_transaction_id=out["transaction_id"])
    assert tx(client, c, expect=422, item_id=iid, transaction_type="RETURN", quantity=1, linked_transaction_id=out["transaction_id"])["success"] is False
    assert tx(client, c, expect=422, item_id=other, transaction_type="RETURN", quantity=1, linked_transaction_id=out["transaction_id"])["success"] is False   # wrong item
    assert tx(client, c, expect=422, item_id=iid, transaction_type="RETURN", quantity=1)["success"] is False
    assert recon(app, iid) == 0


def test_adjustments_need_authority_and_reason(client, auth, app):
    c = ctx(client, auth)
    iid = mkitem_api(client, c, "Lime", 10, 20)["item_id"]
    body = dict(item_id=iid, transaction_type="ADJUSTMENT", quantity=3, direction="DECREASE", reason="Stock-take difference")
    assert tx(client, c, who="admin", expect=403, **body)["success"] is False                                  # only holders of inventory.adjust (OWNER)
    assert tx(client, c, who="agro", expect=403, **body)["success"] is False
    d = tx(client, c, who="owner", **body)
    assert d["quantity_delta"] == -3 and d["adjustment_reason"] == "Stock-take difference" and d["approved_by"] == d["recorded_by"] and d["item"]["current_quantity"] == 7
    assert tx(client, c, who="owner", item_id=iid, transaction_type="ADJUSTMENT", quantity=2, direction="INCREASE", reason="Found in old store")["item"]["current_quantity"] == 9
    for bad in ({"reason": None}, {"direction": None}, {"quantity": 50}, {"direction": "SIDEWAYS"}):
        b = {**body, **bad}
        r = client.post(f"{API}/inventory/transactions", headers=c["owner"], json={"farm_id": c["farm"], **{k: v for k, v in b.items() if v is not None}})
        assert r.status_code == 422, (bad, r.get_json())
    assert item_state(app, iid)["q"] == 9 and recon(app, iid) == 0
    a = sql(app, "SELECT action, module_name FROM audit_logs WHERE farm_id = %s AND action = 'STOCK_ADJUSTMENT'", (c["farm"],))
    assert len(a) == 2


def test_transfer_between_farms(client, auth, app):
    c1, c2 = ctx(client, auth), ctx(client, auth)
    both, creds = mkuser(client, auth, "ADMIN", [c1["farm"], c2["farm"]])
    h = bearer(client, creds, PW2)
    iid = mkitem_api(client, c1, "Knapsack sprayer fluid", 40, 25, brand_name="Acme")["item_id"]
    body = dict(farm_id=c1["farm"], item_id=iid, transaction_type="STOCK_TRANSFER", quantity=15, destination_farm_id=c2["farm"])
    assert tx(client, c1, who=c1["admin"], expect=403, **{k: v for k, v in body.items() if k != "farm_id"})["success"] is False         # admin of only one farm
    d = tx(client, c1, who=h, **{k: v for k, v in body.items() if k != "farm_id"})
    assert d["item"]["current_quantity"] == 25 and d["destination_farm_id"] == c2["farm"]
    dest = ok(client.get(f"{API}/inventory/items/{d['destination_item_id']}", headers=h))
    assert dest["farm_id"] == c2["farm"] and dest["current_quantity"] == 15 and dest["average_unit_cost"] == 25 and dest["item_name"] == "Knapsack sprayer fluid" and dest["brand_name"] == "Acme"
    assert dest["recent_transactions"][0]["linked_transaction_id"] == d["transaction_id"]
    d2 = tx(client, c1, who=h, **{k: v for k, v in body.items() if k != "farm_id"})
    assert d2["destination_item_id"] == d["destination_item_id"]                                                  # same destination item reused
    assert ok(client.get(f"{API}/inventory/items/{d['destination_item_id']}", headers=h))["current_quantity"] == 30
    assert tx(client, c1, who=h, expect=422, **{**{k: v for k, v in body.items() if k != "farm_id"}, "quantity": 500})["success"] is False
    assert tx(client, c1, who=h, expect=422, **{**{k: v for k, v in body.items() if k != "farm_id"}, "destination_farm_id": c1["farm"]})["success"] is False
    assert recon(app, iid) == 0 and recon(app, d["destination_item_id"]) == 0


def test_history_listing_alerts_and_summary(client, auth, app):
    c = ctx(client, auth)
    soon = (nairobi_today() + timedelta(days=10)).isoformat()
    past = (nairobi_today() - timedelta(days=3)).isoformat()
    a = mkitem_api(client, c, "Fungicide A", 5, 800, reorder=10, category_id=4)["item_id"]
    b = mkitem_api(client, c, "Seed B", 100, 20, reorder=10, category_id=6)["item_id"]
    cc = mkitem_api(client, c, "Herbicide C", reorder=1, category_id=5)["item_id"]
    tx(client, c, item_id=b, transaction_type="STOCK_IN", quantity=1, unit_cost=20, expiry_date=soon)
    tx(client, c, item_id=a, transaction_type="STOCK_IN", quantity=1, unit_cost=800)
    from app.database.db_helpers import execute
    with app.app_context():
        execute("UPDATE inventory_items SET expiry_date = %s WHERE item_id = %s", (past, a))
    low = client.get(f"{API}/inventory/low-stock?farm_id={c['farm']}", headers=c["admin"]).get_json()
    assert {i["item_name"] for i in low["data"]} == {"Fungicide A", "Herbicide C"} and low["meta"]["total"] == 2
    ex = client.get(f"{API}/inventory/expiring?farm_id={c['farm']}&days=30", headers=c["owner"]).get_json()
    assert [(i["item_name"], i["expired"]) for i in ex["data"]] == [("Fungicide A", True), ("Seed B", False)] and ex["meta"]["already_expired"] == 1
    assert [i["item_name"] for i in ok(client.get(f"{API}/inventory/expiring?farm_id={c['farm']}&days=5", headers=c["owner"]))] == ["Fungicide A"]
    assert client.get(f"{API}/inventory/expiring?days=abc", headers=c["owner"]).status_code == 400
    s = ok(client.get(f"{API}/inventory/stock-summary?farm_id={c['farm']}", headers=c["owner"]))
    assert s["total_items"] == 3 and s["total_value"] == 6 * 800 + 101 * 20 and s["low_stock_items"] == 2 and s["out_of_stock_items"] == 1 and s["expiring_items"] == 2
    assert {x["category_name"]: x["stock_value"] for x in s["by_category"]} == {"Fungicides": 4800, "Seeds": 2020, "Herbicides": 0}
    assert client.get(f"{API}/inventory/stock-summary", headers=c["agro"]).status_code == 403
    hist = client.get(f"{API}/inventory/items/{b}/history", headers=c["admin"]).get_json()
    assert [t["balance_after"] for t in hist["data"]] == [101, 100] and hist["meta"]["item"]["item_name"] == "Seed B"
    lst = ok(client.get(f"{API}/inventory/transactions?farm_id={c['farm']}&type=STOCK_IN&item_id={b}", headers=c["owner"]))
    assert len(lst) == 2 and ok(client.get(f"{API}/inventory/transactions?farm_id={c['farm']}&date_from={(nairobi_today() + timedelta(days=1)).isoformat()}", headers=c["owner"])) == []
    assert client.get(f"{API}/inventory/transactions?type=BOGUS", headers=c["owner"]).status_code == 400
    assert client.get(f"{API}/inventory/transactions?farm_id={ctx(client, auth)['farm']}", headers=c["admin"]).status_code == 403
    from app.services.alert_service import generate_inventory_alerts
    with app.app_context():
        r1 = generate_inventory_alerts()
        r2 = generate_inventory_alerts()
    assert r1["low_stock"] >= 2 and r1["expiring"] >= 2 and r2 == {"low_stock": 0, "expiring": 0}                           # once per day


# ====================================================================== harvests and sales
def mkharvest(client, c, cid, qty=1000, who="agro", expect=201, **kw):
    body = {"cycle_id": cid, "harvest_date": day(2), "quantity_harvested": qty}
    body.update(kw)
    r = client.post(f"{API}/harvests", headers=c[who], json=body)
    assert r.status_code == expect, r.get_json()
    return r.get_json()["data"] if expect < 300 else r.get_json()


def sale(client, c, hid, qty, price=60, who="admin", expect=201, **kw):
    r = client.post(f"{API}/harvests/{hid}/sales", headers=c[who], json={"customer_name": "Wakulima Market", "quantity_sold": qty, "selling_price_per_unit": price, **kw})
    assert r.status_code == expect, r.get_json()
    return r.get_json()["data"] if expect < 300 else r.get_json()


def test_harvest_recording_rules(client, auth, app):
    c = ctx(client, auth)
    cy = mkcycle(client, c)
    cid = cy["cycle_id"]
    h = mkharvest(client, c, cid, 1000, grade_a_quantity=600, grade_b_quantity=250, grade_c_quantity=100, rejected_quantity=50, harvesting_labour_cost=2000, quality_notes="Good colour")
    assert h["unit"] == "KG" and h["quantity_kg"] == 1000 and h["saleable_quantity"] == 950 and h["crop_name"] == "Tomatoes" and h["recorded_by_name"]
    assert "quantity_sold" not in h and "quantity_available" not in h                                   # agronomists do not see sales information
    assert ok(client.get(f"{API}/crop-cycles/{cid}", headers=c["owner"]))["cycle_status"] == "HARVESTING"   # first harvest moves the cycle on
    tonne = mkharvest(client, c, cid, 1.5, unit="tonne", harvest_date=day(1))
    assert tonne["unit"] == "TONNE" and tonne["quantity_kg"] == 1500
    assert mkharvest(client, c, cid, 20, expect=422, unit="CRATE")["errors"][0]["field"] == "quantity_kg"   # not convertible: weight needed
    crate = mkharvest(client, c, cid, 20, unit="crate", quantity_kg=400)
    assert crate["quantity_kg"] == 400
    for bad in ({"grade_a_quantity": 900, "grade_b_quantity": 200}, {"harvest_date": (nairobi_today() + timedelta(days=1)).isoformat()}, {"harvest_date": day(60)},
                {"quantity_harvested": 0}, {"unit": "parsec"}, {"rejected_quantity": -1}):
        assert mkharvest(client, c, cid, 100, expect=422, **bad)["success"] is False, bad
    assert mkharvest(client, c, cid, 100, who="admin", expect=403)["success"] is False
    assert mkharvest(client, c, cid, 100, who="owner", expect=403)["success"] is False
    planned = mkcycle(client, c, crop_id=5, area=1, planting_date=(nairobi_today() + timedelta(days=5)).isoformat())
    assert mkharvest(client, c, planned["cycle_id"], 5, expect=409)["success"] is False
    lst = client.get(f"{API}/crop-cycles/{cid}/harvests", headers=c["agro"]).get_json()
    assert lst["meta"]["total"] == 3 and lst["meta"]["summary"]["sessions"] == 3 and lst["meta"]["summary"]["total_kg"] == 2900
    assert lst["meta"]["summary"]["grade_a_kg"] == 600 and lst["meta"]["summary"]["rejected_kg"] == 50
    assert ok(client.get(f"{API}/harvests/{h['harvest_id']}", headers=c["admin"]))["quantity_available"] == 950                  # admin sees sales fields
    assert client.get(f"{API}/harvests/{h['harvest_id']}", headers=ctx(client, auth)["agro"]).status_code == 403
    assert client.get(f"{API}/harvests?farm_id={ctx(client, auth)['farm']}", headers=c["agro"]).status_code == 403
    assert [x["harvest_id"] for x in ok(client.get(f"{API}/harvests?cycle_id={cid}&date_from={day(1)}", headers=c["owner"]))] == [tonne["harvest_id"]]
    p = upload(client, c["agro"], "HARVEST", h["harvest_id"])
    assert p.status_code == 201
    assert len(ok(client.get(f"{API}/harvests/{h['harvest_id']}", headers=c["owner"]))["files"]) == 1


def test_harvest_update_delete_and_sold_floor(client, auth, app):
    c = ctx(client, auth)
    cid = mkcycle(client, c)["cycle_id"]
    other, oc = mkuser(client, auth, "AGRONOMIST", [c["farm"]])
    colleague = bearer(client, oc, PW2)
    h = mkharvest(client, c, cid, 1000, rejected_quantity=100)
    hid = h["harvest_id"]
    assert client.put(f"{API}/harvests/{hid}", headers=colleague, json={"remarks": "x"}).status_code == 403                  # not their record
    assert client.put(f"{API}/harvests/{hid}", headers=c["owner"], json={"remarks": "x"}).status_code == 403
    assert ok(client.put(f"{API}/harvests/{hid}", headers=c["agro"], json={"quality_notes": "Re-sorted"}))["quality_notes"] == "Re-sorted"
    assert ok(client.put(f"{API}/harvests/{hid}", headers=c["admin"], json={"quantity_harvested": 1100}))["quantity_kg"] == 1100      # admin correction, kg recomputed
    s = sale(client, c, hid, 700)
    assert client.put(f"{API}/harvests/{hid}", headers=c["agro"], json={"quantity_harvested": 700}).status_code == 422          # saleable 600 < sold 700
    assert client.put(f"{API}/harvests/{hid}", headers=c["agro"], json={"rejected_quantity": 500}).status_code == 422
    assert client.put(f"{API}/harvests/{hid}", headers=c["agro"], json={"unit": "TONNE"}).status_code == 409
    assert client.put(f"{API}/harvests/{hid}", headers=c["agro"], json={"grade_a_quantity": 5000}).status_code == 422
    assert client.delete(f"{API}/harvests/{hid}", headers=c["agro"]).status_code == 409                                         # has sales
    ok(client.delete(f"{API}/harvests/{hid}/sales/{s['sale_id']}", headers=c["admin"]))
    assert client.delete(f"{API}/harvests/{hid}", headers=colleague).status_code == 403
    assert client.delete(f"{API}/harvests/{hid}", headers=c["agro"]).status_code == 200
    assert client.get(f"{API}/harvests/{hid}", headers=c["agro"]).status_code == 404
    assert sql(app, "SELECT COUNT(*) AS n FROM v_cycle_harvest_summary WHERE cycle_id = %s", (cid,))[0]["n"] == 0


def test_sales_partial_oversell_payments_and_revenue(client, auth, app):
    c = ctx(client, auth)
    cid = mkcycle(client, c)["cycle_id"]
    h = mkharvest(client, c, cid, 1000, rejected_quantity=100)
    hid = h["harvest_id"]
    s1 = sale(client, c, hid, 400, 60, amount_received=24000, payment_method="mpesa", customer_phone="0712345678")
    assert s1["total_amount"] == 24000 and s1["payment_status"] == "PAID" and s1["quantity_available_after"] == 500 and s1["payment_method"] == "MPESA"
    s2 = sale(client, c, hid, 300, 55.5, amount_received=5000)
    assert s2["total_amount"] == 16650 and s2["payment_status"] == "PARTIAL" and s2["amount_outstanding"] == 11650
    s3 = sale(client, c, hid, 100, 50)
    assert s3["payment_status"] == "PENDING"
    r = sale(client, c, hid, 100.001, expect=422)
    assert r["message"].startswith("Only 100 KG is still available") and "harvested 1000" in r["message"]
    sale(client, c, hid, 100, 50)                                                                                                # exactly what is left
    assert sale(client, c, hid, 0.001, expect=422)["success"] is False
    revs = sql(app, "SELECT sale_id, total_amount, payment_status, revenue_source, cycle_id, harvest_id FROM farm_revenue WHERE harvest_id = %s AND deleted_at IS NULL", (hid,))
    assert len(revs) == 4 and {r["revenue_source"] for r in revs} == {"CROP_SALE"} and sum(r["total_amount"] for r in revs) == 24000 + 16650 + 5000 + 5000
    assert all(r["cycle_id"] == cid for r in revs)
    lst = client.get(f"{API}/harvests/{hid}/sales", headers=c["owner"]).get_json()
    t = lst["meta"]["totals"]
    assert len(lst["data"]) == 4 and t["quantity_sold"] == 900 and t["quantity_available"] == 0 and t["revenue"] == 50650 and t["outstanding"] == 50650 - 24000 - 5000
    # payments
    p = ok(client.patch(f"{API}/harvests/{hid}/sales/{s3['sale_id']}/payment", headers=c["admin"], json={"amount_received": 5000, "payment_method": "bank_transfer"}))
    assert p["payment_status"] == "PAID" and p["payment_method"] == "BANK_TRANSFER"
    assert sql(app, "SELECT payment_status FROM farm_revenue WHERE sale_id = %s", (s3["sale_id"],))[0]["payment_status"] == "PAID"
    assert client.patch(f"{API}/harvests/{hid}/sales/{s3['sale_id']}/payment", headers=c["admin"], json={"amount_received": 5000.01}).status_code == 422
    # cancelling frees the quantity and removes the revenue entry (no double count)
    ok(client.delete(f"{API}/harvests/{hid}/sales/{s1['sale_id']}", headers=c["admin"]))
    assert client.delete(f"{API}/harvests/{hid}/sales/{s1['sale_id']}", headers=c["admin"]).status_code == 404
    assert sql(app, "SELECT COUNT(*) AS n FROM farm_revenue WHERE sale_id = %s AND deleted_at IS NULL", (s1["sale_id"],))[0]["n"] == 0
    assert sale(client, c, hid, 400, 60)["quantity_available_after"] == 0
    assert client.patch(f"{API}/harvests/{hid}/sales/{s1['sale_id']}/payment", headers=c["admin"], json={"amount_received": 1}).status_code == 409
    # roles & validation
    assert sale(client, c, hid, 1, who="agro", expect=403)["success"] is False
    assert sale(client, c, hid, 1, who="owner", expect=403)["success"] is False
    assert client.get(f"{API}/harvests/{hid}/sales", headers=c["agro"]).status_code == 403                                      # agronomists never see sales
    h2 = mkharvest(client, c, cid, 50)
    for bad in ({"sale_date": day(10)}, {"sale_date": (nairobi_today() + timedelta(days=1)).isoformat()}, {"amount_received": 99999999}, {"selling_price_per_unit": -1}, {"customer_name": ""}):
        assert sale(client, c, h2["harvest_id"], 5, expect=422, **bad)["success"] is False, bad
    assert sale(client, ctx(client, auth), h2["harvest_id"], 5, expect=403)["success"] is False


def test_database_trigger_blocks_oversell_even_without_the_api(client, auth, app):
    import pymysql
    from app.database.db_helpers import execute, new_uuid
    c = ctx(client, auth)
    cid = mkcycle(client, c)["cycle_id"]
    h = mkharvest(client, c, cid, 100)
    sale(client, c, h["harvest_id"], 90)
    with app.app_context():
        owner = sql(app, "SELECT owner_user_id AS o FROM farms WHERE farm_id = %s", (c["farm"],))[0]["o"]
        with pytest.raises(pymysql.err.MySQLError) as e:
            execute("INSERT INTO harvest_sales (sale_id, harvest_id, unit, customer_name, quantity_sold, selling_price_per_unit, sale_date, recorded_by) VALUES (%s,%s,'KG','X',11,1,CURDATE(),%s)",
                    (new_uuid(), h["harvest_id"], owner))
        assert "exceeds saleable" in str(e.value)


# ====================================================================== expenses & revenue
def test_expense_rules_and_double_counting_guards(client, auth, app):
    c = ctx(client, auth)
    cid = mkcycle(client, c)["cycle_id"]
    base = {"farm_id": c["farm"], "expense_description": "Transport of produce to market", "amount": 3500, "payment_date": day(1)}
    post = lambda who="admin", **kw: client.post(f"{API}/expenses", headers=c[who], json={**base, **kw})
    cats = ok(client.get(f"{API}/expense-categories", headers=c["owner"]))
    assert {x["category_code"]: x["is_inventory_backed"] for x in cats}["SEEDS"] == 1
    direct = ok(post(category="transport", cycle_id=cid, payment_method="mpesa", reference_number="MP123"), 201)
    assert direct["expense_type"] == "DIRECT" and direct["category_name"] == "Transport" and direct["cycle_name"] and direct["payment_method"] == "MPESA"
    over = ok(post(category="ADMINISTRATION", expense_description="Office rent"), 201)
    assert over["expense_type"] == "OVERHEAD" and over["cycle_id"] is None
    for code in ("SEEDS", "FERTILIZERS", "CHEMICALS", "PACKAGING"):
        r = post(category=code)
        assert r.status_code == 422 and "inventory" in r.get_json()["errors"][0]["message"], code                   # would be counted twice
        assert post(category=code, cycle_id=cid).status_code == 422
    for code in ("LABOUR", "HARVESTING", "LAND_PREP", "IRRIGATION"):
        assert post(category=code, cycle_id=cid).status_code == 422, code                                               # belongs on the production/harvest record
    assert ok(post(category="LABOUR", expense_description="Permanent staff salaries"), 201)["expense_type"] == "OVERHEAD"   # overhead labour is fine
    assert post(category="NOPE").status_code == 422 and post().status_code == 422
    assert post(category="TRANSPORT", payment_date=(nairobi_today() + timedelta(days=1)).isoformat()).status_code == 422
    assert post(category="TRANSPORT", cycle_id=str(uuid.uuid4())).status_code == 422
    assert post(category="TRANSPORT", cycle_id=mkcycle(client, ctx(client, auth))["cycle_id"]).status_code == 422          # cycle of another farm
    assert post(category="TRANSPORT", block_id=str(uuid.uuid4())).status_code == 422
    assert post(category="TRANSPORT", amount=0).status_code == 422
    assert post(who="agro", category="TRANSPORT").status_code == 403 and post(who="owner", category="TRANSPORT").status_code == 403
    assert client.get(f"{API}/expenses", headers=c["agro"]).status_code == 403
    lst = client.get(f"{API}/expenses?farm_id={c['farm']}", headers=c["owner"]).get_json()
    assert lst["meta"]["total"] == 3 and lst["meta"]["summary"] == {"total": 3500 * 3, "direct": 3500, "overhead": 7000}
    assert [e["expense_id"] for e in ok(client.get(f"{API}/expenses?farm_id={c['farm']}&type=DIRECT&category=transport", headers=c["admin"]))] == [direct["expense_id"]]
    assert [e["expense_id"] for e in ok(client.get(f"{API}/expenses?farm_id={c['farm']}&q=MP123", headers=c["admin"]))] == [direct["expense_id"]]
    assert client.get(f"{API}/expenses?farm_id={ctx(client, auth)['farm']}", headers=c["admin"]).status_code == 403
    # update: direct -> overhead; cannot move into a protected category
    eid = direct["expense_id"]
    u = ok(client.put(f"{API}/expenses/{eid}", headers=c["admin"], json={"cycle_id": None, "amount": 4000}))
    assert u["expense_type"] == "OVERHEAD" and u["amount"] == 4000 and u["cycle_id"] is None
    assert client.put(f"{API}/expenses/{eid}", headers=c["admin"], json={"category": "SEEDS"}).status_code == 422
    assert client.put(f"{API}/expenses/{eid}", headers=c["admin"], json={"cycle_id": cid, "category": "LABOUR"}).status_code == 422
    assert ok(client.put(f"{API}/expenses/{eid}", headers=c["admin"], json={"cycle_id": cid}))["expense_type"] == "DIRECT"
    assert client.put(f"{API}/expenses/{eid}", headers=c["owner"], json={"amount": 1}).status_code == 403
    # receipt
    up = upload(client, c["admin"], "EXPENSE_RECEIPT", eid, data=b"%PDF-1.4 receipt", name="receipt.pdf")
    assert up.status_code == 201
    up2 = upload(client, c["admin"], "EXPENSE_RECEIPT", eid)
    assert ok(client.get(f"{API}/expenses/{eid}", headers=c["owner"]))["receipt_image"].endswith(".png") and len(ok(client.get(f"{API}/expenses/{eid}", headers=c["owner"]))["files"]) == 2
    assert upload(client, c["agro"], "EXPENSE_RECEIPT", eid).status_code == 403
    ok(client.delete(f"{API}/expenses/{over['expense_id']}", headers=c["admin"]))
    assert client.get(f"{API}/expenses/{over['expense_id']}", headers=c["admin"]).status_code == 404
    assert client.get(f"{API}/expenses?farm_id={c['farm']}", headers=c["admin"]).get_json()["meta"]["total"] == 2


def test_revenue_endpoints(client, auth):
    c = ctx(client, auth)
    cid = mkcycle(client, c)["cycle_id"]
    post = lambda who="admin", **kw: client.post(f"{API}/revenue", headers=c[who], json={"farm_id": c["farm"], "transaction_date": day(1), **kw})
    r = post(revenue_source="CROP_SALE", total_amount=100)
    assert r.status_code == 422 and "harvests" in r.get_json()["errors"][0]["message"]
    a = ok(post(revenue_source="byproduct_sale", description="Tomato seedlings", quantity=200, unit_price=15, cycle_id=cid), 201)
    assert a["total_amount"] == 3000 and a["revenue_source"] == "BYPRODUCT_SALE" and a["payment_status"] == "PAID"
    g = ok(post(revenue_source="GRANT_SUBSIDY", total_amount=50000, description="County input subsidy", payment_status="PENDING"), 201)
    assert g["cycle_id"] is None
    assert post(revenue_source="OTHER", quantity=2, unit_price=10, total_amount=99).status_code == 422
    assert post(revenue_source="OTHER").status_code == 422
    assert post(revenue_source="OTHER", total_amount=-5).status_code == 422
    assert post(revenue_source="OTHER", total_amount=5, transaction_date=(nairobi_today() + timedelta(days=1)).isoformat()).status_code == 422
    assert post(revenue_source="OTHER", total_amount=5, cycle_id=mkcycle(client, ctx(client, auth))["cycle_id"]).status_code == 422
    assert post(who="owner", revenue_source="OTHER", total_amount=5).status_code == 403 and post(who="agro", revenue_source="OTHER", total_amount=5).status_code == 403
    lst = client.get(f"{API}/revenue?farm_id={c['farm']}", headers=c["owner"]).get_json()
    assert lst["meta"]["total"] == 2 and lst["meta"]["summary"]["total"] == 53000
    assert [x["revenue_id"] for x in ok(client.get(f"{API}/revenue?farm_id={c['farm']}&source=GRANT_SUBSIDY&payment_status=PENDING", headers=c["admin"]))] == [g["revenue_id"]]
    assert client.get(f"{API}/revenue", headers=c["agro"]).status_code == 403


# ====================================================================== financial summaries
def build_financials(client, auth, app):
    """One cycle: costs 1700 (inputs 500 + labour 300 + equipment 200 + direct transport 500 + harvest labour 200), revenue 25000, overhead 2000."""
    c = ctx(client, auth)
    cid = mkcycle(client, c, area=5, expected_yield=1250)["cycle_id"]
    item = mkitem(app, c, "CAN", 100, 50)
    r = rec(client, c, cid, labour_cost=300, equipment_cost=200, inputs=[{"inventory_item_id": item, "quantity_used": 10}], submit=True)
    ok(client.post(f"{API}/production-records/{r['record_id']}/approve", headers=c["admin"], json={}))
    rec(client, c, cid, activity="SPRAYING", labour_cost=999, submit=True)                          # awaiting approval: must NOT count
    ok(client.post(f"{API}/expenses", headers=c["admin"], json={"farm_id": c["farm"], "category": "TRANSPORT", "cycle_id": cid, "expense_description": "Transport", "amount": 500, "payment_date": day(1)}), 201)
    ok(client.post(f"{API}/expenses", headers=c["admin"], json={"farm_id": c["farm"], "category": "ADMINISTRATION", "expense_description": "Office", "amount": 2000, "payment_date": day(1)}), 201)
    h = mkharvest(client, c, cid, 1000, harvesting_labour_cost=200)
    sale(client, c, h["harvest_id"], 400, 60, amount_received=10000)
    ok(client.post(f"{API}/revenue", headers=c["admin"], json={"farm_id": c["farm"], "revenue_source": "BYPRODUCT_SALE", "total_amount": 1000, "transaction_date": day(1), "cycle_id": cid}), 201)
    return c, cid


def test_financial_summary_numbers(client, auth, app):
    c, cid = build_financials(client, auth, app)
    s = ok(client.get(f"{API}/financial/summary?farm_id={c['farm']}", headers=c["owner"]))
    assert s["revenue"]["total"] == 25000 and s["revenue"]["receivables_outstanding"] == 14000
    assert {x["source"]: x["amount"] for x in s["revenue"]["by_source"]} == {"CROP_SALE": 24000, "BYPRODUCT_SALE": 1000}
    assert s["direct_costs"]["total"] == 1700
    assert {x["category_code"]: x["amount"] for x in s["direct_costs"]["by_category"]} == {"FERTILIZERS": 500, "LABOUR": 300, "MACHINERY": 200, "TRANSPORT": 500, "HARVESTING": 200}
    assert {x["source"]: x["amount"] for x in s["direct_costs"]["by_source"]} == {"INPUT_CONSUMED": 500, "ACTIVITY_LABOUR": 300, "ACTIVITY_EQUIPMENT": 200, "DIRECT_EXPENSE": 500, "HARVEST_LABOUR": 200}
    assert s["overheads"]["total"] == 2000 and s["gross_profit"] == 23300 and s["net_profit"] == 21300
    assert s["gross_margin_pct"] == 93.2 and s["net_margin_pct"] == 85.2
    m = s["metrics"]
    assert m["planted_area_acres"] == 5 and m["cost_per_acre"] == 340 and m["revenue_per_acre"] == 5000 and m["harvest_kg"] == 1000 and m["cost_per_kg"] == 1.7 and m["revenue_per_kg"] == 25
    assert len(s["monthly"]) == 1 and s["monthly"][0]["net_profit"] == 21300 and s["period"]["financial_year"] is None
    # the unapproved record's 999 is not in any total; once approved it is
    assert sql(app, "SELECT COALESCE(SUM(amount),0) AS a FROM v_cycle_cost_lines WHERE cycle_id = %s", (cid,))[0]["a"] == 1700
    # same numbers for the admin, none for the agronomist
    assert ok(client.get(f"{API}/financial/summary?farm_id={c['farm']}", headers=c["admin"]))["net_profit"] == 21300
    assert client.get(f"{API}/financial/summary?farm_id={c['farm']}", headers=c["agro"]).status_code == 403
    assert client.get(f"{API}/financial/summary?farm_id={ctx(client, auth)['farm']}", headers=c["admin"]).status_code == 403


def test_financial_filters_and_allocation(client, auth, app):
    c, cid = build_financials(client, auth, app)
    q = f"farm_id={c['farm']}"
    empty = ok(client.get(f"{API}/financial/summary?{q}&date_from={(nairobi_today() + timedelta(days=1)).isoformat()}", headers=c["owner"]))
    assert empty["revenue"]["total"] == 0 and empty["gross_profit"] == 0 and empty["gross_margin_pct"] is None and empty["metrics"]["cost_per_acre"] is None
    fy = nairobi_today().year if nairobi_today().month >= 7 else nairobi_today().year - 1
    s = ok(client.get(f"{API}/financial/summary?{q}&financial_year={fy}", headers=c["owner"]))
    assert s["period"]["financial_year"] == f"FY{fy}/{str(fy + 1)[-2:]}" and s["period"]["date_from"] == f"{fy}-07-01" and s["period"]["date_to"] == f"{fy + 1}-06-30"
    assert s["net_profit"] == 21300 or s["period"]["date_from"] > day(1)                                           # today falls in this FY unless data is dated before July
    assert client.get(f"{API}/financial/summary?{q}&financial_year={fy}&date_from={day(5)}", headers=c["owner"]).status_code == 400
    assert client.get(f"{API}/financial/summary?{q}&financial_year=abc", headers=c["owner"]).status_code == 400
    assert client.get(f"{API}/financial/summary?{q}&date_from={day(1)}&date_to={day(5)}", headers=c["owner"]).status_code == 400
    # cycle-level view: gross only, overheads excluded unless allocated by area
    cy = ok(client.get(f"{API}/financial/summary?{q}&cycle_id={cid}", headers=c["owner"]))
    assert cy["gross_profit"] == 23300 and cy["overheads"]["total"] == 0 and cy["net_profit"] == 23300 and "allocate" in cy["overheads"]["note"]
    al = ok(client.get(f"{API}/financial/summary?{q}&crop_id=1&allocate_overheads=true", headers=c["owner"]))
    assert al["overheads"]["allocated"] is True and al["overheads"]["total"] == 2000 and al["net_profit"] == 21300
    none = ok(client.get(f"{API}/financial/summary?{q}&crop_id=4", headers=c["owner"]))
    assert none["revenue"]["total"] == 0 and none["scope"]["cycles_matched"] == 0
    assert client.get(f"{API}/financial/summary?{q}&crop_id=x", headers=c["owner"]).status_code == 400


def test_crop_profitability(client, auth, app):
    c, cid = build_financials(client, auth, app)
    p = ok(client.get(f"{API}/financial/crop-profitability?farm_id={c['farm']}", headers=c["owner"]))
    assert len(p["by_crop"]) == 1
    t = p["by_crop"][0]
    assert t["crop_name"] == "Tomatoes" and t["cycles"] == 1 and t["planted_area"] == 5 and t["total_cost"] == 1700 and t["total_revenue"] == 25000 and t["gross_profit"] == 23300
    assert t["gross_margin_pct"] == 93.2 and t["cost_per_acre"] == 340 and t["revenue_per_acre"] == 5000 and t["cost_per_kg"] == 1.7 and t["yield_kg_per_acre"] == 200
    assert t["actual_yield_kg"] == 1000 and t["expected_yield_kg"] == 1250 and t["yield_vs_expected_pct"] == 80
    assert p["by_cycle"][0]["cycle_id"] == cid and p["totals"]["gross_profit"] == 23300
    assert ok(client.get(f"{API}/financial/crop-profitability?farm_id={c['farm']}&date_from={(nairobi_today() + timedelta(days=1)).isoformat()}", headers=c["admin"]))["by_crop"] == []
    assert client.get(f"{API}/financial/crop-profitability?farm_id={c['farm']}", headers=c["agro"]).status_code == 403
    # the cycle's own summary agrees with the finance module
    assert ok(client.get(f"{API}/crop-cycles/{cid}", headers=c["owner"]))["summary"]["direct_cost_to_date"] == 1700


def test_deleting_approved_record_removes_its_costs_from_finance(client, auth, app):
    c, cid = build_financials(client, auth, app)
    rid = sql(app, "SELECT record_id FROM production_records WHERE cycle_id = %s AND approval_status = 'APPROVED'", (cid,))[0]["record_id"]
    ok(client.delete(f"{API}/production-records/{rid}", headers=c["admin"]))
    s = ok(client.get(f"{API}/financial/summary?farm_id={c['farm']}", headers=c["owner"]))
    assert s["direct_costs"]["total"] == 700 and s["gross_profit"] == 24300
    ok(client.delete(f"{API}/expenses/{sql(app, 'SELECT expense_id FROM farm_expenses WHERE cycle_id = %s', (cid,))[0]['expense_id']}", headers=c["admin"]))
    assert ok(client.get(f"{API}/financial/summary?farm_id={c['farm']}", headers=c["owner"]))["direct_costs"]["total"] == 200
