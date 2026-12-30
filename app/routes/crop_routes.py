"""Crops catalogue, varieties, growth stages, production cycles, stage logs and field observations."""
from datetime import date, timedelta

from flask import Blueprint, g, request

from app.database.db_helpers import (execute, fetch_all, fetch_one, in_clause, like_pattern, new_uuid, paginate, transaction)
from app.middleware.authentication import jwt_required
from app.middleware.permissions import (farm_permissions, permission_required, require_entity_permission, require_farm_permission, requested_farm_scope)
from app.services.audit_service import log_audit
from app.services.cycle_service import cycle_status_closes_events, sync_cycle_events
from app.utils.lookups import require_unit, vfail
from app.utils.responses import BadRequest, Conflict, NotFound, ValidationError, created, success
from app.utils.validators import get_json_body, parse_date_arg, parse_enum_arg, validate, validate_uuid_arg
from app.utils.timeutil import today as nairobi_today

bp = Blueprint("crops", __name__, url_prefix="/api/v1")

CATEGORIES = ["VEGETABLE", "CEREAL", "LEGUME", "ROOT_TUBER", "FRUIT", "CASH_CROP", "OTHER"]
OPEN = ("PLANNED", "ACTIVE", "HARVESTING")


# ====================================================================== crops catalogue
def _crop(crop_id):
    c = fetch_one("SELECT * FROM crops WHERE crop_id = %s", (crop_id,))
    if not c:
        raise NotFound("Crop not found")
    return c


@bp.get("/crops")
@jwt_required
@permission_required("crops.view")
def list_crops():
    """GET /api/v1/crops?status=&category=&q=&page=&per_page=&sort_by=crop_name|crop_category|created_at"""
    where, params = ["1=1"], []
    if request.args.get("status"):
        where.append("c.status = %s"); params.append(parse_enum_arg("status", ["ACTIVE", "INACTIVE"]))
    if request.args.get("category"):
        where.append("c.crop_category = %s"); params.append(parse_enum_arg("category", CATEGORIES))
    if request.args.get("q"):
        like = like_pattern(request.args["q"][:100]); where.append("(c.crop_name LIKE %s OR c.scientific_name LIKE %s)"); params += [like, like]
    sql = ("SELECT c.crop_id, c.crop_name, c.scientific_name, c.crop_category, c.default_yield_unit, c.crop_image, c.status, "
           "(SELECT COUNT(*) FROM crop_varieties v WHERE v.crop_id = c.crop_id) AS varieties_count, "
           "(SELECT COUNT(*) FROM crop_growth_stages s WHERE s.crop_id = c.crop_id) AS stages_count FROM crops c WHERE " + " AND ".join(where))
    items, meta = paginate(sql, params, {"crop_name": "c.crop_name", "crop_category": "c.crop_category", "created_at": "c.created_at"}, "crop_name", "c.crop_id")
    return success(items, "Crops retrieved", meta=meta)


CROP_SCHEMA = {
    "crop_name": {"type": "str", "required": True, "max": 80},
    "scientific_name": {"type": "str", "max": 120},
    "crop_category": {"type": "enum", "choices": CATEGORIES},
    "description": {"type": "str", "max": 5000},
    "default_yield_unit": {"type": "str", "max": 20},
    "status": {"type": "enum", "choices": ["ACTIVE", "INACTIVE"]},
}


@bp.post("/crops")
@jwt_required
@permission_required("crops.manage")
def create_crop():
    """POST /api/v1/crops (OWNER) - adding a crop needs no schema change; add varieties and growth stages afterwards."""
    data = validate(get_json_body(), CROP_SCHEMA)
    if data.get("default_yield_unit"):
        data["default_yield_unit"] = require_unit(data["default_yield_unit"], "default_yield_unit")
    if fetch_one("SELECT 1 AS x FROM crops WHERE crop_name = %s", (data["crop_name"],)):
        raise Conflict("A crop with that name already exists")
    with transaction():
        cols = list(data)
        execute(f"INSERT INTO crops ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})", [data[c] for c in cols])
        cid = fetch_one("SELECT LAST_INSERT_ID() AS i")["i"]
        log_audit("CREATE", "crops", cid, new=data)
    return created(_crop(cid), "Crop created successfully")


@bp.get("/crops/<int:crop_id>")
@jwt_required
@permission_required("crops.view")
def get_crop(crop_id):
    """GET /api/v1/crops/{crop_id} -> crop with its varieties and growth stages"""
    c = _crop(crop_id)
    c["varieties"] = fetch_all("SELECT variety_id, variety_name, maturity_period_days, status FROM crop_varieties WHERE crop_id = %s ORDER BY variety_name", (crop_id,))
    c["growth_stages"] = fetch_all("SELECT stage_id, stage_name, stage_order, minimum_days, maximum_days FROM crop_growth_stages WHERE crop_id = %s ORDER BY stage_order", (crop_id,))
    return success(c, "Crop retrieved")


