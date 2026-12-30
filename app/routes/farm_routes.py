"""Farm management + farm/user assignment."""
import re
import secrets
import string

from flask import Blueprint, g, request

from app.database.db_helpers import execute, fetch_all, fetch_one, in_clause, like_pattern, new_uuid, paginate, transaction
from app.middleware.authentication import jwt_required
from app.middleware.permissions import (farm_role_name, permission_required, require_farm_permission, requested_farm_scope, role_id_by_name)
from app.models.database_models import ASSIGNABLE_ROLES
from app.services.audit_service import log_audit
from app.services.user_service import get_managed_user
from app.utils.responses import BadRequest, Conflict, NotFound, ValidationError, created, success
from app.utils.validators import get_json_body, parse_enum_arg, validate, validate_uuid_arg

bp = Blueprint("farms", __name__, url_prefix="/api/v1/farms")

FARM_SCHEMA = {
    "farm_name": {"type": "str", "required": True, "max": 150},
    "farm_code": {"type": "str", "max": 30},
    "county": {"type": "str", "max": 60},
    "county_id": {"type": "int", "min": 1, "max": 47},
    "sub_county": {"type": "str", "max": 80},
    "ward": {"type": "str", "max": 80},
    "physical_location": {"type": "str", "max": 255},
    "latitude": {"type": "decimal", "min": -90, "max": 90, "places": 6},
    "longitude": {"type": "decimal", "min": -180, "max": 180, "places": 6},
    "altitude_m": {"type": "int", "min": -100, "max": 6000},
    "total_acreage": {"type": "decimal", "min": 0, "max": 10000000, "places": 2},
    "description": {"type": "str", "max": 5000},
    "status": {"type": "enum", "choices": ["ACTIVE", "INACTIVE", "ARCHIVED"]},
}
_CODE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,29}$")


def _resolve_county(data):
    """Accept either county_id or a county name; returns county_id or None."""
    if data.get("county_id"):
        if not fetch_one("SELECT 1 AS x FROM counties WHERE county_id = %s", (data["county_id"],)):
            raise ValidationError("Validation failed", [{"field": "county_id", "message": "Unknown county"}])
        return data["county_id"]
    if data.get("county"):
        row = fetch_one("SELECT county_id FROM counties WHERE county_name = %s", (data["county"],))
        if not row:
            raise ValidationError("Validation failed", [{"field": "county", "message": "Unknown Kenyan county. Use the official county name"}])
        return row["county_id"]
    return None


def _check_coordinates(lat, lon):
    if (lat is None) != (lon is None):
        raise ValidationError("Validation failed", [{"field": "latitude", "message": "Latitude and longitude must be supplied together"}])


def _farm_code(data):
    if data.get("farm_code"):
        code = data["farm_code"].upper()
        if not _CODE.match(code):
            raise ValidationError("Validation failed", [{"field": "farm_code", "message": "Use 2-30 capital letters, digits, dash or underscore"}])
        return code
    for _ in range(20):
        code = "FRM-" + "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6))
        if not fetch_one("SELECT 1 AS x FROM farms WHERE farm_code = %s", (code,)):
            return code
    raise Conflict("Could not generate a unique farm code; please supply one")


def _sync_weather_location(farm_id, name, lat, lon, alt):
    """Keep one primary weather location per farm, driven by the farm's GPS point (used by the weather module)."""
    if lat is None:
        return
    row = fetch_one("SELECT location_id FROM weather_locations WHERE farm_id = %s AND is_primary = 1", (farm_id,))
    if row:
        execute("UPDATE weather_locations SET latitude = %s, longitude = %s, altitude = %s WHERE location_id = %s", (lat, lon, alt, row["location_id"]))
    else:
        execute("INSERT INTO weather_locations (location_id, farm_id, location_name, latitude, longitude, altitude, is_primary) VALUES (%s,%s,%s,%s,%s,%s,1)",
                (new_uuid(), farm_id, f"{name} (farm)"[:120], lat, lon, alt))


