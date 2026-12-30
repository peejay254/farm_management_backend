"""Batch 2: crops, cycles, stage logs, observations, production records + approval workflow, uploads, inventory service."""
import uuid
from datetime import date, timedelta
from io import BytesIO

import pytest

from test_batch1 import API, PNG, bearer, mkfarm, mkuser, ok
from app.utils.timeutil import today as nairobi_today

PW2 = "Adm1n!Secure#2026"


def day(n):
    return (nairobi_today() - timedelta(days=n)).isoformat()


def ctx(client, auth, acreage=20):
    """A fresh farm with one block and its own admin + agronomist (so tests do not interfere with each other)."""
    f = mkfarm(client, auth)
    fid = f["farm_id"]
    block = ok(client.post(f"{API}/blocks", headers=auth("owner"), json={"farm_id": fid, "block_name": "Plot", "acreage": acreage}), 201)
    a, ac = mkuser(client, auth, "ADMIN", [fid])
    g, gc = mkuser(client, auth, "AGRONOMIST", [fid])
    return {"farm": fid, "block": block["block_id"], "admin": bearer(client, ac, PW2), "agro": bearer(client, gc, PW2), "admin_id": a["user_id"], "agro_id": g["user_id"],
            "owner": auth("owner")}


def mkcycle(client, c, crop_id=1, area=5, days_ago=30, who="agro", **kw):
    body = {"farm_id": c["farm"], "block_id": c["block"], "crop_id": crop_id, "planting_date": day(days_ago), "planted_area": area}
    body.update(kw)
    return ok(client.post(f"{API}/crop-cycles", headers=c[who], json=body), 201)


def mkitem(app, c, name, qty, cost, category=1, unit="KG"):
    from app.database.db_helpers import execute, fetch_one, new_uuid, transaction
    from app.services import inventory_service
    iid = new_uuid()
    with app.app_context():
        owner = fetch_one("SELECT owner_user_id AS o FROM farms WHERE farm_id = %s", (c["farm"],))["o"]
        with transaction():
            execute("INSERT INTO inventory_items (item_id, farm_id, category_id, item_name, unit_of_measure, created_by) VALUES (%s,%s,%s,%s,%s,%s)",
                    (iid, c["farm"], category, name, unit, owner))
            inventory_service.receive_stock(iid, c["farm"], qty, cost, owner, reference_number="OPENING-" + iid[:8])
    return iid


def item_state(app, iid):
    from app.database.db_helpers import fetch_one
    with app.app_context():
        return fetch_one("SELECT current_quantity AS q, average_unit_cost AS c FROM inventory_items WHERE item_id = %s", (iid,))


def sql(app, q, params=()):
    from app.database.db_helpers import fetch_all
    with app.app_context():
        return fetch_all(q, params)


def rec(client, c, cycle_id, activity="FERTILIZER_APPLICATION", who="agro", expect=201, **kw):
    body = {"cycle_id": cycle_id, "activity_type": activity, "activity_date": day(2), "activity_description": "Test activity"}
    body.update(kw)
    r = client.post(f"{API}/production-records", headers=c[who], json=body)
    assert r.status_code == expect, r.get_json()
    return r.get_json()["data"] if expect < 300 else r.get_json()


# ====================================================================== crops
def test_crop_catalogue_read(client, auth):
    for who in ("owner", "admin", "agro"):
        d = ok(client.get(f"{API}/crops?per_page=50", headers=auth(who)))
        assert {c["crop_name"] for c in d} >= {"Tomatoes", "Potatoes", "Cabbages", "Maize", "Beans", "Rice", "Mangoes"}
    assert [c["crop_name"] for c in ok(client.get(f"{API}/crops?category=CEREAL", headers=auth("owner")))] == ["Maize", "Rice"]
    assert [c["crop_name"] for c in ok(client.get(f"{API}/crops?q=mang", headers=auth("owner")))] == ["Mangoes"]
    d = ok(client.get(f"{API}/crops/1", headers=auth("agro")))
    assert d["crop_name"] == "Tomatoes" and [s["stage_name"] for s in d["growth_stages"]][3] == "Flowering"
    assert client.get(f"{API}/crops/9999", headers=auth("owner")).status_code == 404
    assert client.get(f"{API}/crops/abc", headers=auth("owner")).status_code == 404
    assert client.get(f"{API}/crops").status_code == 401
    stages = ok(client.get(f"{API}/crops/4/growth-stages", headers=auth("agro")))
    assert [s["stage_order"] for s in stages] == [1, 2, 3, 4, 5, 6]
    assert ok(client.get(f"{API}/crops/1/varieties", headers=auth("agro"))) == []