@bp.put("/crops/<int:crop_id>")
@jwt_required
@permission_required("crops.manage")
def update_crop(crop_id):
    """PUT /api/v1/crops/{crop_id} (OWNER)"""
    old = _crop(crop_id)
    data = validate(get_json_body(), CROP_SCHEMA, partial=True)
    if not data:
        raise BadRequest("Nothing to update")
    if data.get("default_yield_unit"):
        data["default_yield_unit"] = require_unit(data["default_yield_unit"], "default_yield_unit")
    if "crop_name" in data and fetch_one("SELECT 1 AS x FROM crops WHERE crop_name = %s AND crop_id <> %s", (data["crop_name"], crop_id)):
        raise Conflict("A crop with that name already exists")
    with transaction():
        execute("UPDATE crops SET " + ", ".join(f"{k} = %s" for k in data) + " WHERE crop_id = %s", list(data.values()) + [crop_id])
        log_audit("UPDATE", "crops", crop_id, previous={k: old[k] for k in data}, new=data)
    return success(_crop(crop_id), "Crop updated")


@bp.get("/crops/<int:crop_id>/varieties")
@jwt_required
@permission_required("crops.view")
def list_varieties(crop_id):
    """GET /api/v1/crops/{crop_id}/varieties"""
    _crop(crop_id)
    return success(fetch_all("SELECT variety_id, crop_id, variety_name, description, maturity_period_days, status FROM crop_varieties "
                             "WHERE crop_id = %s ORDER BY variety_name", (crop_id,)), "Varieties retrieved")


@bp.post("/crops/<int:crop_id>/varieties")
@jwt_required
@permission_required("crops.manage")
def create_variety(crop_id):
    """POST /api/v1/crops/{crop_id}/varieties (OWNER) {variety_name, maturity_period_days?, description?}"""
    _crop(crop_id)
    data = validate(get_json_body(), {"variety_name": {"type": "str", "required": True, "max": 100}, "description": {"type": "str", "max": 5000},
                                      "maturity_period_days": {"type": "int", "min": 1, "max": 1500}})
    if fetch_one("SELECT 1 AS x FROM crop_varieties WHERE crop_id = %s AND variety_name = %s", (crop_id, data["variety_name"])):
        raise Conflict("That variety already exists for this crop")
    with transaction():
        execute("INSERT INTO crop_varieties (crop_id, variety_name, description, maturity_period_days) VALUES (%s,%s,%s,%s)",
                (crop_id, data["variety_name"], data.get("description"), data.get("maturity_period_days")))
        vid = fetch_one("SELECT LAST_INSERT_ID() AS i")["i"]
        log_audit("CREATE", "crop_varieties", vid, new=data)
    return created(fetch_one("SELECT * FROM crop_varieties WHERE variety_id = %s", (vid,)), "Variety created successfully")


@bp.get("/crops/<int:crop_id>/growth-stages")
@jwt_required
@permission_required("crops.view")
def list_crop_stages(crop_id):
    """GET /api/v1/crops/{crop_id}/growth-stages - the crop's stages in order. minimum_days/maximum_days = typical
    days after planting during which the stage occurs (NULL until an agronomist configures them)."""
    _crop(crop_id)
    return success(fetch_all("SELECT stage_id, crop_id, stage_name, stage_order, minimum_days, maximum_days, description, key_agronomic_requirements "
                             "FROM crop_growth_stages WHERE crop_id = %s ORDER BY stage_order", (crop_id,)), "Growth stages retrieved")


@bp.post("/crops/<int:crop_id>/growth-stages")
@jwt_required
@permission_required("crops.manage")
def create_stage(crop_id):
    """POST /api/v1/crops/{crop_id}/growth-stages (OWNER) {stage_name, stage_order, minimum_days?, maximum_days?, description?, key_agronomic_requirements?}"""
    _crop(crop_id)
    data = validate(get_json_body(), {"stage_name": {"type": "str", "required": True, "max": 100}, "stage_order": {"type": "int", "required": True, "min": 1, "max": 50},
                                      "minimum_days": {"type": "int", "min": 0, "max": 3000}, "maximum_days": {"type": "int", "min": 0, "max": 3000},
                                      "description": {"type": "str", "max": 5000}, "key_agronomic_requirements": {"type": "str", "max": 5000}})
    if data.get("minimum_days") is not None and data.get("maximum_days") is not None and data["maximum_days"] < data["minimum_days"]:
        vfail("maximum_days", "Must not be less than minimum_days")
    if fetch_one("SELECT 1 AS x FROM crop_growth_stages WHERE crop_id = %s AND (stage_order = %s OR stage_name = %s)", (crop_id, data["stage_order"], data["stage_name"])):
        raise Conflict("A stage with that order or name already exists for this crop")
    with transaction():
        cols = ["crop_id"] + list(data)
        execute(f"INSERT INTO crop_growth_stages ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})", [crop_id] + [data[c] for c in data])
        sid = fetch_one("SELECT LAST_INSERT_ID() AS i")["i"]
        log_audit("CREATE", "crop_growth_stages", sid, new=data)
    return created(fetch_one("SELECT * FROM crop_growth_stages WHERE stage_id = %s", (sid,)), "Growth stage created successfully")