def farm_summary(farm_id):
    return fetch_one(
        "SELECT (SELECT COUNT(*) FROM farm_blocks b WHERE b.farm_id = f.farm_id AND b.deleted_at IS NULL) AS blocks_count, "
        "       (SELECT COALESCE(SUM(b.acreage),0) FROM farm_blocks b WHERE b.farm_id = f.farm_id AND b.deleted_at IS NULL AND b.status <> 'INACTIVE') AS blocks_acreage, "
        "       (SELECT COUNT(*) FROM production_cycles c WHERE c.farm_id = f.farm_id AND c.deleted_at IS NULL AND c.cycle_status IN ('ACTIVE','HARVESTING')) AS active_cycles, "
        "       (SELECT COUNT(*) FROM farm_users fu WHERE fu.farm_id = f.farm_id AND fu.status = 'ACTIVE') AS users_count "
        "FROM farms f WHERE f.farm_id = %s", (farm_id,))


def _present(f):
    return {k: f[k] for k in ("farm_id", "farm_name", "farm_code", "owner_user_id", "county_id", "county", "sub_county", "ward", "physical_location",
                              "latitude", "longitude", "altitude_m", "total_acreage", "currency", "timezone", "description", "status", "created_at")
            if k in f} | {"my_role": farm_role_name(f["farm_id"])}


def _get_farm(farm_id):
    f = fetch_one("SELECT f.*, c.county_name AS county FROM farms f LEFT JOIN counties c ON c.county_id = f.county_id "
                  "WHERE f.farm_id = %s AND f.deleted_at IS NULL", (farm_id,))
    if not f:
        raise NotFound("Farm not found")
    return f


@bp.post("")
@jwt_required
@permission_required("farms.create")
def create_farm():
    """POST /api/v1/farms  (OWNER)  body: farm_name (required), farm_code?, county|county_id?, sub_county?, ward?, physical_location?,
    latitude?+longitude?, altitude_m?, total_acreage?, description?   The caller becomes the farm's owner."""
    data = validate(get_json_body(), FARM_SCHEMA)
    _check_coordinates(data.get("latitude"), data.get("longitude"))
    county_id = _resolve_county(data)
    fid = new_uuid()
    with transaction():
        code = _farm_code(data)
        execute("INSERT INTO farms (farm_id, farm_name, farm_code, owner_user_id, county_id, sub_county, ward, physical_location, latitude, longitude, "
                "altitude_m, total_acreage, description, status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (fid, data["farm_name"], code, g.current_user["user_id"], county_id, data.get("sub_county"), data.get("ward"), data.get("physical_location"),
                 data.get("latitude"), data.get("longitude"), data.get("altitude_m"), data.get("total_acreage", 0), data.get("description"), data.get("status", "ACTIVE")))
        _sync_weather_location(fid, data["farm_name"], data.get("latitude"), data.get("longitude"), data.get("altitude_m"))
        log_audit("CREATE", "farms", fid, new={"farm_name": data["farm_name"], "farm_code": code}, farm_id=fid)
    g.pop("_farm_roles", None)                       # ownership changed: refresh cached access map
    f = _get_farm(fid)
    out = _present(f)
    out["summary"] = farm_summary(fid)
    return created(out, "Farm created successfully")