def test_crop_management_is_owner_only_and_needs_no_schema_change(client, auth):
    n = "Crop" + uuid.uuid4().hex[:6]
    for who in ("admin", "agro"):
        assert client.post(f"{API}/crops", headers=auth(who), json={"crop_name": n}).status_code == 403
    c = ok(client.post(f"{API}/crops", headers=auth("owner"), json={"crop_name": n, "scientific_name": "Testus plantus", "crop_category": "vegetable",
                                                                  "default_yield_unit": "tonne"}), 201)
    assert c["crop_category"] == "VEGETABLE" and c["default_yield_unit"] == "TONNE" and c["status"] == "ACTIVE"
    assert client.post(f"{API}/crops", headers=auth("owner"), json={"crop_name": n}).status_code == 409
    assert client.post(f"{API}/crops", headers=auth("owner"), json={"crop_name": "X" + n, "default_yield_unit": "furlong"}).status_code == 422
    cid = c["crop_id"]
    v = ok(client.post(f"{API}/crops/{cid}/varieties", headers=auth("owner"), json={"variety_name": "Quick", "maturity_period_days": 60}), 201)
    assert v["maturity_period_days"] == 60
    assert client.post(f"{API}/crops/{cid}/varieties", headers=auth("owner"), json={"variety_name": "Quick"}).status_code == 409
    s = ok(client.post(f"{API}/crops/{cid}/growth-stages", headers=auth("owner"), json={"stage_name": "Seedling", "stage_order": 1, "minimum_days": 0, "maximum_days": 14}), 201)
    assert s["stage_order"] == 1
    assert client.post(f"{API}/crops/{cid}/growth-stages", headers=auth("owner"), json={"stage_name": "Other", "stage_order": 1}).status_code == 409
    assert client.post(f"{API}/crops/{cid}/growth-stages", headers=auth("owner"), json={"stage_name": "Bad", "stage_order": 2, "minimum_days": 10, "maximum_days": 5}).status_code == 422
    assert ok(client.put(f"{API}/crops/{cid}", headers=auth("owner"), json={"description": "Updated", "status": "inactive"}))["status"] == "INACTIVE"
    assert client.put(f"{API}/crops/{cid}", headers=auth("agro"), json={"description": "x"}).status_code == 403


# ====================================================================== cycles
def test_create_cycle_rules(client, auth, world):
    c = ctx(client, auth)
    owner_var = ok(client.post(f"{API}/crops/1/varieties", headers=auth("owner"), json={"variety_name": "V" + uuid.uuid4().hex[:5], "maturity_period_days": 90}), 201)
    cy = mkcycle(client, c, variety_id=owner_var["variety_id"], planting_date=day(10))
    assert cy["cycle_status"] == "ACTIVE" and cy["expected_harvest_date"] == (nairobi_today() - timedelta(days=10) + timedelta(days=90)).isoformat()
    assert cy["crop_name"] == "Tomatoes" and cy["cycle_name"].startswith("Tomatoes - Plot") and cy["expected_yield_unit"] == "KG"
    events = sql(client.application, "SELECT event_type FROM calendar_events WHERE cycle_id = %s AND auto_generated = 1 ORDER BY event_type", (cy["cycle_id"],))
    assert {e["event_type"] for e in events} == {"EXPECTED_HARVEST", "PLANTING"} and len(events) == 2
    future = mkcycle(client, c, crop_id=5, area=2, planting_date=(nairobi_today() + timedelta(days=20)).isoformat())
    assert future["cycle_status"] == "PLANNED"
    # roles
    body = {"farm_id": c["farm"], "block_id": c["block"], "crop_id": 1, "planting_date": day(1), "planted_area": 1}
    assert client.post(f"{API}/crop-cycles", headers=c["owner"], json=body).status_code == 403             # owner: oversight only
    assert ok(client.post(f"{API}/crop-cycles", headers=c["admin"], json=body), 201)["cycle_id"]            # admin may plan cycles
    assert client.post(f"{API}/crop-cycles", headers=auth("agro"), json=body).status_code == 403            # agronomist of ANOTHER farm
    # validation
    for bad in ({"crop_id": 9999}, {"planted_area": 0}, {"planting_date": "2020-13-45"}, {"variety_id": 99999}, {"block_id": world["blockA"]},
                {"planting_date": day(5000)}, {"expected_harvest_date": day(400)}, {"seed_unit": "parsec"}, {"season_id": str(uuid.uuid4())}):
        r = client.post(f"{API}/crop-cycles", headers=c["agro"], json={**body, **bad})
        assert r.status_code == 422, (bad, r.get_json())


