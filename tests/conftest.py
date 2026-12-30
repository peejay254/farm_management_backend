"""Test fixtures. Builds a throw-away MySQL database (schema + seed) and an app wired to it.

Environment (defaults in brackets):
  TEST_ADMIN_USER [root]  TEST_ADMIN_PASSWORD []   - an account that may CREATE DATABASE / CREATE USER (used via the mysql CLI)
  TEST_DB_NAME [farm_management_test]  TEST_DB_USER [fms_test]  TEST_DB_PASSWORD [fms_test_pw_1]  TEST_DB_HOST [127.0.0.1]
"""
import os
import pathlib
import subprocess

import pytest
from flask import Blueprint, g, request
from werkzeug.security import generate_password_hash

ROOT = pathlib.Path(__file__).resolve().parents[1]
TEST_DB = os.getenv("TEST_DB_NAME", "farm_management_test")
DB_USER = os.getenv("TEST_DB_USER", "fms_test")
DB_PASS = os.getenv("TEST_DB_PASSWORD", "fms_test_pw_1")
DB_HOST = os.getenv("TEST_DB_HOST", "127.0.0.1")
PW = "Str0ngPass!word"


def _mysql(sql_text):
    cmd = ["mysql", f"-u{os.getenv('TEST_ADMIN_USER', 'root')}"]
    if os.getenv("TEST_ADMIN_PASSWORD"):
        cmd.append(f"-p{os.environ['TEST_ADMIN_PASSWORD']}")
    subprocess.run(cmd, input=sql_text, text=True, check=True, capture_output=True)


@pytest.fixture(scope="session")
def database():
    schema = (ROOT / "database" / "schema.sql").read_text().replace("farm_management", TEST_DB)
    seed = (ROOT / "database" / "seed_data.sql").read_text().replace("farm_management", TEST_DB)
    _mysql(f"DROP DATABASE IF EXISTS {TEST_DB};")
    _mysql(schema)
    _mysql(seed)
    _mysql(f"CREATE USER IF NOT EXISTS '{DB_USER}'@'%' IDENTIFIED BY '{DB_PASS}'; GRANT ALL ON {TEST_DB}.* TO '{DB_USER}'@'%';")
    yield TEST_DB
    _mysql(f"DROP DATABASE IF EXISTS {TEST_DB};")


# --------------------------------------------------------------- test-only routes to exercise RBAC helpers
tbp = Blueprint("t", __name__, url_prefix="/api/v1/_t")


def _register_test_routes(app):
    from app.middleware.authentication import jwt_required
    from app.middleware.permissions import (permission_required, roles_required, require_farm_permission, farm_scope_sql,
                                            requested_farm_scope, require_entity_permission)
    from app.database.db_helpers import fetch_all, execute, transaction, insert_row, new_uuid, paginate
    from app.utils.validators import get_json_body

    @tbp.get("/protected")
    @jwt_required
    def protected():
        return {"ok": True, "user": g.current_user["username"]}

    @tbp.post("/create-user-perm")
    @jwt_required
    @permission_required("users.create")
    def perm_users():
        return {"ok": True}

    @tbp.get("/owner-only")
    @jwt_required
    @roles_required("OWNER")
    def owner_only():
        return {"ok": True}

    @tbp.get("/farm/<farm_id>/<perm>")
    @jwt_required
    def farm_perm(farm_id, perm):
        return {"role": require_farm_permission(farm_id, perm)}

    @tbp.get("/block/<block_id>/<perm>")
    @jwt_required
    def block_perm(block_id, perm):
        return {"farm_id": require_entity_permission("block", block_id, perm)}

    @tbp.get("/blocks")
    @jwt_required
    def blocks():
        ids = requested_farm_scope("blocks.view")
        clause, params = farm_scope_sql("b.farm_id", "blocks.view")
        rows = fetch_all(f"SELECT b.block_id FROM farm_blocks b WHERE {clause}", params)
        return {"scope": sorted(ids), "rows": len(rows)}

    @tbp.get("/page")
    @jwt_required
    def page():
        items, meta = paginate("SELECT permission_name FROM permissions", [], {"name": "permission_name", "id": "permission_id"}, "name")
        return {"n": len(items), "meta": meta}

    @tbp.post("/tx-fail")
    def tx_fail():
        try:
            with transaction():
                execute("INSERT INTO counties (county_id, county_name) VALUES (900, 'TX-A')")
                with transaction():                                        # nested joins the outer one
                    execute("INSERT INTO counties (county_id, county_name) VALUES (901, 'TX-B')")
                raise RuntimeError("boom")
        except RuntimeError:
            pass
        return {"rows": len(fetch_all("SELECT 1 FROM counties WHERE county_id IN (900, 901)"))}

    @tbp.post("/tx-ok")
    def tx_ok():
        with transaction():
            execute("INSERT INTO counties (county_id, county_name) VALUES (902, 'TX-C')")
        return {"rows": len(fetch_all("SELECT 1 FROM counties WHERE county_id = 902"))}

    @tbp.post("/dup")
    def dup():
        execute("INSERT INTO roles (role_name) VALUES ('OWNER')")           # unique violation -> 409
        return {}

    @tbp.post("/negstock")
    def negstock():
        execute("INSERT INTO inventory_items (item_id, farm_id, category_id, item_name, unit_of_measure, current_quantity) "
                "SELECT UUID(), farm_id, 1, 'neg', 'KG', -1 FROM farms LIMIT 1")   # CHECK ck_item_qty -> 422
        return {}

    @tbp.post("/boom")
    def boom():
        raise RuntimeError("secret internal detail")

    app.register_blueprint(tbp)