# ====================================================================== production cycles
CYCLE_SCHEMA = {
    "farm_id": {"type": "uuid", "required": True},
    "block_id": {"type": "uuid", "required": True},
    "crop_id": {"type": "int", "required": True, "min": 1},
    "variety_id": {"type": "int", "min": 1},
    "season_id": {"type": "uuid"},
    "cycle_name": {"type": "str", "max": 150},
    "planting_date": {"type": "date", "required": True},
    "expected_harvest_date": {"type": "date"},
    "planted_area": {"type": "decimal", "required": True, "gt": 0, "max": 100000, "places": 2},
    "seed_quantity": {"type": "decimal", "min": 0, "max": 100000000, "places": 3},
    "seed_unit": {"type": "str", "max": 20},
    "expected_yield": {"type": "decimal", "min": 0, "max": 100000000000, "places": 3},
    "expected_yield_unit": {"type": "str", "max": 20},
    "cycle_status": {"type": "enum", "choices": ["PLANNED", "ACTIVE"]},
    "notes": {"type": "str", "max": 5000},
}
UPDATABLE = ("cycle_name", "variety_id", "season_id", "planting_date", "expected_harvest_date", "planted_area", "seed_quantity", "seed_unit",
             "expected_yield", "expected_yield_unit", "notes")
TRANSITIONS = {"PLANNED": {"ACTIVE", "CANCELLED"}, "ACTIVE": {"HARVESTING", "COMPLETED", "CANCELLED"}, "HARVESTING": {"ACTIVE", "COMPLETED", "CANCELLED"},
               "COMPLETED": set(), "CANCELLED": set()}


def _cycle(cycle_id):
    c = fetch_one("SELECT c.*, cr.crop_name, b.block_name, b.acreage AS block_acreage, f.farm_name, v.variety_name FROM production_cycles c "
                  "JOIN crops cr ON cr.crop_id = c.crop_id JOIN farm_blocks b ON b.block_id = c.block_id JOIN farms f ON f.farm_id = c.farm_id "
                  "LEFT JOIN crop_varieties v ON v.variety_id = c.variety_id WHERE c.cycle_id = %s AND c.deleted_at IS NULL", (cycle_id,))
    if not c:
        raise NotFound("Production cycle not found")
    return c


def _check_refs(data, farm_id, crop_id, cycle=None):
    """Validate variety / season / units against farm and crop."""
    if data.get("variety_id"):
        if not fetch_one("SELECT 1 AS x FROM crop_varieties WHERE variety_id = %s AND crop_id = %s AND status = 'ACTIVE'", (data["variety_id"], crop_id)):
            vfail("variety_id", "Unknown or inactive variety for this crop")
    if data.get("season_id"):
        if not fetch_one("SELECT 1 AS x FROM seasons WHERE season_id = %s AND farm_id = %s", (data["season_id"], farm_id)):
            vfail("season_id", "Season does not belong to this farm")
    if data.get("seed_unit"):
        data["seed_unit"] = require_unit(data["seed_unit"], "seed_unit")
    if data.get("expected_yield_unit"):
        data["expected_yield_unit"] = require_unit(data["expected_yield_unit"], "expected_yield_unit")


def _check_capacity(block, planted_area, exclude_cycle=None):
    used = fetch_one("SELECT COALESCE(SUM(planted_area),0) AS a FROM production_cycles WHERE block_id = %s AND deleted_at IS NULL "
                     "AND cycle_status IN ('PLANNED','ACTIVE','HARVESTING') AND cycle_id <> %s", (block["block_id"], exclude_cycle or ""))["a"]
    if used + planted_area > block["acreage"]:
        vfail("planted_area", f"Block {block['block_name']} has {block['acreage']} acres and open cycles already use {used}; only {block['acreage'] - used} remain")