def test_cycle_capacity_per_block(client, auth):
    c = ctx(client, auth, acreage=10)
    mkcycle(client, c, area=6)
    r = client.post(f"{API}/crop-cycles", headers=c["agro"], json={"farm_id": c["farm"], "block_id": c["block"], "crop_id": 5, "planting_date": day(1), "planted_area": 5})
    assert r.status_code == 422 and "4" in r.get_json()["errors"][0]["message"]
    mkcycle(client, c, crop_id=5, area=4)                                                                  # intercrop in the remaining 4 acres
    other = mkcycle(client, ctx(client, auth), area=1)
    assert other["planted_area"] == 1


def test_cycle_list_get_update_scoping(client, auth):
    c1, c2 = ctx(client, auth), ctx(client, auth)
    cy1 = mkcycle(client, c1, area=4)
    cy2 = mkcycle(client, c2, crop_id=4, area=3)
    lst = ok(client.get(f"{API}/crop-cycles", headers=c1["agro"]))
    assert [x["cycle_id"] for x in lst] == [cy1["cycle_id"]] and lst[0]["days_since_planting"] == 30 and lst[0]["harvested_kg"] == 0
    assert client.get(f"{API}/crop-cycles/{cy2['cycle_id']}", headers=c1["agro"]).status_code == 403
    assert client.get(f"{API}/crop-cycles?farm_id={c2['farm']}", headers=c1["agro"]).status_code == 403
    assert client.put(f"{API}/crop-cycles/{cy2['cycle_id']}", headers=c1["agro"], json={"notes": "x"}).status_code == 403
    assert len(ok(client.get(f"{API}/crop-cycles?crop_id=4&farm_id={c2['farm']}", headers=c2["owner"]))) == 1
    assert ok(client.get(f"{API}/crop-cycles?status=PLANNED", headers=c1["agro"])) == []
    assert client.get(f"{API}/crop-cycles?status=BOGUS", headers=c1["agro"]).status_code == 400
    d = ok(client.get(f"{API}/crop-cycles/{cy1['cycle_id']}", headers=c1["owner"]))
    assert d["summary"]["days_since_planting"] == 30 and d["summary"]["direct_cost_to_date"] == 0 and d["summary"]["current_stage"] is None
    u = ok(client.put(f"{API}/crop-cycles/{cy1['cycle_id']}", headers=c1["admin"], json={"cycle_name": "Renamed", "planted_area": 6, "crop_id": 4, "block_id": str(uuid.uuid4())}))
    assert u["cycle_name"] == "Renamed" and u["planted_area"] == 6 and u["crop_id"] == 1                   # crop/block are immutable
    assert client.put(f"{API}/crop-cycles/{cy1['cycle_id']}", headers=c1["agro"], json={"planted_area": 500}).status_code == 422
    assert client.put(f"{API}/crop-cycles/{cy1['cycle_id']}", headers=c1["owner"], json={"notes": "x"}).status_code == 403


def test_cycle_status_transitions(client, auth):
    c = ctx(client, auth)
    cy = mkcycle(client, c)
    cid = cy["cycle_id"]
    st = lambda s, who="agro", **kw: client.patch(f"{API}/crop-cycles/{cid}/status", headers=c[who], json={"status": s, **kw})
    assert st("COMPLETED", who="owner").status_code == 403
    assert ok(st("HARVESTING"))["cycle_status"] == "HARVESTING"
    pr = rec(client, c, cid, submit=True)                                                                   # pending approval blocks completion
    assert st("COMPLETED").status_code == 409
    ok(client.post(f"{API}/production-records/{pr['record_id']}/approve", headers=c["admin"], json={}))
    done = ok(st("COMPLETED"))
    assert done["cycle_status"] == "COMPLETED" and done["actual_harvest_end_date"] == nairobi_today().isoformat()
    assert st("ACTIVE").status_code == 409
    assert client.put(f"{API}/crop-cycles/{cid}", headers=c["agro"], json={"notes": "x"}).status_code == 409
    assert rec(client, c, cid, expect=409)["success"] is False
    ev = sql(client.application, "SELECT status FROM calendar_events WHERE cycle_id = %s AND auto_generated = 1", (cid,))
    assert {e["status"] for e in ev} == {"COMPLETED"}
    c2 = mkcycle(client, c, crop_id=5, area=2)
    assert client.patch(f"{API}/crop-cycles/{c2['cycle_id']}/status", headers=c["agro"], json={"status": "CANCELLED"}).status_code == 422       # reason needed
    assert ok(client.patch(f"{API}/crop-cycles/{c2['cycle_id']}/status", headers=c["agro"], json={"status": "CANCELLED", "reason": "Drought"}))["cycle_status"] == "CANCELLED"
    assert client.patch(f"{API}/crop-cycles/{c2['cycle_id']}/status", headers=c["agro"], json={"status": "ACTIVE"}).status_code == 409


