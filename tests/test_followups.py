"""Frontend follow-ups: showing the signed-in user's profile photo, and a read-only input picker for agronomists."""
from io import BytesIO

from test_batch1 import API, PNG, ok
from test_batch2 import ctx, rec, mkcycle
from test_batch3 import mkitem_api


def _up(client, h, data=PNG, name="me.png"):
    return client.post(f"{API}/auth/profile/photo", headers=h, data={"photo": (BytesIO(data), name)}, content_type="multipart/form-data")


def test_profile_photo_can_be_shown_and_is_replaced(client, auth):
    h = auth("agro")
    assert client.get(f"{API}/auth/profile/photo", headers=h).status_code == 404            # nothing uploaded yet
    assert ok(client.get(f"{API}/auth/profile", headers=h))["profile_photo_url"] is None
    d = ok(_up(client, h))
    assert d["url"] == "/api/v1/auth/profile/photo" and d["file_id"] and d["profile_photo"].endswith(".png")
    r = client.get(f"{API}/auth/profile/photo", headers=h)
    assert r.status_code == 200 and r.mimetype == "image/png" and r.data.startswith(b"\x89PNG")
    assert r.headers["Content-Security-Policy"].startswith("default-src 'none'")
    assert ok(client.get(f"{API}/auth/profile", headers=h))["profile_photo_url"] == "/api/v1/auth/profile/photo"
    # the file id works with the generic endpoint too (own file)
    assert client.get(f"{API}/files/{d['file_id']}", headers=h).status_code == 200
    # replacing keeps one live photo; the old file id stops working
    d2 = ok(_up(client, h, PNG + b"\x01"))
    assert d2["file_id"] != d["file_id"] and d2["profile_photo"] != d["profile_photo"]
    assert client.get(f"{API}/files/{d['file_id']}", headers=h).status_code == 404
    assert client.get(f"{API}/auth/profile/photo", headers=h).status_code == 200


def test_profile_photo_is_private_and_needs_login(client, auth):
    _up(client, auth("admin"))
    assert client.get(f"{API}/auth/profile/photo").status_code == 401
    # another user never receives the admin's photo from this endpoint
    other = auth("owner")
    r = client.get(f"{API}/auth/profile/photo", headers=other)
    assert r.status_code in (404, 200) and (r.status_code == 404 or ok(client.get(f"{API}/auth/profile", headers=other))["profile_photo_url"])


def test_agronomist_input_picker_is_read_only_and_cost_free(client, auth):
    c = ctx(client, auth)
    item = mkitem_api(client, c, "Mancozeb 80WP", 10, 900, reorder=15, category_id=4, brand_name="Dithane")
    inactive = mkitem_api(client, c, "Old product", 5, 100)
    assert client.put(f"{API}/inventory/items/{inactive['item_id']}", headers=c["admin"], json={"status": "INACTIVE"}).status_code == 200
    assert client.get(f"{API}/inventory/items", headers=c["agro"]).status_code == 403            # full inventory stays closed to agronomists
    rows = ok(client.get(f"{API}/inventory/lookup?farm_id={c['farm']}", headers=c["agro"]))
    assert [r["item_name"] for r in rows] == ["Mancozeb 80WP"]                                     # active items only
    r = rows[0]
    assert r["item_id"] == item["item_id"] and r["unit_of_measure"] == "KG" and float(r["current_quantity"]) == 10 and r["is_low_stock"] is True
    for secret in ("average_unit_cost", "stock_value", "supplier_id", "opening_unit_cost", "reorder_level"):
        assert secret not in r
    assert [x["item_name"] for x in ok(client.get(f"{API}/inventory/lookup?farm_id={c['farm']}&q=dith", headers=c["agro"]))] == ["Mancozeb 80WP"]
    assert ok(client.get(f"{API}/inventory/lookup?farm_id={c['farm']}&q=zzz", headers=c["agro"])) == []
    assert len(ok(client.get(f"{API}/inventory/lookup", headers=c["admin"]))) == 1                 # admins can use it too
    # the picked item really can be used on a record by an agronomist
    cid = mkcycle(client, c)["cycle_id"]
    d = rec(client, c, cid, activity="SPRAYING", inputs=[{"inventory_item_id": item["item_id"], "quantity_used": 2}])
    assert d["inputs"][0]["item_name"] == "Mancozeb 80WP"


def test_input_picker_respects_farm_boundaries(client, auth):
    c, other = ctx(client, auth), ctx(client, auth)
    mkitem_api(client, other, "Other farm item", 5, 10)
    assert client.get(f"{API}/inventory/lookup?farm_id={other['farm']}", headers=c["agro"]).status_code == 403
    assert all(r["item_name"] != "Other farm item" for r in ok(client.get(f"{API}/inventory/lookup", headers=c["agro"])))
    assert client.get(f"{API}/inventory/lookup?farm_id=not-a-uuid", headers=c["agro"]).status_code in (400, 422)
    assert client.get(f"{API}/inventory/lookup").status_code == 401