@bp.post("/crop-cycles")
@jwt_required
def create_cycle():
    """POST /api/v1/crop-cycles (ADMIN, AGRONOMIST of the farm) - one crop on one block for one season.
    Required: farm_id, block_id, crop_id, planting_date, planted_area. Expected harvest date defaults to planting date + variety maturity days."""
    data = validate(get_json_body(), CYCLE_SCHEMA)
    farm_id = data["farm_id"]
    require_farm_permission(farm_id, "cycles.create")
    today = nairobi_today()
    if not (today - timedelta(days=3 * 366) <= data["planting_date"] <= today + timedelta(days=366)):
        vfail("planting_date", "Planting date must be within the last 3 years or the next year")
    cid = new_uuid()
    with transaction():
        block = fetch_one("SELECT * FROM farm_blocks WHERE block_id = %s AND farm_id = %s AND deleted_at IS NULL FOR UPDATE", (data["block_id"], farm_id))
        if not block:
            vfail("block_id", "Block not found on this farm")
        if block["status"] == "INACTIVE":
            vfail("block_id", "Block is inactive")
        crop = fetch_one("SELECT crop_name, default_yield_unit FROM crops WHERE crop_id = %s AND status = 'ACTIVE'", (data["crop_id"],))
        if not crop:
            vfail("crop_id", "Unknown or inactive crop")
        _check_refs(data, farm_id, data["crop_id"])
        _check_capacity(block, data["planted_area"])
        if data.get("variety_id") and not data.get("expected_harvest_date"):
            m = fetch_one("SELECT maturity_period_days AS d FROM crop_varieties WHERE variety_id = %s", (data["variety_id"],))["d"]
            if m:
                data["expected_harvest_date"] = data["planting_date"] + timedelta(days=m)
        if data.get("expected_harvest_date") and data["expected_harvest_date"] < data["planting_date"]:
            vfail("expected_harvest_date", "Cannot be before the planting date")
        name = data.get("cycle_name") or f"{crop['crop_name']} - {block['block_name']} - {data['planting_date']:%b %Y}"
        status = data.get("cycle_status") or ("ACTIVE" if data["planting_date"] <= today else "PLANNED")
        wl = fetch_one("SELECT location_id FROM weather_locations WHERE farm_id = %s AND is_primary = 1", (farm_id,))
        execute("INSERT INTO production_cycles (cycle_id, cycle_name, farm_id, block_id, crop_id, variety_id, season_id, weather_location_id, planting_date, "
                "expected_harvest_date, planted_area, seed_quantity, seed_unit, expected_yield, expected_yield_unit, cycle_status, notes, created_by) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (cid, name, farm_id, data["block_id"], data["crop_id"], data.get("variety_id"), data.get("season_id"), wl["location_id"] if wl else None,
                 data["planting_date"], data.get("expected_harvest_date"), data["planted_area"], data.get("seed_quantity"), data.get("seed_unit"),
                 data.get("expected_yield"), data.get("expected_yield_unit") or crop["default_yield_unit"], status, data.get("notes"), g.current_user["user_id"]))
        sync_cycle_events({"cycle_id": cid, "farm_id": farm_id, "block_id": data["block_id"], "cycle_name": name, "planting_date": data["planting_date"],
                           "expected_harvest_date": data.get("expected_harvest_date"), "created_by": g.current_user["user_id"]})
        log_audit("CREATE", "production_cycles", cid, new={"crop_id": data["crop_id"], "block_id": data["block_id"], "planting_date": data["planting_date"],
                                                          "planted_area": data["planted_area"]}, farm_id=farm_id)
    return created(_cycle(cid), "Production cycle created successfully")


@bp.get("/crop-cycles")
@jwt_required
def list_cycles():
    """GET /api/v1/crop-cycles?farm_id=&block_id=&crop_id=&status=&season_id=&planting_from=&planting_to=&q=&page=&per_page=&sort_by=&sort_dir="""
    marks, ids = in_clause(requested_farm_scope("cycles.view"))
    where, params = [f"c.farm_id IN ({marks})", "c.deleted_at IS NULL"], list(ids)
    for arg, col in (("block_id", "c.block_id"), ("season_id", "c.season_id")):
        if request.args.get(arg):
            where.append(f"{col} = %s"); params.append(validate_uuid_arg(request.args[arg], arg))
    if request.args.get("crop_id"):
        try:
            where.append("c.crop_id = %s"); params.append(int(request.args["crop_id"]))
        except ValueError:
            raise BadRequest("crop_id must be an integer")
    if request.args.get("status"):
        where.append("c.cycle_status = %s"); params.append(parse_enum_arg("status", ["PLANNED", "ACTIVE", "HARVESTING", "COMPLETED", "CANCELLED"]))
    if parse_date_arg("planting_from"):
        where.append("c.planting_date >= %s"); params.append(parse_date_arg("planting_from"))
    if parse_date_arg("planting_to"):
        where.append("c.planting_date <= %s"); params.append(parse_date_arg("planting_to"))
    if request.args.get("q"):
        where.append("c.cycle_name LIKE %s"); params.append(like_pattern(request.args["q"][:100]))
    sql = ("SELECT c.cycle_id, c.cycle_name, c.farm_id, f.farm_name, c.block_id, b.block_name, c.crop_id, cr.crop_name, c.variety_id, v.variety_name, c.season_id, "
           "c.planting_date, c.expected_harvest_date, c.actual_harvest_end_date, c.planted_area, c.expected_yield, c.expected_yield_unit, c.cycle_status, "
           "DATEDIFF(CURDATE(), c.planting_date) AS days_since_planting, COALESCE(h.total_harvest_kg, 0) AS harvested_kg, "
           "(SELECT s.stage_name FROM crop_stage_logs l JOIN crop_growth_stages s ON s.stage_id = l.stage_id WHERE l.cycle_id = c.cycle_id "
           " ORDER BY l.observation_date DESC, l.created_at DESC LIMIT 1) AS current_stage "
           "FROM production_cycles c JOIN farms f ON f.farm_id = c.farm_id JOIN farm_blocks b ON b.block_id = c.block_id JOIN crops cr ON cr.crop_id = c.crop_id "
           "LEFT JOIN crop_varieties v ON v.variety_id = c.variety_id LEFT JOIN v_cycle_harvest_summary h ON h.cycle_id = c.cycle_id WHERE " + " AND ".join(where))
    items, meta = paginate(sql, params, {"planting_date": "c.planting_date", "expected_harvest_date": "c.expected_harvest_date", "crop_name": "cr.crop_name",
                                         "block_name": "b.block_name", "status": "c.cycle_status", "created_at": "c.created_at"}, "planting_date", "c.cycle_id", default_dir="desc")
    return success(items, "Production cycles retrieved", meta=meta)


