"""Batch 1: auth extras, users, farms, blocks."""
import re
import uuid

import pytest
from conftest import PW, login

API = "/api/v1"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def ok(r, code=200):
    assert r.status_code == code, r.get_json()
    return r.get_json()["data"]


def uname():
    return "u" + uuid.uuid4().hex[:8]


def mkuser(client, auth, role="AGRONOMIST", farm_ids=None, **extra):
    n = uname()
    body = {"full_name": "Test " + n, "username": n, "email": f"{n}@example.com", "role": role, "temporary_password": "T3mp!Passw0rd"}
    if farm_ids:
        body["farm_ids"] = farm_ids
    body.update(extra)
    d = ok(client.post(f"{API}/users", headers=auth("owner"), json=body), 201)
    return d, {"identifier": n, "password": "T3mp!Passw0rd"}


def bearer(client, creds, new_password=None):
    """Log in as a freshly created user (completing the forced password change)."""
    d = ok(client.post(f"{API}/auth/login", json=creds))
    h = {"Authorization": "Bearer " + d["access_token"]}
    if new_password:
        d2 = ok(client.put(f"{API}/auth/change-password", headers=h, json={"current_password": creds["password"], "new_password": new_password}))
        h = {"Authorization": "Bearer " + d2["access_token"]}
    return h


def mkfarm(client, auth, **kw):
    body = {"farm_name": "Farm " + uname(), "county": "Nakuru", "total_acreage": 100, "latitude": -0.3031, "longitude": 36.08}
    body.update(kw)
    return ok(client.post(f"{API}/farms", headers=auth("owner"), json=body), 201)


# ====================================================================== auth extras
def test_forgot_and_reset_password_flow(client, auth, app):
    u, creds = mkuser(client, auth)
    # unknown e-mail and suspended account give the SAME answer and send nothing
    a = client.post(f"{API}/auth/forgot-password", json={"email": "nobody@example.com"})
    app.extensions["outbox"] = []
    b = client.post(f"{API}/auth/forgot-password", json={"email": u["email"]})
    assert a.status_code == b.status_code == 200 and a.get_json() == b.get_json()
    mail = app.extensions["outbox"]
    assert len(mail) == 1 and mail[0]["to"] == u["email"]
    token = re.search(r"token=([\w\-]+)", mail[0]["body"]).group(1)
    old = ok(client.post(f"{API}/auth/login", json=creds))                 # existing session
    assert client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "weak"}).status_code == 422
    assert client.post(f"{API}/auth/reset-password", json={"token": "bogus", "new_password": "N3w!Passw0rdX"}).status_code == 400
    assert client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "N3w!Passw0rdX"}).status_code == 200
    assert client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "An0ther!Passw0rd"}).status_code == 400   # single use
    assert client.post(f"{API}/auth/login", json={"identifier": creds["identifier"], "password": "N3w!Passw0rdX"}).status_code == 200
    assert client.post(f"{API}/auth/login", json=creds).status_code == 401
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": old["refresh_token"]}).status_code == 401      # sessions revoked


def test_forgot_password_inactive_sends_nothing(client, app, world):
    app.extensions["outbox"] = []
    r = client.post(f"{API}/auth/forgot-password", json={"email": "suspended@example.com"})
    assert r.status_code == 200 and app.extensions["outbox"] == []


def test_expired_reset_token_and_new_request_invalidates_old(client, auth, app):
    from app.database.db_helpers import execute
    u, _ = mkuser(client, auth)
    app.extensions["outbox"] = []
    client.post(f"{API}/auth/forgot-password", json={"email": u["email"]})
    client.post(f"{API}/auth/forgot-password", json={"email": u["email"]})
    t1, t2 = [re.search(r"token=([\w\-]+)", m["body"]).group(1) for m in app.extensions["outbox"]]
    assert client.post(f"{API}/auth/reset-password", json={"token": t1, "new_password": "N3w!Passw0rdX"}).status_code == 400   # superseded
    with app.app_context():
        execute("UPDATE password_reset_tokens SET expires_at = NOW() - INTERVAL 1 MINUTE WHERE user_id = %s", (u["user_id"],))
    assert client.post(f"{API}/auth/reset-password", json={"token": t2, "new_password": "N3w!Passw0rdX"}).status_code == 400   # expired