def test_stage_logs(client, auth):
    c = ctx(client, auth)
    cy = mkcycle(client, c)
    cid = cy["cycle_id"]
    stages = ok(client.get(f"{API}/crops/1/growth-stages", headers=c["agro"]))
    veg, flower = stages[2]["stage_id"], stages[3]["stage_id"]
    other_crop_stage = ok(client.get(f"{API}/crops/4/growth-stages", headers=c["agro"]))[0]["stage_id"]
    url = f"{API}/crop-cycles/{cid}/stage-logs"
    assert client.post(url, headers=c["admin"], json={"stage_id": veg, "observation_date": day(5)}).status_code == 403
    assert client.post(url, headers=c["agro"], json={"stage_id": other_crop_stage, "observation_date": day(5)}).status_code == 422
    assert client.post(url, headers=c["agro"], json={"stage_id": veg, "observation_date": (nairobi_today() + timedelta(days=1)).isoformat()}).status_code == 422
    assert client.post(url, headers=c["agro"], json={"stage_id": veg, "observation_date": day(40)}).status_code == 422      # before planting
    a = ok(client.post(url, headers=c["agro"], json={"stage_id": veg, "observation_date": day(10), "observations": "Good canopy"}), 201)
    ok(client.post(url, headers=c["agro"], json={"stage_id": flower, "observation_date": day(2), "observations": "First flowers"}), 201)
    assert a["stage_name"] == "Vegetative Growth" and a["observed_by_name"]
    logs = ok(client.get(url, headers=c["owner"]))
    assert [l["stage_name"] for l in logs] == ["Flowering", "Vegetative Growth"]
    cs = ok(client.get(f"{API}/crop-cycles/{cid}/growth-stages", headers=c["admin"]))
    cur = [s["stage_name"] for s in cs["stages"] if s["is_current"]]
    assert cur == ["Flowering"] and [s["logged"] for s in cs["stages"]] == [False, False, True, True, False, False]
    assert ok(client.get(f"{API}/crop-cycles/{cid}", headers=c["owner"]))["summary"]["current_stage"]["stage_name"] == "Flowering"
    planned = mkcycle(client, c, crop_id=5, area=1, planting_date=(nairobi_today() + timedelta(days=9)).isoformat())
    assert client.post(f"{API}/crop-cycles/{planned['cycle_id']}/stage-logs", headers=c["agro"], json={"stage_id": ok(client.get(f"{API}/crops/5/growth-stages", headers=c["agro"]))[0]["stage_id"],
                                                                                                        "observation_date": day(0)}).status_code == 409


def test_field_observations(client, auth):
    c = ctx(client, auth)
    cy = mkcycle(client, c, area=4)
    url = f"{API}/crop-cycles/{cy['cycle_id']}/observations"
    o = ok(client.post(url, headers=c["agro"], json={"observation_date": day(1), "observation_type": "pest", "observation_description": "Leaf damage on 10% of plants",
                                                     "severity": "moderate", "affected_area": 0.4, "recommendation": "Scout again in 3 days"}), 201)
    assert o["observation_type"] == "PEST" and o["severity"] == "MODERATE"
    assert client.post(url, headers=c["agro"], json={"observation_date": day(1), "observation_description": "x", "affected_area": 40}).status_code == 422
    assert client.post(url, headers=c["agro"], json={"observation_date": day(1)}).status_code == 422
    assert len(ok(client.get(url + "?type=PEST", headers=c["owner"]))) == 1 and ok(client.get(url + "?type=WEED", headers=c["owner"])) == []
    assert client.post(url, headers=c["owner"], json={"observation_date": day(1), "observation_description": "x"}).status_code == 403


# ====================================================================== production records
def test_activity_types(client, auth):
    d = ok(client.get(f"{API}/activity-types", headers=auth("agro")))
    assert len(d) == 18 and "FERTILIZER_APPLICATION" in {a["activity_code"] for a in d}