def cycle_summary(cycle):
    cid = cycle["cycle_id"]
    recs = {r["approval_status"]: r["n"] for r in fetch_all("SELECT approval_status, COUNT(*) AS n FROM production_records WHERE cycle_id = %s AND deleted_at IS NULL GROUP BY approval_status", (cid,))}
    h = fetch_one("SELECT harvest_sessions, total_harvest_kg, first_harvest, last_harvest FROM v_cycle_harvest_summary WHERE cycle_id = %s", (cid,)) or {}
    cost = fetch_one("SELECT total_direct_cost FROM v_cycle_cost_summary WHERE cycle_id = %s", (cid,))
    stage = fetch_one("SELECT s.stage_name, l.observation_date FROM crop_stage_logs l JOIN crop_growth_stages s ON s.stage_id = l.stage_id WHERE l.cycle_id = %s "
                      "ORDER BY l.observation_date DESC, l.created_at DESC LIMIT 1", (cid,))
    return {"production_records_by_status": recs, "harvest_sessions": h.get("harvest_sessions", 0), "harvested_kg": h.get("total_harvest_kg", 0),
            "first_harvest": h.get("first_harvest"), "last_harvest": h.get("last_harvest"),
            "direct_cost_to_date": cost["total_direct_cost"] if cost else 0, "current_stage": stage,
            "days_since_planting": (nairobi_today() - cycle["planting_date"]).days,
            "expected_yield": cycle["expected_yield"], "expected_yield_unit": cycle["expected_yield_unit"]}


@bp.get("/crop-cycles/<cycle_id>")
@jwt_required
def get_cycle(cycle_id):
    """GET /api/v1/crop-cycles/{cycle_id} -> cycle + summary (records by status, harvest to date, cost to date, current stage)"""
    cycle_id = validate_uuid_arg(cycle_id, "cycle_id")
    require_entity_permission("cycle", cycle_id, "cycles.view")
    c = _cycle(cycle_id)
    c["summary"] = cycle_summary(c)
    return success(c, "Production cycle retrieved")


@bp.put("/crop-cycles/<cycle_id>")
@jwt_required
def update_cycle(cycle_id):
    """PUT /api/v1/crop-cycles/{cycle_id} (ADMIN, AGRONOMIST) - farm, block and crop cannot change; completed/cancelled cycles are locked."""
    cycle_id = validate_uuid_arg(cycle_id, "cycle_id")
    require_entity_permission("cycle", cycle_id, "cycles.update")
    schema = {k: v for k, v in CYCLE_SCHEMA.items() if k in UPDATABLE}
    data = validate(get_json_body(), schema, partial=True)
    if not data:
        raise BadRequest("Nothing to update")
    with transaction():
        old = fetch_one("SELECT * FROM production_cycles WHERE cycle_id = %s AND deleted_at IS NULL FOR UPDATE", (cycle_id,))
        if old["cycle_status"] in ("COMPLETED", "CANCELLED"):
            raise Conflict(f"A {old['cycle_status'].lower()} cycle cannot be edited")
        _check_refs(data, old["farm_id"], old["crop_id"])
        pd, eh = data.get("planting_date", old["planting_date"]), data.get("expected_harvest_date", old["expected_harvest_date"])
        if eh and eh < pd:
            vfail("expected_harvest_date", "Cannot be before the planting date")
        if "planted_area" in data:
            block = fetch_one("SELECT * FROM farm_blocks WHERE block_id = %s FOR UPDATE", (old["block_id"],))
            _check_capacity(block, data["planted_area"], cycle_id)
        execute("UPDATE production_cycles SET " + ", ".join(f"{k} = %s" for k in data) + " WHERE cycle_id = %s", list(data.values()) + [cycle_id])
        cur = fetch_one("SELECT * FROM production_cycles WHERE cycle_id = %s", (cycle_id,))
        sync_cycle_events(cur)
        log_audit("UPDATE", "production_cycles", cycle_id, previous={k: old[k] for k in data}, new=data, farm_id=old["farm_id"])
    return success(_cycle(cycle_id), "Production cycle updated")