def test_update_profile(client, auth, world):
    h = auth("agro")
    d = ok(client.put(f"{API}/auth/profile", headers=h, json={"full_name": "Agnes A. Agro", "phone_number": "+254712345678"}))
    assert d["full_name"] == "Agnes A. Agro"
    assert client.put(f"{API}/auth/profile", headers=h, json={"email": "owner@example.com"}).status_code == 409
    assert client.put(f"{API}/auth/profile", headers=h, json={}).status_code == 400
    r = client.put(f"{API}/auth/profile", headers=h, json={"role": "OWNER", "username": "hacker", "full_name": "Agnes Agro"})   # extra keys ignored
    assert r.status_code == 200
    me = ok(client.get(f"{API}/auth/profile", headers=h))
    assert me["role"] == "AGRONOMIST" and me["username"] == "agro_u"


def test_profile_photo_upload(client, auth):
    from io import BytesIO
    h = auth("admin")
    d = ok(client.post(f"{API}/auth/profile/photo", headers=h, data={"photo": (BytesIO(PNG), "me.png")}, content_type="multipart/form-data"))
    assert d["profile_photo"].startswith("profiles/") and d["profile_photo"].endswith(".png")
    bad = client.post(f"{API}/auth/profile/photo", headers=h, data={"photo": (BytesIO(b"<script>"), "me.png")}, content_type="multipart/form-data")
    assert bad.status_code == 422
    assert client.post(f"{API}/auth/profile/photo", headers=h).status_code == 422


# ====================================================================== users
def test_only_owner_can_manage_users(client, auth, world):
    body = {"full_name": "X Y", "username": uname(), "email": f"{uname()}@example.com", "role": "ADMIN"}
    assert client.post(f"{API}/users", json=body).status_code == 401
    for who in ("admin", "agro"):
        assert client.post(f"{API}/users", headers=auth(who), json=body).status_code == 403
        assert client.get(f"{API}/users", headers=auth(who)).status_code == 403
    assert client.put(f"{API}/users/{world['agro']}/role", headers=auth("admin"), json={"role": "ADMIN"}).status_code == 403


def test_create_user_generated_password_and_forced_change(client, auth, world):
    n = uname()
    d = ok(client.post(f"{API}/users", headers=auth("owner"), json={"full_name": "Gen Pass", "username": n, "email": f"{n}@example.com", "role": "ADMIN",
                                                                    "farm_ids": [world["farmA"]]}), 201)
    assert d["role"] == "ADMIN" and d["temporary_password"] and d["must_change_password"] is True and d["farm_ids"] == [world["farmA"]]
    assert "password_hash" not in str(d)
    h = bearer(client, {"identifier": n, "password": d["temporary_password"]})
    assert client.get(f"{API}/farms", headers=h).status_code == 403                     # blocked until password changed
    assert client.get(f"{API}/auth/profile", headers=h).status_code == 200
    h2 = bearer(client, {"identifier": n, "password": d["temporary_password"]}, new_password="Brand!New1Pass")
    farms = ok(client.get(f"{API}/farms", headers=h2))
    assert [f["farm_id"] for f in farms] == [world["farmA"]] and farms[0]["my_role"] == "ADMIN"


def test_create_user_validation_and_conflicts(client, auth, world):
    u, _ = mkuser(client, auth)
    base = {"full_name": "A B", "username": uname(), "email": f"{uname()}@example.com", "role": "ADMIN"}
    assert client.post(f"{API}/users", headers=auth("owner"), json={**base, "username": u["username"]}).status_code == 409
    assert client.post(f"{API}/users", headers=auth("owner"), json={**base, "email": u["email"].upper()}).status_code == 409
    assert client.post(f"{API}/users", headers=auth("owner"), json={**base, "role": "OWNER"}).status_code == 422
    assert client.post(f"{API}/users", headers=auth("owner"), json={**base, "temporary_password": "weak"}).status_code == 422
    assert client.post(f"{API}/users", headers=auth("owner"), json={**base, "email": "not-an-email"}).status_code == 422
    assert client.post(f"{API}/users", headers=auth("owner"), json={**base, "farm_ids": [world["farmC"]]}).status_code == 403   # someone else's farm
    r = client.post(f"{API}/users", headers=auth("owner"), json={})
    assert r.status_code == 422 and {e["field"] for e in r.get_json()["errors"]} >= {"full_name", "username", "email", "role"}


