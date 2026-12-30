"""Farm blocks / plots."""
import re

from flask import Blueprint, request

from app.database.db_helpers import execute, fetch_all, fetch_one, in_clause, like_pattern, new_uuid, paginate, soft_delete, transaction
from app.middleware.authentication import jwt_required
from app.middleware.permissions import require_entity_permission, require_farm_permission, requested_farm_scope
from app.services.audit_service import log_audit
from app.utils.responses import BadRequest, Conflict, ValidationError, created, success
from app.utils.validators import get_json_body, parse_enum_arg, validate, validate_uuid_arg
from flask import g

bp = Blueprint("blocks", __name__, url_prefix="/api/v1/blocks")
IRRIGATION = ["RAIN_FED", "DRIP", "SPRINKLER", "FURROW", "FLOOD", "OTHER"]
_CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,29}$")

BLOCK_SCHEMA = {
    "farm_id": {"type": "uuid", "required": True},
    "block_name": {"type": "str", "required": True, "max": 100},
    "block_code": {"type": "str", "max": 30},
    "acreage": {"type": "decimal", "required": True, "gt": 0, "max": 100000, "places": 2},
    "soil_type": {"type": "str", "max": 60},
    "irrigation_type": {"type": "enum", "choices": IRRIGATION},
    "latitude": {"type": "decimal", "min": -90, "max": 90, "places": 6},
    "longitude": {"type": "decimal", "min": -180, "max": 180, "places": 6},
    "description": {"type": "str", "max": 5000},
    "status": {"type": "enum", "choices": ["ACTIVE", "FALLOW", "INACTIVE"]},
}


def _get_block(block_id):
    return fetch_one("SELECT b.*, f.farm_name FROM farm_blocks b JOIN farms f ON f.farm_id = b.farm_id WHERE b.block_id = %s AND b.deleted_at IS NULL", (block_id,))


def _check_farm_capacity(farm_id, acreage, exclude_block=None):
    """The sum of active block acreage cannot exceed the farm's declared total_acreage (when one is declared)."""
    farm = fetch_one("SELECT total_acreage FROM farms WHERE farm_id = %s FOR UPDATE", (farm_id,))
    if farm["total_acreage"] and farm["total_acreage"] > 0:
        used = fetch_one("SELECT COALESCE(SUM(acreage),0) AS a FROM farm_blocks WHERE farm_id = %s AND deleted_at IS NULL AND status <> 'INACTIVE' "
                         "AND block_id <> %s", (farm_id, exclude_block or ""))["a"]
        if used + acreage > farm["total_acreage"]:
            raise ValidationError("Validation failed", [{"field": "acreage", "message":
                                  f"Farm total is {farm['total_acreage']} acres and other blocks already use {used}; only {farm['total_acreage'] - used} acres remain"}])


def _block_code(farm_id, requested):
    if requested:
        if not _CODE.match(requested):
            raise ValidationError("Validation failed", [{"field": "block_code", "message": "Use letters, digits, dash or underscore (max 30)"}])
        return requested.upper()
    n = fetch_one("SELECT COUNT(*) AS n FROM farm_blocks WHERE farm_id = %s", (farm_id,))["n"] + 1
    while fetch_one("SELECT 1 AS x FROM farm_blocks WHERE farm_id = %s AND block_code = %s", (farm_id, f"B{n:02d}")):
        n += 1
    return f"B{n:02d}"


@bp.post("")
@jwt_required
def create_block():
    """POST /api/v1/blocks  (OWNER)  body: farm_id, block_name, acreage (required); block_code?, soil_type?, irrigation_type?, latitude?, longitude?, description?, status?"""
    data = validate(get_json_body(), BLOCK_SCHEMA)
    require_farm_permission(data["farm_id"], "blocks.manage")
    if (data.get("latitude") is None) != (data.get("longitude") is None):
        raise ValidationError("Validation failed", [{"field": "latitude", "message": "Latitude and longitude must be supplied together"}])
    bid = new_uuid()
    with transaction():
        _check_farm_capacity(data["farm_id"], data["acreage"])
        code = _block_code(data["farm_id"], data.get("block_code"))
        execute("INSERT INTO farm_blocks (block_id, farm_id, block_name, block_code, acreage, soil_type, irrigation_type, latitude, longitude, description, status, created_by) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (bid, data["farm_id"], data["block_name"], code, data["acreage"], data.get("soil_type"), data.get("irrigation_type", "RAIN_FED"),
                 data.get("latitude"), data.get("longitude"), data.get("description"), data.get("status", "ACTIVE"), g.current_user["user_id"]))
        log_audit("CREATE", "farm_blocks", bid, new={"block_name": data["block_name"], "block_code": code, "acreage": data["acreage"]}, farm_id=data["farm_id"])
    return created(_get_block(bid), "Block created successfully")