def test_create_record_rules(client, auth, app):
    c = ctx(client, auth)
    cy = mkcycle(client, c)
    cid = cy["cycle_id"]
    item = mkitem(app, c, "CAN", 100, 50)
    d = rec(client, c, cid, labour_used=3, labour_cost=300, equipment_cost=200, inputs=[{"inventory_item_id": item, "quantity_used": 10}])
    assert d["approval_status"] == "DRAFT" and d["activity_type"] == "FERTILIZER_APPLICATION" and d["activity_cost_total"] == 500
    assert d["inputs"][0]["quantity_used"] == 10 and d["inputs"][0]["unit_cost"] is None and d["costs_counted"] is False and "warnings" not in d
    assert item_state(app, item)["q"] == 100                                       # nothing issued yet
    assert rec(client, c, cid, expect=403, who="admin")["success"] is False       # admins review, they do not create
    assert rec(client, c, cid, expect=403, who="owner")["success"] is False
    assert client.post(f"{API}/production-records", headers=auth("agro"), json={"cycle_id": cid, "activity_type": "WEEDING", "activity_date": day(1)}).status_code == 403
    other = ctx(client, auth)
    other_item = mkitem(app, other, "Foreign", 5, 10)
    for bad in ({"activity_type": "DANCING"}, {"activity_date": (nairobi_today() + timedelta(days=1)).isoformat()}, {"activity_date": day(400)}, {"labour_cost": -5},
                {"inputs": [{"inventory_item_id": other_item, "quantity_used": 1}]}, {"inputs": [{"inventory_item_id": item, "quantity_used": 0}]},
                {"inputs": [{"inventory_item_id": item, "quantity_used": 1}, {"inventory_item_id": item, "quantity_used": 2}]}, {"inputs": "nope"}):
        r = client.post(f"{API}/production-records", headers=c["agro"], json={"cycle_id": cid, "activity_type": "WEEDING", "activity_date": day(1), **bad})
        assert r.status_code == 422, (bad, r.get_json())
    low = rec(client, c, cid, inputs=[{"inventory_item_id": item, "quantity_used": 500}])
    assert "only 100" in low["warnings"][0]
    sub = rec(client, c, cid, activity="SPRAYING", submit=True)
    assert sub["approval_status"] == "SUBMITTED"
    notes = sql(app, "SELECT user_id, notification_type FROM notifications WHERE related_id = %s", (sub["record_id"],))
    assert [(n["user_id"], n["notification_type"]) for n in notes] == [(c["admin_id"], "PENDING_APPROVAL")]


def test_approval_issues_stock_and_counts_costs(client, auth, app):
    c = ctx(client, auth)
    cid = mkcycle(client, c)["cycle_id"]
    item = mkitem(app, c, "CAN", 100, 50)
    r = rec(client, c, cid, labour_cost=300, equipment_cost=200, inputs=[{"inventory_item_id": item, "quantity_used": 10}], submit=True)
    rid = r["record_id"]
    assert sql(app, "SELECT COUNT(*) AS n FROM v_cycle_cost_lines WHERE cycle_id = %s", (cid,))[0]["n"] == 0       # not counted before approval
    assert client.post(f"{API}/production-records/{rid}/approve", headers=c["agro"], json={}).status_code == 403
    assert client.post(f"{API}/production-records/{rid}/approve", headers=c["owner"], json={}).status_code == 403    # owner: oversight only
    d = ok(client.post(f"{API}/production-records/{rid}/approve", headers=c["admin"], json={"comment": "Looks right"}))
    assert d["approval_status"] == "APPROVED" and d["reviewed_by_name"] and d["review_comment"] == "Looks right" and d["costs_counted"] is True
    i = d["inputs"][0]
    assert i["unit_cost"] == 50 and i["total_cost"] == 500 and i["inventory_transaction_id"] and d["total_cost"] == 1000
    assert item_state(app, item)["q"] == 90
    tx = sql(app, "SELECT transaction_type, quantity, quantity_delta, unit_cost, balance_after, cycle_id, production_record_id, recorded_by FROM inventory_transactions "
                  "WHERE production_record_id = %s", (rid,))
    assert len(tx) == 1 and tx[0]["transaction_type"] == "STOCK_OUT" and tx[0]["quantity_delta"] == -10 and tx[0]["balance_after"] == 90 and tx[0]["cycle_id"] == cid
    assert tx[0]["recorded_by"] == c["admin_id"]
    lines = {(l["category_code"], l["cost_source"]): l["amount"] for l in sql(app, "SELECT category_code, cost_source, amount FROM v_cycle_cost_lines WHERE cycle_id = %s", (cid,))}
    assert lines == {("FERTILIZERS", "INPUT_CONSUMED"): 500, ("LABOUR", "ACTIVITY_LABOUR"): 300, ("MACHINERY", "ACTIVITY_EQUIPMENT"): 200}
    assert sql(app, "SELECT total_direct_cost FROM v_cycle_cost_summary WHERE cycle_id = %s", (cid,))[0]["total_direct_cost"] == 1000
    assert ok(client.get(f"{API}/crop-cycles/{cid}", headers=c["owner"]))["summary"]["direct_cost_to_date"] == 1000
    assert client.post(f"{API}/production-records/{rid}/approve", headers=c["admin"], json={}).status_code == 409      # no double posting
    assert sql(app, "SELECT COUNT(*) AS n FROM v_inventory_reconciliation WHERE item_id = %s", (item,))[0]["n"] == 0
    # land preparation costs roll up into one category
    lp = rec(client, c, cid, activity="LAND_PREPARATION", labour_cost=400, equipment_cost=600, submit=True)
    ok(client.post(f"{API}/production-records/{lp['record_id']}/approve", headers=c["admin"], json={}))
    cats = {l["category_code"]: l["total_cost"] for l in sql(app, "SELECT category_code, total_cost FROM v_cycle_cost_by_category WHERE cycle_id = %s", (cid,))}
    assert cats["LAND_PREP"] == 1000 and cats["FERTILIZERS"] == 500