def test_user_list_get_filters_and_scoping(client, auth, world):
    u, _ = mkuser(client, auth, role="ADMIN")
    ids = [x["user_id"] for x in ok(client.get(f"{API}/users?per_page=100", headers=auth("owner")))]
    assert u["user_id"] in ids and world["owner"] not in ids and world["owner2"] not in ids
    only = ok(client.get(f"{API}/users?role=ADMIN&q={u['username']}", headers=auth("owner")))
    assert [x["user_id"] for x in only] == [u["user_id"]]
    assert ok(client.get(f"{API}/users?q=%25", headers=auth("owner"))) == []                      # '%' is matched literally
    assert client.get(f"{API}/users?role=OWNER", headers=auth("owner")).status_code == 400
    assert client.get(f"{API}/users?sort_by=password_hash", headers=auth("owner")).status_code == 400
    one = ok(client.get(f"{API}/users/{u['user_id']}", headers=auth("owner")))
    assert one["username"] == u["username"] and "farms" in one
    # another owner cannot see this owner's users
    assert client.get(f"{API}/users/{u['user_id']}", headers=auth("owner2")).status_code == 404
    assert ok(client.get(f"{API}/users?q={u['username']}", headers=auth("owner2"))) == []
    # owners are never manageable
    assert client.get(f"{API}/users/{world['owner2']}", headers=auth("owner")).status_code == 404
    assert client.patch(f"{API}/users/{world['owner']}/status", headers=auth("owner"), json={"status": "INACTIVE"}).status_code == 403   # self


def test_update_user_and_status_takes_effect_immediately(client, auth):
    u, creds = mkuser(client, auth, role="ADMIN")
    h = bearer(client, creds, new_password="Brand!New1Pass")
    assert client.get(f"{API}/auth/profile", headers=h).status_code == 200
    d = ok(client.put(f"{API}/users/{u['user_id']}", headers=auth("owner"), json={"full_name": "Renamed Person", "phone_number": "0712345678"}))
    assert d["full_name"] == "Renamed Person"
    assert client.put(f"{API}/users/{u['user_id']}", headers=auth("owner"), json={"role": "OWNER", "password_hash": "x"}).status_code == 400   # nothing updatable sent
    d = ok(client.patch(f"{API}/users/{u['user_id']}/status", headers=auth("owner"), json={"status": "SUSPENDED", "reason": "test"}))
    assert d["account_status"] == "SUSPENDED"
    assert client.get(f"{API}/auth/profile", headers=h).status_code == 403                                     # live token stops working at once
    assert client.post(f"{API}/auth/login", json={"identifier": creds["identifier"], "password": "Brand!New1Pass"}).status_code == 403
    assert client.patch(f"{API}/users/{u['user_id']}/status", headers=auth("owner"), json={"status": "DELETED"}).status_code == 422
    ok(client.patch(f"{API}/users/{u['user_id']}/status", headers=auth("owner"), json={"status": "ACTIVE"}))
    assert client.post(f"{API}/auth/login", json={"identifier": creds["identifier"], "password": "Brand!New1Pass"}).status_code == 200


def test_role_change_keeps_farm_role_in_sync(client, auth, world):
    u, creds = mkuser(client, auth, role="AGRONOMIST", farm_ids=[world["farmA"]])
    h = bearer(client, creds, new_password="Brand!New1Pass")
    assert client.get(f"{API}/farms/{world['farmA']}/users", headers=h).status_code == 403
    d = ok(client.put(f"{API}/users/{u['user_id']}/role", headers=auth("owner"), json={"role": "ADMIN"}))
    assert d["role"] == "ADMIN"
    me = ok(client.get(f"{API}/auth/profile", headers=h))
    assert me["role"] == "ADMIN" and me["farms"][0]["role"] == "ADMIN" and "inventory.issue" in me["permissions"]
    assert client.put(f"{API}/users/{u['user_id']}/role", headers=auth("owner"), json={"role": "OWNER"}).status_code == 422


def test_owner_reset_password(client, auth):
    u, creds = mkuser(client, auth)
    h = bearer(client, creds, new_password="Brand!New1Pass")
    d = ok(client.post(f"{API}/users/{u['user_id']}/reset-password", headers=auth("owner")))
    assert d["temporary_password"] and client.post(f"{API}/auth/login", json={"identifier": creds["identifier"], "password": "Brand!New1Pass"}).status_code == 401
    h2 = bearer(client, {"identifier": creds["identifier"], "password": d["temporary_password"]})
    assert client.get(f"{API}/farms", headers=h2).status_code == 403                                            # must change password again


