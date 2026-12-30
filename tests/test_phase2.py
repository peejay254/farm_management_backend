import io
import pytest
from werkzeug.datastructures import FileStorage

from conftest import PW, login

A = "/api/v1/auth"
T = "/api/v1/_t"


# ============================================================ infrastructure
def test_health(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200 and r.get_json()["success"] is True


def test_unknown_route_uses_json_envelope(client):
    r = client.get("/api/v1/nope")
    assert r.status_code == 404 and r.get_json() == {"success": False, "message": "Resource not found", "errors": []}


def test_unhandled_error_hides_internals(client):
    r = client.post(f"{T}/boom")
    body = r.get_json()
    assert r.status_code == 500 and "secret" not in str(body) and body["success"] is False


def test_security_headers(client):
    r = client.get("/api/v1/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["Cache-Control"] == "no-store"


def test_mysql_error_translation(client, world):
    assert client.post(f"{T}/dup").status_code == 409
    r = client.post(f"{T}/negstock")
    assert r.status_code == 422 and "negative" in r.get_json()["message"]


def test_transaction_rollback_and_commit(client):
    assert client.post(f"{T}/tx-fail").get_json()["rows"] == 0        # nested + exception => nothing persisted
    assert client.post(f"{T}/tx-ok").get_json()["rows"] == 1


# ============================================================ authentication
def test_login_success_shape_and_no_secrets(client, world):
    r = login(client, "owner_u")
    body = r.get_json()
    assert r.status_code == 200 and body["success"]
    d = body["data"]
    assert {"access_token", "refresh_token", "token_type", "expires_in", "user"} <= d.keys()
    assert d["user"]["role"] == "OWNER"
    text = r.get_data(as_text=True).lower()
    assert "password_hash" not in text and "scrypt" not in text


def test_login_by_email(client, world):
    assert client.post(f"{A}/login", json={"identifier": "OWNER@example.com", "password": PW}).status_code == 200


def test_login_wrong_password_and_unknown_user_look_identical(client, world):
    a = login(client, "owner_u", "wrong")
    b = login(client, "ghost_user", "wrong")
    assert a.status_code == b.status_code == 401 and a.get_json() == b.get_json()


def test_login_validation(client):
    r = client.post(f"{A}/login", json={"identifier": "x"})
    assert r.status_code == 422 and r.get_json()["errors"][0]["field"] == "password"
    assert client.post(f"{A}/login", data="not json", content_type="text/plain").status_code == 400


def test_inactive_account_cannot_login(client, world):
    assert login(client, "suspended_u").status_code == 403


def test_lockout_after_repeated_failures(client, world, app):
    from app.database.db_helpers import execute
    for _ in range(5):
        assert login(client, "owner2_u", "bad").status_code == 401
    r = login(client, "owner2_u")                                     # correct password but locked
    assert r.status_code == 403 and "locked" in r.get_json()["message"].lower()
    with app.app_context():
        execute("UPDATE users SET locked_until = NULL WHERE username = 'owner2_u'")
    assert login(client, "owner2_u").status_code == 200


def test_protected_requires_valid_token(client, auth):
    assert client.get(f"{T}/protected").status_code == 401
    assert client.get(f"{T}/protected", headers={"Authorization": "Bearer garbage"}).status_code == 401
    assert client.get(f"{T}/protected", headers=auth("owner")).status_code == 200


def test_refresh_token_cannot_be_used_as_access_token(client, tokens):
    r = client.get(f"{T}/protected", headers={"Authorization": "Bearer " + tokens("owner")["refresh_token"]})
    assert r.status_code == 401


def test_expired_and_tampered_tokens(client, app):
    import jwt, datetime
    from app.middleware.authentication import ISSUER
    now = datetime.datetime.now(datetime.timezone.utc)
    expired = jwt.encode({"sub": "x", "type": "access", "jti": "j", "iat": now - datetime.timedelta(hours=2), "exp": now - datetime.timedelta(hours=1), "iss": ISSUER}, "j" * 40, "HS256")
    assert client.get(f"{T}/protected", headers={"Authorization": f"Bearer {expired}"}).get_json()["message"] == "Token has expired"
    wrong_key = jwt.encode({"sub": "x", "type": "access", "jti": "j", "iat": now, "exp": now + datetime.timedelta(hours=1), "iss": ISSUER}, "k" * 40, "HS256")
    assert client.get(f"{T}/protected", headers={"Authorization": f"Bearer {wrong_key}"}).status_code == 401
    none_alg = jwt.encode({"sub": "x"}, None, algorithm="none")
    assert client.get(f"{T}/protected", headers={"Authorization": f"Bearer {none_alg}"}).status_code == 401


def test_refresh_rotation_and_reuse_detection(client, world):
    d = login(client, "admin_u").get_json()["data"]
    r1 = client.post(f"{A}/refresh", json={"refresh_token": d["refresh_token"]})
    assert r1.status_code == 200
    new = r1.get_json()["data"]
    assert new["refresh_token"] != d["refresh_token"]
    # replaying the OLD refresh token is treated as theft -> everything revoked
    assert client.post(f"{A}/refresh", json={"refresh_token": d["refresh_token"]}).status_code == 401
    assert client.post(f"{A}/refresh", json={"refresh_token": new["refresh_token"]}).status_code == 401


def test_logout_revokes_access_token(client, world):
    d = login(client, "agro_u").get_json()["data"]
    h = {"Authorization": "Bearer " + d["access_token"]}
    assert client.get(f"{T}/protected", headers=h).status_code == 200
    assert client.post(f"{A}/logout", headers=h, json={"refresh_token": d["refresh_token"]}).status_code == 200
    assert client.get(f"{T}/protected", headers=h).status_code == 401
    assert client.post(f"{A}/refresh", json={"refresh_token": d["refresh_token"]}).status_code == 401


def test_profile_lists_permissions_and_farms(client, auth, world):
    d = client.get(f"{A}/profile", headers=auth("admin")).get_json()["data"]
    assert d["role"] == "ADMIN" and "inventory.issue" in d["permissions"]
    assert [f["farm_id"] for f in d["farms"]] == [world["farmA"]] and d["farms"][0]["role"] == "ADMIN"
    assert "password_hash" not in d


def test_must_change_password_flow(client, world):
    d = login(client, "pending_u").get_json()["data"]
    h = {"Authorization": "Bearer " + d["access_token"]}
    assert client.get(f"{T}/protected", headers=h).status_code == 403          # blocked everywhere else
    assert client.get(f"{A}/profile", headers=h).status_code == 200            # profile allowed
    assert client.put(f"{A}/change-password", headers=h, json={"current_password": PW, "new_password": "weak"}).status_code == 422
    assert client.put(f"{A}/change-password", headers=h, json={"current_password": "nope", "new_password": "N3wStrong!pass"}).status_code == 422
    r = client.put(f"{A}/change-password", headers=h, json={"current_password": PW, "new_password": "N3wStrong!pass"})
    assert r.status_code == 200
    h2 = {"Authorization": "Bearer " + r.get_json()["data"]["access_token"]}
    assert client.get(f"{T}/protected", headers=h2).status_code == 200          # unlocked now
    assert client.get(f"{T}/protected", headers=h).status_code == 401           # old token revoked
    assert login(client, "pending_u", "N3wStrong!pass").status_code == 200
    assert login(client, "pending_u", PW).status_code == 401


def test_audit_log_written_without_secrets(client, world, app):
    from app.database.db_helpers import fetch_all
    login(client, "owner_u")
    with app.app_context():
        rows = fetch_all("SELECT action, ip_address, previous_values, new_values FROM audit_logs WHERE user_id = %s", (world["owner"],))
    assert any(r["action"] == "LOGIN" for r in rows)
    assert not any("password" in str(r) for r in rows)


# ============================================================ RBAC & farm scoping
def test_system_permission_decorators(client, auth):
    assert client.post(f"{T}/create-user-perm", headers=auth("owner")).status_code == 200
    assert client.post(f"{T}/create-user-perm", headers=auth("admin")).status_code == 403
    assert client.post(f"{T}/create-user-perm", headers=auth("agro")).status_code == 403
    assert client.get(f"{T}/owner-only", headers=auth("agro")).status_code == 403
    assert client.get(f"{T}/owner-only", headers=auth("owner")).status_code == 200


def test_owner_has_oversight_but_not_edit_rights(client, auth, world):
    fa = world["farmA"]
    assert client.get(f"{T}/farm/{fa}/production.view", headers=auth("owner")).get_json()["role"] == "OWNER"
    assert client.get(f"{T}/farm/{fa}/inventory.view", headers=auth("owner")).status_code == 200
    for perm in ("production.create", "production.edit_any", "harvest.create", "inventory.issue"):
        assert client.get(f"{T}/farm/{fa}/{perm}", headers=auth("owner")).status_code == 403, perm


def test_admin_permissions(client, auth, world):
    fa = world["farmA"]
    for perm in ("inventory.issue", "inventory.stock_in", "production.approve", "production.edit_any", "sales.create", "expenses.view"):
        assert client.get(f"{T}/farm/{fa}/{perm}", headers=auth("admin")).status_code == 200, perm
    for perm in ("users.create", "users.assign_role", "farms.create", "settings.manage", "harvest.create"):
        assert client.get(f"{T}/farm/{fa}/{perm}", headers=auth("admin")).status_code == 403, perm


def test_agronomist_permissions(client, auth, world):
    fa = world["farmA"]
    for perm in ("production.create", "harvest.create", "scouting.create", "weather.view"):
        assert client.get(f"{T}/farm/{fa}/{perm}", headers=auth("agro")).status_code == 200, perm
    for perm in ("inventory.issue", "inventory.stock_in", "inventory.adjust", "production.approve", "production.edit_any",
                 "expenses.view", "users.create", "finance.view_summary"):
        assert client.get(f"{T}/farm/{fa}/{perm}", headers=auth("agro")).status_code == 403, perm


def test_cross_farm_access_denied(client, auth, world):
    # admin/agronomist are only on farm A; farm B is the same owner's farm, farm C belongs to someone else
    for who in ("admin", "agro"):
        assert client.get(f"{T}/farm/{world['farmB']}/farms.view", headers=auth(who)).status_code == 403
        assert client.get(f"{T}/block/{world['blockB']}/blocks.view", headers=auth(who)).status_code == 403
    assert client.get(f"{T}/farm/{world['farmC']}/farms.view", headers=auth("owner")).status_code == 403   # another owner's farm
    assert client.get(f"{T}/block/{world['blockA']}/blocks.view", headers=auth("admin")).status_code == 200


def test_record_level_authorisation_and_missing_records(client, auth):
    assert client.get(f"{T}/block/00000000-0000-4000-8000-000000000000/blocks.view", headers=auth("owner")).status_code == 404
    assert client.get(f"{T}/block/not-a-uuid/blocks.view", headers=auth("owner")).status_code == 400


def test_list_scoping(client, auth, world):
    own = client.get(f"{T}/blocks", headers=auth("owner")).get_json()
    assert {world["farmA"], world["farmB"]} <= set(own["scope"]) and world["farmC"] not in own["scope"] and own["rows"] >= 2
    adm = client.get(f"{T}/blocks", headers=auth("admin")).get_json()
    assert adm["scope"] == [world["farmA"]] and adm["rows"] == 1
    assert client.get(f"{T}/blocks?farm_id={world['farmB']}", headers=auth("admin")).status_code == 403
    assert client.get(f"{T}/blocks?farm_id={world['farmB']}", headers=auth("owner")).status_code == 200


def test_revoked_farm_assignment_removes_access(client, auth, world, app):
    from app.database.db_helpers import execute
    with app.app_context():
        execute("UPDATE farm_users SET status='REVOKED' WHERE user_id=%s", (world["agro"],))
    try:
        assert client.get(f"{T}/farm/{world['farmA']}/production.view", headers=auth("agro")).status_code == 403
    finally:
        with app.app_context():
            execute("UPDATE farm_users SET status='ACTIVE' WHERE user_id=%s", (world["agro"],))


# ============================================================ pagination
def test_pagination_and_sort_whitelist(client, auth):
    d = client.get(f"{T}/page?per_page=5&page=2&sort_dir=desc", headers=auth("owner")).get_json()
    assert d["n"] == 5 and d["meta"]["page"] == 2 and d["meta"]["total"] > 20
    assert client.get(f"{T}/page?sort_by=password_hash", headers=auth("owner")).status_code == 400
    assert client.get(f"{T}/page?per_page=abc", headers=auth("owner")).status_code == 400
    assert client.get(f"{T}/page?per_page=100000", headers=auth("owner")).get_json()["meta"]["per_page"] == 100


# ============================================================ validators & uploads (unit)
def test_validators(app):
    from app.utils.validators import validate, validate_password
    from app.utils.responses import ValidationError
    schema = {"name": {"type": "str", "required": True, "max": 5}, "qty": {"type": "decimal", "gt": 0, "places": 3},
              "d": {"type": "date"}, "e": {"type": "email"}, "s": {"type": "enum", "choices": ["A", "B"]}, "id": {"type": "uuid"}, "n": {"type": "int", "min": 1}}
    with app.test_request_context():
        ok = validate({"name": " ab ", "qty": "1.250", "d": "2026-12-15", "e": "A@B.CO", "s": "a", "evil": "x"}, schema)
        assert ok["name"] == "ab" and str(ok["qty"]) == "1.250" and ok["e"] == "a@b.co" and ok["s"] == "A" and "evil" not in ok
        for bad in ({"name": "toolong"}, {"name": "a", "qty": "0"}, {"name": "a", "qty": "1.2345"}, {"name": "a", "d": "15/12/2026"},
                    {"name": "a", "s": "Z"}, {"name": "a", "id": "x"}, {"name": "a", "n": True}, {"name": "a", "qty": "NaN"}, {}):
            with pytest.raises(ValidationError):
                validate(bad, schema)
        assert validate({"qty": "2"}, schema, partial=True) == {"qty": validate({"qty": "2"}, {"qty": schema["qty"]})["qty"]}
        validate_password("Abcdefg1")
        for bad_pw in ("short1A", "alllowercase1", "ALLUPPERCASE1", "NoDigitsHere", "Owner_u1Abc"):
            with pytest.raises(ValidationError):
                validate_password(bad_pw, username="owner_u")


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def _fs(data, name):
    return FileStorage(stream=io.BytesIO(data), filename=name)


def test_file_upload_validation(app):
    from app.utils.file_uploads import save_upload, safe_path
    from app.utils.responses import ValidationError
    with app.test_request_context():
        meta = save_upload(_fs(PNG, "My Crop Photo.PNG"), "scouting")
        assert meta["mime_type"] == "image/png" and meta["stored_name"].endswith(".png") and "My" not in meta["stored_name"]
        assert len(meta["checksum_sha256"]) == 64 and safe_path(meta["file_path"])
        assert save_upload(_fs(JPG, "a.jpeg"), "x")["stored_name"].endswith(".jpg")
        for data, name in ((b"<?php evil ?>", "shell.png"),          # content is not an image
                           (PNG, "x.jpg"),                              # extension / content mismatch
                           (PNG, "x.exe"), (b"", "e.png"), (PNG, "../../etc/passwd")):
            with pytest.raises(ValidationError):
                save_upload(_fs(data, name), "x")
        with pytest.raises(ValidationError):
            save_upload(_fs(PNG + b"0" * (6 * 1024 * 1024), "big.png"), "x")
        with pytest.raises(ValidationError):
            safe_path("../../etc/passwd")