def test_approval_is_all_or_nothing(client, auth, app):
    c = ctx(client, auth)
    cid = mkcycle(client, c)["cycle_id"]
    plenty, scarce = mkitem(app, c, "Plenty", 100, 10), mkitem(app, c, "Scarce", 1, 10)
    r = rec(client, c, cid, inputs=[{"inventory_item_id": plenty, "quantity_used": 10}, {"inventory_item_id": scarce, "quantity_used": 5}], submit=True)
    resp = client.post(f"{API}/production-records/{r['record_id']}/approve", headers=c["admin"], json={})
    assert resp.status_code == 422 and "Insufficient stock for Scarce" in resp.get_json()["message"]
    assert item_state(app, plenty)["q"] == 100 and item_state(app, scarce)["q"] == 1                    # nothing moved
    assert ok(client.get(f"{API}/production-records/{r['record_id']}", headers=c["admin"]))["approval_status"] == "SUBMITTED"
    assert sql(app, "SELECT COUNT(*) AS n FROM inventory_transactions WHERE production_record_id = %s", (r["record_id"],))[0]["n"] == 0
    # fix the inputs (admin edit_any), approve again
    ok(client.put(f"{API}/production-records/{r['record_id']}", headers=c["admin"], json={"inputs": [{"inventory_item_id": plenty, "quantity_used": 10}]}))
    assert ok(client.post(f"{API}/production-records/{r['record_id']}/approve", headers=c["admin"], json={}))["approval_status"] == "APPROVED"
    assert item_state(app, plenty)["q"] == 90


def test_reject_edit_resubmit_flow(client, auth, app):
    c = ctx(client, auth)
    cid = mkcycle(client, c)["cycle_id"]
    r = rec(client, c, cid, submit=True)
    rid = r["record_id"]
    assert client.post(f"{API}/production-records/{rid}/reject", headers=c["admin"], json={}).status_code == 422                    # reason mandatory
    d = ok(client.post(f"{API}/production-records/{rid}/reject", headers=c["admin"], json={"reason": "Wrong date"}))
    assert d["approval_status"] == "REJECTED" and d["review_comment"] == "Wrong date"
    assert sql(app, "SELECT priority FROM notifications WHERE user_id = %s AND related_id = %s", (c["agro_id"], rid))[-1]["priority"] == "HIGH"
    assert client.post(f"{API}/production-records/{rid}/approve", headers=c["admin"], json={}).status_code == 409
    u = ok(client.put(f"{API}/production-records/{rid}", headers=c["agro"], json={"activity_date": day(3)}))
    assert u["activity_date"] == day(3) and u["approval_status"] == "REJECTED"
    s = ok(client.post(f"{API}/production-records/{rid}/submit", headers=c["agro"]))
    assert s["approval_status"] == "SUBMITTED" and s["review_comment"] is None
    assert client.post(f"{API}/production-records/{rid}/submit", headers=c["agro"]).status_code == 409
    assert ok(client.post(f"{API}/production-records/{rid}/approve", headers=c["admin"], json={}))["approval_status"] == "APPROVED"