@bp.get("")
@jwt_required
@permission_required("farms.view")
def list_farms():
    """GET /api/v1/farms?status=&county_id=&q=&page=&per_page=&sort_by=farm_name|created_at|total_acreage|county&sort_dir=
    Only farms the caller owns or is assigned to."""
    marks, ids = in_clause(requested_farm_scope("farms.view"))
    where, params = [f"f.farm_id IN ({marks})", "f.deleted_at IS NULL"], list(ids)
    if request.args.get("status"):
        where.append("f.status = %s"); params.append(parse_enum_arg("status", ["ACTIVE", "INACTIVE", "ARCHIVED"]))
    if request.args.get("county_id"):
        try:
            where.append("f.county_id = %s"); params.append(int(request.args["county_id"]))
        except ValueError:
            raise BadRequest("county_id must be an integer")
    if request.args.get("q"):
        like = like_pattern(request.args["q"][:100])
        where.append("(f.farm_name LIKE %s OR f.farm_code LIKE %s OR f.physical_location LIKE %s)"); params += [like, like, like]
    sql = ("SELECT f.farm_id, f.farm_name, f.farm_code, f.county_id, c.county_name AS county, f.sub_county, f.latitude, f.longitude, f.total_acreage, "
           "f.status, f.created_at, "
           "(SELECT COUNT(*) FROM farm_blocks b WHERE b.farm_id = f.farm_id AND b.deleted_at IS NULL) AS blocks_count, "
           "(SELECT COUNT(*) FROM production_cycles pc WHERE pc.farm_id = f.farm_id AND pc.deleted_at IS NULL AND pc.cycle_status IN ('ACTIVE','HARVESTING')) AS active_cycles "
           "FROM farms f LEFT JOIN counties c ON c.county_id = f.county_id WHERE " + " AND ".join(where))
    items, meta = paginate(sql, params, {"farm_name": "f.farm_name", "created_at": "f.created_at", "total_acreage": "f.total_acreage", "county": "c.county_name"},
                           "farm_name", "f.farm_id")
    for it in items:
        it["my_role"] = farm_role_name(it["farm_id"])
    return success(items, "Farms retrieved", meta=meta)


@bp.get("/<farm_id>")
@jwt_required
def get_farm(farm_id):
    """GET /api/v1/farms/{farm_id}  -> farm details + summary counts"""
    farm_id = validate_uuid_arg(farm_id, "farm_id")
    require_farm_permission(farm_id, "farms.view")
    out = _present(_get_farm(farm_id))
    out["summary"] = farm_summary(farm_id)
    return success(out, "Farm retrieved")


@bp.put("/<farm_id>")
@jwt_required
def update_farm(farm_id):
    """PUT /api/v1/farms/{farm_id}  (OWNER)  any farm field except ownership. total_acreage cannot drop below the acreage already allocated to blocks."""
    farm_id = validate_uuid_arg(farm_id, "farm_id")
    require_farm_permission(farm_id, "farms.update")
    old = _get_farm(farm_id)
    data = validate(get_json_body(), FARM_SCHEMA, partial=True)
    if not data:
        raise BadRequest("Nothing to update")
    lat, lon = data.get("latitude", old["latitude"]), data.get("longitude", old["longitude"])
    _check_coordinates(lat, lon)
    changes = {k: v for k, v in data.items() if k not in ("county", "county_id", "farm_code")}
    if "county" in data or "county_id" in data:
        changes["county_id"] = _resolve_county(data)
    if "farm_code" in data and data["farm_code"]:
        changes["farm_code"] = _farm_code(data)
    with transaction():
        if "total_acreage" in changes and changes["total_acreage"] > 0:
            used = fetch_one("SELECT COALESCE(SUM(acreage),0) AS a FROM farm_blocks WHERE farm_id = %s AND deleted_at IS NULL AND status <> 'INACTIVE' FOR UPDATE", (farm_id,))["a"]
            if changes["total_acreage"] < used:
                raise ValidationError("Validation failed", [{"field": "total_acreage", "message": f"Blocks already use {used} acres; total acreage cannot be lower"}])
        execute("UPDATE farms SET " + ", ".join(f"{k} = %s" for k in changes) + " WHERE farm_id = %s", list(changes.values()) + [farm_id])
        if {"latitude", "longitude", "altitude_m"} & changes.keys() or "farm_name" in changes:
            _sync_weather_location(farm_id, changes.get("farm_name", old["farm_name"]), lat, lon, changes.get("altitude_m", old["altitude_m"]))
        log_audit("UPDATE", "farms", farm_id, previous={k: old.get(k) for k in changes}, new=changes, farm_id=farm_id)
    out = _present(_get_farm(farm_id))
    out["summary"] = farm_summary(farm_id)
    return success(out, "Farm updated")