@bp.get("")
@jwt_required
def list_blocks():
    """GET /api/v1/blocks?farm_id=&status=&irrigation_type=&q=&page=&per_page=&sort_by=block_name|block_code|acreage|created_at|farm_name&sort_dir="""
    marks, ids = in_clause(requested_farm_scope("blocks.view"))
    where, params = [f"b.farm_id IN ({marks})", "b.deleted_at IS NULL"], list(ids)
    if request.args.get("status"):
        where.append("b.status = %s"); params.append(parse_enum_arg("status", ["ACTIVE", "FALLOW", "INACTIVE"]))
    if request.args.get("irrigation_type"):
        where.append("b.irrigation_type = %s"); params.append(parse_enum_arg("irrigation_type", IRRIGATION))
    if request.args.get("q"):
        like = like_pattern(request.args["q"][:100])
        where.append("(b.block_name LIKE %s OR b.block_code LIKE %s)"); params += [like, like]
    sql = ("SELECT b.block_id, b.farm_id, f.farm_name, b.block_name, b.block_code, b.acreage, b.soil_type, b.irrigation_type, b.status, b.created_at, "
           "(SELECT COUNT(*) FROM production_cycles c WHERE c.block_id = b.block_id AND c.deleted_at IS NULL AND c.cycle_status IN ('PLANNED','ACTIVE','HARVESTING')) AS open_cycles, "
           "(SELECT GROUP_CONCAT(DISTINCT cr.crop_name ORDER BY cr.crop_name SEPARATOR ', ') FROM production_cycles c JOIN crops cr ON cr.crop_id = c.crop_id "
           "  WHERE c.block_id = b.block_id AND c.deleted_at IS NULL AND c.cycle_status IN ('ACTIVE','HARVESTING')) AS current_crops "
           "FROM farm_blocks b JOIN farms f ON f.farm_id = b.farm_id WHERE " + " AND ".join(where))
    items, meta = paginate(sql, params, {"block_name": "b.block_name", "block_code": "b.block_code", "acreage": "b.acreage", "created_at": "b.created_at",
                                         "farm_name": "f.farm_name"}, "block_name", "b.block_id")
    return success(items, "Blocks retrieved", meta=meta)


@bp.get("/<block_id>")
@jwt_required
def get_block(block_id):
    """GET /api/v1/blocks/{block_id}  -> block + production-cycle history"""
    block_id = validate_uuid_arg(block_id, "block_id")
    require_entity_permission("block", block_id, "blocks.view")
    b = _get_block(block_id)
    b["cycles"] = fetch_all("SELECT c.cycle_id, c.cycle_name, cr.crop_name, c.planting_date, c.expected_harvest_date, c.actual_harvest_end_date, c.planted_area, c.cycle_status "
                            "FROM production_cycles c JOIN crops cr ON cr.crop_id = c.crop_id WHERE c.block_id = %s AND c.deleted_at IS NULL "
                            "ORDER BY c.planting_date DESC", (block_id,))
    return success(b, "Block retrieved")


@bp.put("/<block_id>")
@jwt_required
def update_block(block_id):
    """PUT /api/v1/blocks/{block_id}  (OWNER)  any block field except farm_id."""
    block_id = validate_uuid_arg(block_id, "block_id")
    require_entity_permission("block", block_id, "blocks.manage")
    schema = {k: v for k, v in BLOCK_SCHEMA.items() if k != "farm_id"}
    data = validate(get_json_body(), schema, partial=True)
    if not data:
        raise BadRequest("Nothing to update")
    with transaction():
        old = fetch_one("SELECT * FROM farm_blocks WHERE block_id = %s AND deleted_at IS NULL FOR UPDATE", (block_id,))
        new_acreage = data.get("acreage", old["acreage"])
        if "acreage" in data or data.get("status") == "ACTIVE":
            _check_farm_capacity(old["farm_id"], new_acreage, block_id)
        if "acreage" in data:
            planted = fetch_one("SELECT COALESCE(SUM(planted_area),0) AS a FROM production_cycles WHERE block_id = %s AND deleted_at IS NULL "
                                "AND cycle_status IN ('PLANNED','ACTIVE','HARVESTING')", (block_id,))["a"]
            if new_acreage < planted:
                raise ValidationError("Validation failed", [{"field": "acreage", "message": f"Open production cycles already use {planted} acres of this block"}])
        if "block_code" in data and data["block_code"]:
            data["block_code"] = _block_code(old["farm_id"], data["block_code"])
        lat, lon = data.get("latitude", old["latitude"]), data.get("longitude", old["longitude"])
        if (lat is None) != (lon is None):
            raise ValidationError("Validation failed", [{"field": "latitude", "message": "Latitude and longitude must be supplied together"}])
        execute("UPDATE farm_blocks SET " + ", ".join(f"{k} = %s" for k in data) + " WHERE block_id = %s", list(data.values()) + [block_id])
        log_audit("UPDATE", "farm_blocks", block_id, previous={k: old[k] for k in data}, new=data, farm_id=old["farm_id"])
    return success(_get_block(block_id), "Block updated")


@bp.delete("/<block_id>")
@jwt_required
def delete_block(block_id):
    """DELETE /api/v1/blocks/{block_id}  (OWNER) -> soft delete. Refused while the block has planned/active/harvesting cycles; history is kept."""
    block_id = validate_uuid_arg(block_id, "block_id")
    farm_id = require_entity_permission("block", block_id, "blocks.manage")
    with transaction():
        if fetch_one("SELECT 1 AS x FROM production_cycles WHERE block_id = %s AND deleted_at IS NULL AND cycle_status IN ('PLANNED','ACTIVE','HARVESTING') LIMIT 1 FOR UPDATE", (block_id,)):
            raise Conflict("This block has planned or active production cycles. Complete or cancel them first")
        soft_delete("farm_blocks", "block_id", block_id, has_deleted_by=False)
        log_audit("DELETE", "farm_blocks", block_id, farm_id=farm_id)
    return success(None, "Block deleted. Historical records are preserved")