# ====================================================================== farms
def test_create_farm(client, auth, app):
    from app.database.db_helpers import fetch_all
    f = mkfarm(client, auth, farm_name="Ol Kalou Farm")
    assert f["county_id"] == 32 and f["county"] == "Nakuru" and f["farm_code"].startswith("FRM-") and f["my_role"] == "OWNER"
    assert f["currency"] == "KES" and f["timezone"] == "Africa/Nairobi" and f["summary"]["blocks_count"] == 0
    with app.app_context():
        wl = fetch_all("SELECT latitude, is_primary FROM weather_locations WHERE farm_id = %s", (f["farm_id"],))
    assert len(wl) == 1 and wl[0]["is_primary"] == 1


def test_create_farm_rules(client, auth):
    body = {"farm_name": "Rules Farm"}
    assert client.post(f"{API}/farms", headers=auth("admin"), json=body).status_code == 403
    assert client.post(f"{API}/farms", headers=auth("agro"), json=body).status_code == 403
    assert client.post(f"{API}/farms", headers=auth("owner"), json={**body, "county": "Atlantis"}).status_code == 422
    assert client.post(f"{API}/farms", headers=auth("owner"), json={**body, "latitude": -1.2}).status_code == 422          # lat without lon
    assert client.post(f"{API}/farms", headers=auth("owner"), json={**body, "latitude": 95, "longitude": 36}).status_code == 422
    assert client.post(f"{API}/farms", headers=auth("owner"), json={**body, "farm_code": "bad code!"}).status_code == 422
    assert client.post(f"{API}/farms", headers=auth("owner"), json={**body, "total_acreage": -5}).status_code == 422
    code = "CODE-" + uuid.uuid4().hex[:5].upper()
    ok(client.post(f"{API}/farms", headers=auth("owner"), json={**body, "farm_code": code.lower()}), 201)
    assert client.post(f"{API}/farms", headers=auth("owner"), json={**body, "farm_code": code}).status_code == 409


def test_list_and_get_farms_are_scoped(client, auth, world):
    own = {f["farm_id"] for f in ok(client.get(f"{API}/farms?per_page=100", headers=auth("owner")))}
    assert {world["farmA"], world["farmB"]} <= own and world["farmC"] not in own
    adm = ok(client.get(f"{API}/farms", headers=auth("admin")))
    assert [f["farm_id"] for f in adm] == [world["farmA"]]
    assert [f["farm_id"] for f in ok(client.get(f"{API}/farms", headers=auth("owner2")))][:1] == [world["farmC"]]
    assert client.get(f"{API}/farms?farm_id={world['farmB']}", headers=auth("admin")).status_code == 403
    assert ok(client.get(f"{API}/farms/{world['farmA']}", headers=auth("admin")))["my_role"] == "ADMIN"
    assert client.get(f"{API}/farms/{world['farmB']}", headers=auth("admin")).status_code == 403
    assert client.get(f"{API}/farms/{world['farmC']}", headers=auth("owner")).status_code == 403
    assert client.get(f"{API}/farms/{uuid.uuid4()}", headers=auth("owner")).status_code == 403
    q = ok(client.get(f"{API}/farms?q=Farm%20A", headers=auth("owner")))
    assert any(f["farm_id"] == world["farmA"] for f in q)


def test_update_farm(client, auth, world):
    f = mkfarm(client, auth, total_acreage=50)
    fid = f["farm_id"]
    assert client.put(f"{API}/farms/{world['farmA']}", headers=auth("admin"), json={"farm_name": "Hijack"}).status_code == 403
    d = ok(client.put(f"{API}/farms/{fid}", headers=auth("owner"), json={"farm_name": "Renamed", "county": "Kiambu", "owner_user_id": world["admin"]}))
    assert d["farm_name"] == "Renamed" and d["county"] == "Kiambu" and d["owner_user_id"] == world["owner"]      # ownership cannot change
    ok(client.post(f"{API}/blocks", headers=auth("owner"), json={"farm_id": fid, "block_name": "Big", "acreage": 40}), 201)
    r = client.put(f"{API}/farms/{fid}", headers=auth("owner"), json={"total_acreage": 30})
    assert r.status_code == 422 and "40" in r.get_json()["errors"][0]["message"]
    nocoord = mkfarm(client, auth, latitude=None, longitude=None)["farm_id"]
    assert client.put(f"{API}/farms/{nocoord}", headers=auth("owner"), json={"latitude": -1.0}).status_code == 422     # lat without lon
    assert ok(client.put(f"{API}/farms/{fid}", headers=auth("owner"), json={"latitude": -1.2, "longitude": 36.8}))["latitude"] == -1.2
    assert client.put(f"{API}/farms/{fid}", headers=auth("owner"), json={}).status_code == 400