def test_edit_and_delete_permissions(client, auth, app):
    c = ctx(client, auth)
    cid = mkcycle(client, c)["cycle_id"]
    other_agro_user, oc = mkuser(client, auth, "AGRONOMIST", [c["farm"]])
    other = bearer(client, oc, PW2)
    item = mkitem(app, c, "CAN", 50, 20)
    r = rec(client, c, cid, labour_cost=100, inputs=[{"inventory_item_id": item, "quantity_used": 5}])
    rid = r["record_id"]
    url = f"{API}/production-records/{rid}"
    assert client.put(url, headers=other, json={"remarks": "x"}).status_code == 403                    # colleague cannot edit
    assert client.put(url, headers=c["owner"], json={"remarks": "x"}).status_code == 403               # owner cannot edit
    assert ok(client.put(url, headers=c["agro"], json={"remarks": "mine", "labour_cost": 150}))["labour_cost"] == 150
    assert client.put(url, headers=c["agro"], json={}).status_code == 400
    ok(client.post(url + "/submit", headers=c["agro"]))
    assert client.put(url, headers=c["agro"], json={"remarks": "late"}).status_code == 409             # locked while awaiting review
    assert ok(client.put(url, headers=c["admin"], json={"remarks": "admin tweak"}))["remarks"] == "admin tweak"
    ok(client.post(url + "/approve", headers=c["admin"], json={}))
    assert client.put(url, headers=c["agro"], json={"remarks": "x"}).status_code == 409
    assert ok(client.put(url, headers=c["admin"], json={"labour_cost": 175}))["labour_cost"] == 175   # cost correction by admin
    assert client.put(url, headers=c["admin"], json={"inputs": []}).status_code == 409                   # inputs locked once stock issued
    assert client.delete(url, headers=c["agro"]).status_code == 403                                    # author cannot delete an approved record
    assert item_state(app, item)["q"] == 45
    ok(client.delete(url, headers=c["admin"]))                                                         # admin delete reverses the stock
    st = item_state(app, item)
    assert st["q"] == 50 and st["c"] == 20
    back = sql(app, "SELECT transaction_type, quantity_delta, linked_transaction_id FROM inventory_transactions WHERE production_record_id = %s ORDER BY quantity_delta", (rid,))
    assert [b["transaction_type"] for b in back] == ["STOCK_OUT", "RETURN"] and back[1]["linked_transaction_id"] is not None and back[0]["quantity_delta"] == -5
    assert sql(app, "SELECT COUNT(*) AS n FROM v_cycle_cost_lines WHERE cycle_id = %s", (cid,))[0]["n"] == 0
    assert sql(app, "SELECT COUNT(*) AS n FROM v_inventory_reconciliation WHERE item_id = %s", (item,))[0]["n"] == 0
    assert client.get(url, headers=c["admin"]).status_code == 404
    d2 = rec(client, c, cid)
    assert client.delete(f"{API}/production-records/{d2['record_id']}", headers=other).status_code == 403
    assert client.delete(f"{API}/production-records/{d2['record_id']}", headers=c["agro"]).status_code == 200


def test_record_listing_filters_scoping_and_summary(client, auth, app):
    c1, c2 = ctx(client, auth), ctx(client, auth)
    cy1 = mkcycle(client, c1)["cycle_id"]
    cy2 = mkcycle(client, c2)["cycle_id"]
    a = rec(client, c1, cy1, activity="WEEDING", labour_cost=100, submit=True)
    rec(client, c1, cy1, activity="SPRAYING")
    rec(client, c2, cy2)
    ok(client.post(f"{API}/production-records/{a['record_id']}/approve", headers=c1["admin"], json={}))
    lst = client.get(f"{API}/production-records", headers=c1["agro"]).get_json()
    assert lst["meta"]["total"] == 2 and lst["meta"]["summary"]["approved_activity_cost"] == 100
    assert {x["activity_type"] for x in lst["data"]} == {"WEEDING", "SPRAYING"}
    assert [x["activity_type"] for x in ok(client.get(f"{API}/production-records?status=APPROVED&farm_id={c1['farm']}", headers=c1["owner"]))] == ["WEEDING"]
    assert len(ok(client.get(f"{API}/production-records?activity_type=spraying&cycle_id={cy1}", headers=c1["admin"]))) == 1
    assert ok(client.get(f"{API}/production-records?date_from={day(0)}", headers=c1["admin"])) == []
    assert client.get(f"{API}/production-records?farm_id={c2['farm']}", headers=c1["agro"]).status_code == 403
    assert client.get(f"{API}/crop-cycles/{cy2}/production-records", headers=c1["agro"]).status_code == 403
    assert len(ok(client.get(f"{API}/crop-cycles/{cy1}/production-records", headers=c1["agro"]))) == 2
    assert client.get(f"{API}/production-records/{a['record_id']}", headers=c2["agro"]).status_code == 403
    assert client.get(f"{API}/production-records?sort_by=password", headers=c1["agro"]).status_code == 400


# ====================================================================== uploads
def upload(client, headers, entity_type, entity_id, data=PNG, name="photo.png"):
    return client.post(f"{API}/files", headers=headers, data={"entity_type": entity_type, "entity_id": str(entity_id), "file": (BytesIO(data), name)},
                       content_type="multipart/form-data")