@bp.patch("/crop-cycles/<cycle_id>/status")
@jwt_required
def change_cycle_status(cycle_id):
    """PATCH /api/v1/crop-cycles/{cycle_id}/status  body: {"status": "ACTIVE|HARVESTING|COMPLETED|CANCELLED", "actual_harvest_end_date"?, "reason"?}
    Allowed moves: PLANNED->ACTIVE|CANCELLED, ACTIVE->HARVESTING|COMPLETED|CANCELLED, HARVESTING->ACTIVE|COMPLETED|CANCELLED.
    Completing needs every submitted production record reviewed; cancelling needs a reason."""
    cycle_id = validate_uuid_arg(cycle_id, "cycle_id")
    farm_id = require_entity_permission("cycle", cycle_id, "cycles.update")
    data = validate(get_json_body(), {"status": {"type": "enum", "required": True, "choices": ["ACTIVE", "HARVESTING", "COMPLETED", "CANCELLED"]},
                                      "actual_harvest_end_date": {"type": "date"}, "reason": {"type": "str", "max": 255}})
    with transaction():
        old = fetch_one("SELECT * FROM production_cycles WHERE cycle_id = %s AND deleted_at IS NULL FOR UPDATE", (cycle_id,))
        if data["status"] not in TRANSITIONS[old["cycle_status"]]:
            raise Conflict(f"A cycle cannot move from {old['cycle_status']} to {data['status']}")
        changes = {"cycle_status": data["status"]}
        if data["status"] == "CANCELLED" and not data.get("reason"):
            vfail("reason", "A reason is required to cancel a cycle")
        if data["status"] == "COMPLETED":
            if fetch_one("SELECT 1 AS x FROM production_records WHERE cycle_id = %s AND approval_status = 'SUBMITTED' AND deleted_at IS NULL LIMIT 1", (cycle_id,)):
                raise Conflict("Review the production records awaiting approval before completing the cycle")
            last = fetch_one("SELECT MAX(harvest_date) AS d FROM harvest_records WHERE cycle_id = %s AND deleted_at IS NULL", (cycle_id,))["d"]
            end = data.get("actual_harvest_end_date") or last or nairobi_today()
            if end < old["planting_date"]:
                vfail("actual_harvest_end_date", "Cannot be before the planting date")
            changes["actual_harvest_end_date"] = end
        execute("UPDATE production_cycles SET " + ", ".join(f"{k} = %s" for k in changes) + " WHERE cycle_id = %s", list(changes.values()) + [cycle_id])
        if data["status"] in ("COMPLETED", "CANCELLED"):
            cycle_status_closes_events(cycle_id, data["status"])
        log_audit("STATUS_CHANGE", "production_cycles", cycle_id, previous={"cycle_status": old["cycle_status"]}, new={**changes, "reason": data.get("reason")}, farm_id=farm_id)
    return success(_cycle(cycle_id), f"Cycle status set to {data['status']}")


# ====================================================================== growth stages of a cycle
@bp.get("/crop-cycles/<cycle_id>/growth-stages")
@jwt_required
def cycle_stages(cycle_id):
    """GET /api/v1/crop-cycles/{cycle_id}/growth-stages -> the crop's stages with: logged (observed in the field), last_observed,
    is_current (latest logged stage) and expected_now (days since planting inside the stage's configured day range)."""
    cycle_id = validate_uuid_arg(cycle_id, "cycle_id")
    require_entity_permission("cycle", cycle_id, "stage_logs.view")
    c = _cycle(cycle_id)
    days = (nairobi_today() - c["planting_date"]).days
    stages = fetch_all("SELECT s.stage_id, s.stage_name, s.stage_order, s.minimum_days, s.maximum_days, s.description, s.key_agronomic_requirements, "
                       "MAX(l.observation_date) AS last_observed, COUNT(l.log_id) AS observations FROM crop_growth_stages s "
                       "LEFT JOIN crop_stage_logs l ON l.stage_id = s.stage_id AND l.cycle_id = %s WHERE s.crop_id = %s GROUP BY s.stage_id ORDER BY s.stage_order",
                       (cycle_id, c["crop_id"]))
    cur = fetch_one("SELECT stage_id FROM crop_stage_logs WHERE cycle_id = %s ORDER BY observation_date DESC, created_at DESC LIMIT 1", (cycle_id,))
    for s in stages:
        s["logged"] = s["observations"] > 0
        s["is_current"] = bool(cur and cur["stage_id"] == s["stage_id"])
        s["expected_now"] = (s["minimum_days"] is not None and s["maximum_days"] is not None and s["minimum_days"] <= days <= s["maximum_days"])
    return success({"cycle_id": cycle_id, "crop_id": c["crop_id"], "crop_name": c["crop_name"], "days_since_planting": days, "stages": stages}, "Cycle growth stages retrieved")