def test_farm_user_assignment_lifecycle(client, auth, world):
    f = mkfarm(client, auth)
    fid = f["farm_id"]
    u, creds = mkuser(client, auth, role="AGRONOMIST")
    h = bearer(client, creds, new_password="Brand!New1Pass")
    assert client.get(f"{API}/farms/{fid}", headers=h).status_code == 403
    d = ok(client.post(f"{API}/farms/{fid}/users", headers=auth("owner"), json={"user_id": u["user_id"]}), 201)
    assert d["role"] == "AGRONOMIST"
    assert client.post(f"{API}/farms/{fid}/users", headers=auth("owner"), json={"user_id": u["user_id"]}).status_code == 409
    assert client.get(f"{API}/farms/{fid}", headers=h).status_code == 200                                     # access starts immediately
    assert [x["user_id"] for x in ok(client.get(f"{API}/farms/{fid}/users", headers=auth("owner")))] == [u["user_id"]]
    assert client.get(f"{API}/farms/{fid}/users", headers=h).status_code == 403
    assert client.post(f"{API}/farms/{fid}/users", headers=h, json={"user_id": world["admin"]}).status_code == 403
    assert client.post(f"{API}/farms/{fid}/users", headers=auth("owner2"), json={"user_id": u["user_id"]}).status_code == 403   # not their farm
    assert client.delete(f"{API}/farms/{fid}/users/{u['user_id']}", headers=auth("owner")).status_code == 200
    assert client.get(f"{API}/farms/{fid}", headers=h).status_code == 403                                     # access ends immediately
    assert client.delete(f"{API}/farms/{fid}/users/{u['user_id']}", headers=auth("owner")).status_code == 404
    ok(client.post(f"{API}/farms/{fid}/users", headers=auth("owner"), json={"user_id": u["user_id"]}), 201)    # re-activation
    assert client.get(f"{API}/farms/{fid}", headers=h).status_code == 200
    assert client.post(f"{API}/farms/{fid}/users", headers=auth("owner"), json={"user_id": world["owner2"]}).status_code == 404   # other owners are not assignable


# ====================================================================== blocks
def test_block_create_and_capacity(client, auth, world):
    f = mkfarm(client, auth, total_acreage=10)
    fid = f["farm_id"]
    b1 = ok(client.post(f"{API}/blocks", headers=auth("owner"), json={"farm_id": fid, "block_name": "North", "acreage": 6, "irrigation_type": "drip", "soil_type": "Loam"}), 201)
    assert b1["block_code"] == "B01" and b1["irrigation_type"] == "DRIP" and b1["status"] == "ACTIVE"
    b2 = ok(client.post(f"{API}/blocks", headers=auth("owner"), json={"farm_id": fid, "block_name": "South", "acreage": 4}), 201)
    assert b2["block_code"] == "B02"
    r = client.post(f"{API}/blocks", headers=auth("owner"), json={"farm_id": fid, "block_name": "Extra", "acreage": 0.5})
    assert r.status_code == 422 and "remain" in r.get_json()["errors"][0]["message"]
    assert client.post(f"{API}/blocks", headers=auth("owner"), json={"farm_id": fid, "block_name": "Dup", "acreage": 0.1, "block_code": "b01"}).status_code in (409, 422)
    for who in ("admin", "agro"):
        assert client.post(f"{API}/blocks", headers=auth(who), json={"farm_id": world["farmA"], "block_name": "Nope", "acreage": 1}).status_code == 403
    assert client.post(f"{API}/blocks", headers=auth("owner"), json={"farm_id": world["farmC"], "block_name": "Nope", "acreage": 1}).status_code == 403
    assert client.post(f"{API}/blocks", headers=auth("owner"), json={"farm_id": fid, "block_name": "Z", "acreage": 0}).status_code == 422
    assert client.post(f"{API}/blocks", headers=auth("owner"), json={"farm_id": fid, "block_name": "Z", "acreage": 1, "irrigation_type": "LASER"}).status_code == 422