# ------------------------------------------------------------------ farm users
@bp.get("/<farm_id>/users")
@jwt_required
def list_farm_users(farm_id):
    """GET /api/v1/farms/{farm_id}/users?status=ACTIVE|REVOKED  (OWNER)"""
    farm_id = validate_uuid_arg(farm_id, "farm_id")
    require_farm_permission(farm_id, "users.view")
    where, params = ["fu.farm_id = %s"], [farm_id]
    if request.args.get("status"):
        where.append("fu.status = %s"); params.append(parse_enum_arg("status", ["ACTIVE", "REVOKED"]))
    rows = fetch_all("SELECT u.user_id, u.full_name, u.username, u.email, u.phone_number, r.role_name AS role, u.account_status, fu.status AS assignment_status, "
                     "fu.assigned_at, fu.revoked_at FROM farm_users fu JOIN users u ON u.user_id = fu.user_id JOIN roles r ON r.role_id = fu.role_id "
                     "WHERE " + " AND ".join(where) + " ORDER BY u.full_name", params)
    return success(rows, "Farm users retrieved")


@bp.post("/<farm_id>/users")
@jwt_required
def assign_farm_user(farm_id):
    """POST /api/v1/farms/{farm_id}/users  (OWNER)  body: {"user_id": "..."}
    The user's role on the farm is their system role (ADMIN or AGRONOMIST). A previously revoked assignment is re-activated."""
    farm_id = validate_uuid_arg(farm_id, "farm_id")
    require_farm_permission(farm_id, "farms.assign_users")
    data = validate(get_json_body(), {"user_id": {"type": "uuid", "required": True}})
    user = get_managed_user(data["user_id"])
    if user["role_name"] not in ASSIGNABLE_ROLES or user["account_status"] in ("INACTIVE",):
        raise ValidationError("Validation failed", [{"field": "user_id", "message": "Only active ADMIN or AGRONOMIST users can be assigned"}])
    with transaction():
        row = fetch_one("SELECT id, status FROM farm_users WHERE farm_id = %s AND user_id = %s FOR UPDATE", (farm_id, user["user_id"]))
        if row and row["status"] == "ACTIVE":
            raise Conflict("User is already assigned to this farm")
        if row:
            execute("UPDATE farm_users SET status = 'ACTIVE', role_id = %s, assigned_by = %s, assigned_at = NOW(), revoked_at = NULL WHERE id = %s",
                    (user["role_id"], g.current_user["user_id"], row["id"]))
        else:
            execute("INSERT INTO farm_users (farm_id, user_id, role_id, assigned_by) VALUES (%s,%s,%s,%s)",
                    (farm_id, user["user_id"], user["role_id"], g.current_user["user_id"]))
        log_audit("CREATE", "farm_users", user["user_id"], new={"farm_id": farm_id, "role": user["role_name"]}, farm_id=farm_id)
    return created({"farm_id": farm_id, "user_id": user["user_id"], "role": user["role_name"], "status": "ACTIVE"}, "User assigned to farm")


@bp.delete("/<farm_id>/users/<user_id>")
@jwt_required
def revoke_farm_user(farm_id, user_id):
    """DELETE /api/v1/farms/{farm_id}/users/{user_id}  (OWNER) -> revokes the assignment (history kept; access ends immediately)."""
    farm_id = validate_uuid_arg(farm_id, "farm_id")
    require_farm_permission(farm_id, "farms.assign_users")
    user_id = validate_uuid_arg(user_id, "user_id")
    with transaction():
        n = execute("UPDATE farm_users SET status = 'REVOKED', revoked_at = NOW() WHERE farm_id = %s AND user_id = %s AND status = 'ACTIVE'", (farm_id, user_id))
        if not n:
            raise NotFound("Active assignment not found")
        log_audit("DELETE", "farm_users", user_id, previous={"farm_id": farm_id, "status": "ACTIVE"}, new={"status": "REVOKED"}, farm_id=farm_id)
    return success(None, "User removed from farm")