@bp.post("/crop-cycles/<cycle_id>/stage-logs")
@jwt_required
def create_stage_log(cycle_id):
    """POST /api/v1/crop-cycles/{cycle_id}/stage-logs (AGRONOMIST) {stage_id, observation_date, observations?}
    Records the growth stage actually observed in the field. Attach a photo afterwards with POST /files."""
    cycle_id = validate_uuid_arg(cycle_id, "cycle_id")
    require_entity_permission("cycle", cycle_id, "stage_logs.create")
    data = validate(get_json_body(), {"stage_id": {"type": "int", "required": True, "min": 1}, "observation_date": {"type": "date", "required": True},
                                      "observations": {"type": "str", "max": 5000}})
    c = _cycle(cycle_id)
    if c["cycle_status"] not in ("ACTIVE", "HARVESTING"):
        raise Conflict(f"Growth stages can only be logged for ACTIVE or HARVESTING cycles (this one is {c['cycle_status']})")
    if not fetch_one("SELECT 1 AS x FROM crop_growth_stages WHERE stage_id = %s AND crop_id = %s", (data["stage_id"], c["crop_id"])):
        vfail("stage_id", f"Stage does not belong to {c['crop_name']}")
    if data["observation_date"] > nairobi_today():
        vfail("observation_date", "Cannot be in the future")
    if data["observation_date"] < c["planting_date"]:
        vfail("observation_date", "Cannot be before the planting date")
    lid = new_uuid()
    with transaction():
        execute("INSERT INTO crop_stage_logs (log_id, cycle_id, crop_id, stage_id, observation_date, observed_by, observations) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (lid, cycle_id, c["crop_id"], data["stage_id"], data["observation_date"], g.current_user["user_id"], data.get("observations")))
        log_audit("CREATE", "crop_stage_logs", lid, new=data, farm_id=c["farm_id"])
    return created(_stage_log(lid), "Growth stage recorded")


def _stage_log(lid):
    return fetch_one("SELECT l.log_id, l.cycle_id, l.stage_id, s.stage_name, s.stage_order, l.observation_date, l.observations, l.photograph, l.observed_by, "
                     "u.full_name AS observed_by_name, l.created_at FROM crop_stage_logs l JOIN crop_growth_stages s ON s.stage_id = l.stage_id "
                     "JOIN users u ON u.user_id = l.observed_by WHERE l.log_id = %s", (lid,))


@bp.get("/crop-cycles/<cycle_id>/stage-logs")
@jwt_required
def list_stage_logs(cycle_id):
    """GET /api/v1/crop-cycles/{cycle_id}/stage-logs?page=&per_page="""
    cycle_id = validate_uuid_arg(cycle_id, "cycle_id")
    require_entity_permission("cycle", cycle_id, "stage_logs.view")
    sql = ("SELECT l.log_id, l.cycle_id, l.stage_id, s.stage_name, s.stage_order, l.observation_date, l.observations, l.photograph, l.observed_by, "
           "u.full_name AS observed_by_name, l.created_at FROM crop_stage_logs l JOIN crop_growth_stages s ON s.stage_id = l.stage_id "
           "JOIN users u ON u.user_id = l.observed_by WHERE l.cycle_id = %s")
    items, meta = paginate(sql, [cycle_id], {"observation_date": "l.observation_date", "stage_order": "s.stage_order", "created_at": "l.created_at"}, "observation_date", "l.log_id", default_dir="desc")
    return success(items, "Stage logs retrieved", meta=meta)


# ====================================================================== field observations
OBS_TYPES = ["GENERAL", "CROP_CONDITION", "PEST", "DISEASE", "NUTRIENT_DEFICIENCY", "WEED", "WEATHER_DAMAGE", "SOIL_MOISTURE", "OTHER"]
SEVERITIES = ["NONE", "LOW", "MODERATE", "HIGH", "SEVERE"]


@bp.post("/crop-cycles/<cycle_id>/observations")
@jwt_required
def create_observation(cycle_id):
    """POST /api/v1/crop-cycles/{cycle_id}/observations (ADMIN, AGRONOMIST) - free-form field observation (use /scouting for structured pest & disease scouting)."""
    cycle_id = validate_uuid_arg(cycle_id, "cycle_id")
    require_entity_permission("cycle", cycle_id, "observations.create")
    data = validate(get_json_body(), {"observation_date": {"type": "date", "required": True}, "observation_type": {"type": "enum", "choices": OBS_TYPES},
                                      "observation_description": {"type": "str", "required": True, "max": 5000}, "severity": {"type": "enum", "choices": SEVERITIES},
                                      "growth_stage_id": {"type": "int", "min": 1}, "affected_area": {"type": "decimal", "min": 0, "places": 2},
                                      "recommendation": {"type": "str", "max": 5000}})
    c = _cycle(cycle_id)
    if data["observation_date"] > nairobi_today():
        vfail("observation_date", "Cannot be in the future")
    if data.get("growth_stage_id") and not fetch_one("SELECT 1 AS x FROM crop_growth_stages WHERE stage_id = %s AND crop_id = %s", (data["growth_stage_id"], c["crop_id"])):
        vfail("growth_stage_id", "Stage does not belong to this crop")
    if data.get("affected_area") is not None and data["affected_area"] > c["planted_area"]:
        vfail("affected_area", f"Cannot exceed the planted area ({c['planted_area']} acres)")
    oid = new_uuid()
    with transaction():
        execute("INSERT INTO field_observations (observation_id, cycle_id, block_id, observation_date, growth_stage_id, observation_type, observation_description, "
                "severity, affected_area, recommendation, recorded_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (oid, cycle_id, c["block_id"], data["observation_date"], data.get("growth_stage_id"), data.get("observation_type", "GENERAL"), data["observation_description"],
                 data.get("severity", "NONE"), data.get("affected_area"), data.get("recommendation"), g.current_user["user_id"]))
        log_audit("CREATE", "field_observations", oid, new=data, farm_id=c["farm_id"])
    return created(fetch_one("SELECT * FROM field_observations WHERE observation_id = %s", (oid,)), "Observation recorded")