def test_block_list_get_scoping(client, auth, world):
    ids = lambda r: {b["block_id"] for b in ok(r)}
    assert ids(client.get(f"{API}/blocks?per_page=100", headers=auth("owner"))) >= {world["blockA"], world["blockB"]}
    adm = ids(client.get(f"{API}/blocks?per_page=100", headers=auth("admin")))
    assert world["blockA"] in adm and world["blockB"] not in adm
    assert world["blockB"] not in ids(client.get(f"{API}/blocks?per_page=100", headers=auth("agro")))
    assert client.get(f"{API}/blocks?farm_id={world['farmB']}", headers=auth("admin")).status_code == 403
    assert client.get(f"{API}/blocks/{world['blockA']}", headers=auth("agro")).status_code == 200
    assert client.get(f"{API}/blocks/{world['blockB']}", headers=auth("agro")).status_code == 403
    assert client.get(f"{API}/blocks/{uuid.uuid4()}", headers=auth("owner")).status_code == 404


def test_block_update_delete_and_history(client, auth, app):
    from app.database.db_helpers import execute, fetch_one
    f = mkfarm(client, auth, total_acreage=20)
    fid = f["farm_id"]
    b = ok(client.post(f"{API}/blocks", headers=auth("owner"), json={"farm_id": fid, "block_name": "Plot", "acreage": 10}), 201)
    bid = b["block_id"]
    cid = str(uuid.uuid4())
    with app.app_context():
        owner_id = fetch_one("SELECT owner_user_id AS o FROM farms WHERE farm_id=%s", (fid,))["o"]
        execute("INSERT INTO production_cycles (cycle_id, farm_id, block_id, crop_id, planting_date, planted_area, cycle_status, created_by) "
                "VALUES (%s,%s,%s,1,'2026-10-01',8,'ACTIVE',%s)", (cid, fid, bid, owner_id))
    detail = ok(client.get(f"{API}/blocks/{bid}", headers=auth("owner")))
    assert detail["cycles"][0]["crop_name"] == "Tomatoes"
    listed = [x for x in ok(client.get(f"{API}/blocks?farm_id={fid}", headers=auth("owner")))][0]
    assert listed["open_cycles"] == 1 and listed["current_crops"] == "Tomatoes"
    r = client.put(f"{API}/blocks/{bid}", headers=auth("owner"), json={"acreage": 5})
    assert r.status_code == 422 and "8" in r.get_json()["errors"][0]["message"]
    d = ok(client.put(f"{API}/blocks/{bid}", headers=auth("owner"), json={"block_name": "Plot Renamed", "farm_id": str(uuid.uuid4()), "acreage": 12}))
    assert d["block_name"] == "Plot Renamed" and d["farm_id"] == fid and d["acreage"] == 12
    assert client.put(f"{API}/blocks/{bid}", headers=auth("owner"), json={"acreage": 25}).status_code == 422            # exceeds farm total
    assert client.put(f"{API}/blocks/{bid}", headers=auth("admin"), json={"block_name": "x"}).status_code == 403
    assert client.delete(f"{API}/blocks/{bid}", headers=auth("owner")).status_code == 409                               # active cycle
    with app.app_context():
        execute("UPDATE production_cycles SET cycle_status='COMPLETED' WHERE cycle_id=%s", (cid,))
    assert client.delete(f"{API}/blocks/{bid}", headers=auth("owner")).status_code == 200
    assert client.get(f"{API}/blocks/{bid}", headers=auth("owner")).status_code == 404
    with app.app_context():                                                                                             # history preserved
        assert fetch_one("SELECT deleted_at FROM farm_blocks WHERE block_id=%s", (bid,))["deleted_at"] is not None
        assert fetch_one("SELECT cycle_id FROM production_cycles WHERE cycle_id=%s", (cid,)) is not None


def test_audit_trail_for_management_actions(client, auth, app, world):
    from app.database.db_helpers import fetch_all
    f = mkfarm(client, auth)
    with app.app_context():
        rows = fetch_all("SELECT action, module_name, user_id, new_values FROM audit_logs WHERE farm_id = %s", (f["farm_id"],))
    assert any(r["action"] == "CREATE" and r["module_name"] == "farms" and r["user_id"] == world["owner"] for r in rows)
    assert not any("password" in str(r) for r in rows)