@pytest.fixture(scope="session")
def app(database):
    os.environ.setdefault("FLASK_ENV", "testing")
    from app import create_app
    app = create_app({
        "TESTING": True, "SECRET_KEY": "t" * 40, "JWT_SECRET_KEY": "j" * 40,
        "DB_HOST": DB_HOST, "DB_USER": DB_USER, "DB_PASSWORD": DB_PASS, "DB_NAME": database,
        "RATELIMIT_ENABLED": True, "AUTH_RATE_LIMIT": "100000 per minute",   # limiter stays on; the limit is just huge (see test_rate_limit_on_login)
         "UPLOAD_FOLDER": str(ROOT / "uploads" / "_test"),
        "PROPAGATE_EXCEPTIONS": False,
    })
    _register_test_routes(app)
    yield app


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture(scope="session")
def world(app):
    """Users and farms used by many tests. Returns ids."""
    from app.database.db_helpers import execute, fetch_one, new_uuid
    with app.app_context():
        rid = {r: fetch_one("SELECT role_id FROM roles WHERE role_name=%s", (r,))["role_id"] for r in ("OWNER", "ADMIN", "AGRONOMIST")}
        h = generate_password_hash(PW)
        ids = {k: new_uuid() for k in ("owner", "owner2", "admin", "agro", "pending", "suspended")}
        def mk(key, name, role, status="ACTIVE", must=0):
            execute("INSERT INTO users (user_id, full_name, username, email, password_hash, role_id, account_status, must_change_password) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)", (ids[key], name, key + "_u", f"{key}@example.com", h, rid[role], status, must))
        mk("owner", "Olive Owner", "OWNER"); mk("owner2", "Other Owner", "OWNER")
        mk("admin", "Adam Admin", "ADMIN"); mk("agro", "Agnes Agro", "AGRONOMIST")
        mk("pending", "Must Change", "AGRONOMIST", must=1); mk("suspended", "Sus Pended", "ADMIN", "SUSPENDED")
        ids.update(farmA=new_uuid(), farmB=new_uuid(), farmC=new_uuid(), blockA=new_uuid(), blockB=new_uuid())
        execute("INSERT INTO farms (farm_id, farm_name, farm_code, owner_user_id, county_id) VALUES (%s,'Farm A','FA',%s,22),(%s,'Farm B','FB',%s,32)",
                (ids["farmA"], ids["owner"], ids["farmB"], ids["owner"]))
        execute("INSERT INTO farms (farm_id, farm_name, farm_code, owner_user_id, county_id) VALUES (%s,'Farm C','FC',%s,1)", (ids["farmC"], ids["owner2"]))
        execute("INSERT INTO farm_blocks (block_id, farm_id, block_name, block_code, acreage) VALUES (%s,%s,'A1','A1',5),(%s,%s,'B1','B1',5)",
                (ids["blockA"], ids["farmA"], ids["blockB"], ids["farmB"]))
        # admin & agronomist are assigned to farm A only
        execute("INSERT INTO farm_users (farm_id, user_id, role_id) VALUES (%s,%s,%s),(%s,%s,%s)",
                (ids["farmA"], ids["admin"], rid["ADMIN"], ids["farmA"], ids["agro"], rid["AGRONOMIST"]))
    return ids


def login(client, username, password=PW):
    r = client.post("/api/v1/auth/login", json={"identifier": username, "password": password})
    return r


@pytest.fixture()
def tokens(client, world):
    cache = {}
    def get(key):
        if key not in cache:
            r = login(client, key + "_u")
            assert r.status_code == 200, r.get_json()
            cache[key] = r.get_json()["data"]
        return cache[key]
    return get


@pytest.fixture()
def auth(tokens):
    def h(key):
        return {"Authorization": "Bearer " + tokens(key)["access_token"]}
    return h