@bp.get("/crop-cycles/<cycle_id>/observations")
@jwt_required
def list_observations(cycle_id):
    """GET /api/v1/crop-cycles/{cycle_id}/observations?type=&severity="""
    cycle_id = validate_uuid_arg(cycle_id, "cycle_id")
    require_entity_permission("cycle", cycle_id, "production.view")
    where, params = ["o.cycle_id = %s", "o.deleted_at IS NULL"], [cycle_id]
    if request.args.get("type"):
        where.append("o.observation_type = %s"); params.append(parse_enum_arg("type", OBS_TYPES))
    if request.args.get("severity"):
        where.append("o.severity = %s"); params.append(parse_enum_arg("severity", SEVERITIES))
    sql = ("SELECT o.observation_id, o.cycle_id, o.block_id, o.observation_date, o.growth_stage_id, s.stage_name, o.observation_type, o.observation_description, "
           "o.severity, o.affected_area, o.photograph, o.recommendation, o.recorded_by, u.full_name AS recorded_by_name, o.created_at FROM field_observations o "
           "JOIN users u ON u.user_id = o.recorded_by LEFT JOIN crop_growth_stages s ON s.stage_id = o.growth_stage_id WHERE " + " AND ".join(where))
    items, meta = paginate(sql, params, {"observation_date": "o.observation_date", "severity": "o.severity", "created_at": "o.created_at"}, "observation_date", "o.observation_id", default_dir="desc")
    return success(items, "Observations retrieved", meta=meta)


# ====================================================================== seasons (used by cycles and as a report / finance filter)
SEASON_TYPES = ["LONG_RAINS", "SHORT_RAINS", "DRY_SEASON", "IRRIGATED", "OTHER"]
SEASON_SCHEMA = {"farm_id": {"type": "uuid", "required": True}, "season_name": {"type": "str", "required": True, "max": 80}, "season_type": {"type": "enum", "choices": SEASON_TYPES},
                 "start_date": {"type": "date", "required": True}, "end_date": {"type": "date", "required": True}}


def _season(sid):
    s = fetch_one("SELECT * FROM seasons WHERE season_id = %s", (sid,))
    if not s:
        raise NotFound("Season not found")
    return s


@bp.post("/seasons")
@jwt_required
def create_season():
    """POST /api/v1/seasons (OWNER) {farm_id, season_name, season_type?, start_date, end_date} - e.g. "Long Rains 2026". Cycles can be tagged with season_id; reports and finance filter by it."""
    d = validate(get_json_body(), SEASON_SCHEMA)
    require_farm_permission(d["farm_id"], "farms.update")
    if d["end_date"] < d["start_date"]:
        vfail("end_date", "Cannot be before the start date")
    if fetch_one("SELECT 1 AS x FROM seasons WHERE farm_id = %s AND season_name = %s", (d["farm_id"], d["season_name"])):
        raise Conflict("A season with that name already exists on this farm")
    sid = new_uuid()
    with transaction():
        execute("INSERT INTO seasons (season_id, farm_id, season_name, season_type, start_date, end_date) VALUES (%s,%s,%s,%s,%s,%s)",
                (sid, d["farm_id"], d["season_name"], d.get("season_type", "OTHER"), d["start_date"], d["end_date"]))
        log_audit("CREATE", "seasons", sid, new=d, farm_id=d["farm_id"])
    return created(_season(sid), "Season created successfully")


@bp.get("/seasons")
@jwt_required
def list_seasons():
    """GET /api/v1/seasons?farm_id= (everyone with access to the farm)"""
    marks, ids = in_clause(requested_farm_scope("farms.view"))
    rows = fetch_all(f"SELECT s.*, (SELECT COUNT(*) FROM production_cycles c WHERE c.season_id = s.season_id AND c.deleted_at IS NULL) AS cycles FROM seasons s WHERE s.farm_id IN ({marks}) ORDER BY s.start_date DESC", ids)
    return success(rows, "Seasons retrieved")


@bp.put("/seasons/<season_id>")
@jwt_required
def update_season(season_id):
    """PUT /api/v1/seasons/{id} (OWNER)"""
    sid = validate_uuid_arg(season_id, "season_id")
    farm_id = require_entity_permission("season", sid, "farms.update")
    d = validate(get_json_body(), {k: v for k, v in SEASON_SCHEMA.items() if k != "farm_id"}, partial=True)
    if not d:
        raise BadRequest("Nothing to update")
    old = _season(sid)
    if d.get("end_date", old["end_date"]) < d.get("start_date", old["start_date"]):
        vfail("end_date", "Cannot be before the start date")
    if "season_name" in d and fetch_one("SELECT 1 AS x FROM seasons WHERE farm_id = %s AND season_name = %s AND season_id <> %s", (farm_id, d["season_name"], sid)):
        raise Conflict("A season with that name already exists on this farm")
    with transaction():
        execute("UPDATE seasons SET " + ", ".join(f"{k} = %s" for k in d) + " WHERE season_id = %s", list(d.values()) + [sid])
        log_audit("UPDATE", "seasons", sid, previous={k: old[k] for k in d}, new=d, farm_id=farm_id)
    return success(_season(sid), "Season updated")