def test_photo_upload_download_and_access(client, auth, app):
    c, other = ctx(client, auth), ctx(client, auth)
    cid = mkcycle(client, c)["cycle_id"]
    stage = ok(client.get(f"{API}/crops/1/growth-stages", headers=c["agro"]))[2]["stage_id"]
    log = ok(client.post(f"{API}/crop-cycles/{cid}/stage-logs", headers=c["agro"], json={"stage_id": stage, "observation_date": day(3)}), 201)
    d = ok(upload(client, c["agro"], "CROP_STAGE_LOG", log["log_id"]), 201)
    assert d["mime_type"] == "image/png" and d["url"].startswith("/api/v1/files/")
    assert ok(client.get(f"{API}/crop-cycles/{cid}/stage-logs", headers=c["agro"]))[0]["photograph"].endswith(".png")
    dl = client.get(d["url"], headers=c["owner"])
    assert dl.status_code == 200 and dl.data == PNG and dl.headers["Content-Type"] == "image/png" and "sandbox" in dl.headers["Content-Security-Policy"]
    assert client.get(d["url"], headers=other["agro"]).status_code == 403                                  # other farm
    assert client.get(d["url"]).status_code == 401
    assert upload(client, other["agro"], "CROP_STAGE_LOG", log["log_id"]).status_code == 403
    assert upload(client, c["admin"], "CROP_STAGE_LOG", log["log_id"]).status_code == 403                  # role not allowed to attach here
    assert upload(client, c["agro"], "CROP_STAGE_LOG", log["log_id"], data=b"<?php echo 1;", name="x.png").status_code == 422
    assert upload(client, c["agro"], "CROP_STAGE_LOG", log["log_id"], data=PNG, name="x.gif").status_code == 422
    assert upload(client, c["agro"], "CROP_STAGE_LOG", uuid.uuid4()).status_code == 404
    assert upload(client, c["agro"], "NOPE", log["log_id"]).status_code == 422
    assert len(ok(client.get(f"{API}/files?entity_type=CROP_STAGE_LOG&entity_id={log['log_id']}", headers=c["owner"]))) == 1
    assert client.get(f"{API}/files?entity_type=CROP_STAGE_LOG&entity_id={log['log_id']}", headers=other["agro"]).status_code == 403
    assert client.delete(d["url"], headers=c["admin"]).status_code == 200                                    # admin may remove it
    assert client.get(d["url"], headers=c["owner"]).status_code == 404
    assert ok(client.get(f"{API}/crop-cycles/{cid}/stage-logs", headers=c["agro"]))[0]["photograph"] is None


def test_upload_limits_and_production_record_files(client, auth):
    c = ctx(client, auth)
    cid = mkcycle(client, c)["cycle_id"]
    r = rec(client, c, cid)
    for _ in range(10):
        ok(upload(client, c["agro"], "PRODUCTION_RECORD", r["record_id"], name="p.png"), 201)
    assert upload(client, c["agro"], "PRODUCTION_RECORD", r["record_id"]).status_code == 422             # 11th file
    r2 = rec(client, c, cid, submit=True)
    assert upload(client, c["agro"], "PRODUCTION_RECORD", r2["record_id"]).status_code == 403            # locked while under review
    pdf = ok(upload(client, c["admin"], "PRODUCTION_RECORD", r2["record_id"], data=b"%PDF-1.4 test", name="delivery-note.pdf"), 201)
    assert pdf["mime_type"] == "application/pdf"
    assert len(ok(client.get(f"{API}/production-records/{r2['record_id']}", headers=c["admin"]))["files"]) == 1


def test_crop_image_upload_owner_only(client, auth):
    assert upload(client, auth("agro"), "CROP", 1).status_code == 403
    d = ok(upload(client, auth("owner"), "CROP", 1), 201)
    assert ok(client.get(f"{API}/crops/1", headers=auth("agro")))["crop_image"].endswith(".png")
    assert client.get(d["url"], headers=auth("agro")).status_code == 200


# ====================================================================== inventory service (core used by approvals; endpoints in Batch 3)
def test_inventory_service_weighted_average_and_guards(client, auth, app):
    from app.database.db_helpers import transaction
    from app.services import inventory_service as inv
    from app.utils.responses import ValidationError
    c = ctx(client, auth)
    item = mkitem(app, c, "Urea", 10, 100)
    with app.app_context():
        owner = sql(app, "SELECT owner_user_id AS o FROM farms WHERE farm_id = %s", (c["farm"],))[0]["o"]
        with transaction():
            r = inv.receive_stock(item, c["farm"], 10, 200, owner, reference_number="INV-2")
        assert str(r["average_unit_cost"]) == "150.0000" and str(r["balance_after"]) == "20.000"
        with transaction():
            out = inv.issue_stock(item, c["farm"], 5, owner)
        assert str(out["unit_cost"]) == "150.0000" and str(out["balance_after"]) == "15.000"
        with pytest.raises(ValidationError):
            with transaction():
                inv.issue_stock(item, c["farm"], 15.001, owner)
    assert item_state(app, item)["q"] == 15
    assert sql(app, "SELECT COUNT(*) AS n FROM v_inventory_reconciliation WHERE item_id = %s", (item,))[0]["n"] == 0
