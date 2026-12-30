"""Production records with an approval workflow, and the activity-type lookup.

Workflow:  DRAFT --submit--> SUBMITTED --approve--> APPROVED     (APPROVED posts the inventory STOCK_OUT for every input)
                                      \\--reject (reason)--> REJECTED --edit & submit again--> SUBMITTED
Costs and inventory consumption only count once a record is APPROVED (see docs/ACCOUNTING_MODEL.md)."""
from datetime import date, timedelta
from decimal import Decimal

from flask import Blueprint, g, request

from app.database.db_helpers import execute, fetch_all, fetch_one, in_clause, like_pattern, new_uuid, paginate, soft_delete, transaction
from app.middleware.authentication import jwt_required
from app.middleware.permissions import (farm_permissions, permission_required, require_entity_permission, require_farm_permission, requested_farm_scope)
from app.services import inventory_service
from app.services.audit_service import log_audit
from app.services.notification_service import notify_farm_roles, notify_users
from app.utils.lookups import vfail
from app.utils.responses import BadRequest, Conflict, Forbidden, NotFound, ValidationError, created, success
from app.utils.validators import get_json_body, parse_date_arg, parse_enum_arg, validate, validate_uuid_arg
from app.utils.formatting import fq
from app.utils.timeutil import today as nairobi_today

bp = Blueprint("production", __name__, url_prefix="/api/v1")
STATUSES = ["DRAFT", "SUBMITTED", "APPROVED", "REJECTED"]
MAX_DAYS_BEFORE_PLANTING = 180

RECORD_SCHEMA = {
    "cycle_id": {"type": "uuid", "required": True},
    "activity_type": {"type": "str", "required": True, "max": 40},        # activity code, e.g. FERTILIZER_APPLICATION
    "activity_date": {"type": "date", "required": True},
    "activity_description": {"type": "str", "max": 5000},
    "labour_used": {"type": "decimal", "min": 0, "max": 100000, "places": 2},
    "labour_cost": {"type": "decimal", "min": 0, "max": 1000000000, "places": 2},
    "equipment_cost": {"type": "decimal", "min": 0, "max": 1000000000, "places": 2},
    "other_cost": {"type": "decimal", "min": 0, "max": 1000000000, "places": 2},
    "remarks": {"type": "str", "max": 5000},
}
INPUT_SCHEMA = {"inventory_item_id": {"type": "uuid", "required": True}, "quantity_used": {"type": "decimal", "required": True, "gt": 0, "max": 100000000, "places": 3}}


# ------------------------------------------------------------------ helpers
@bp.get("/activity-types")
@jwt_required
@permission_required("production.view")
def activity_types():
    """GET /api/v1/activity-types -> codes accepted by `activity_type` when recording production activities"""
    return success(fetch_all("SELECT activity_type_id, activity_code, activity_name, activity_group FROM activity_types WHERE status = 'ACTIVE' ORDER BY activity_group, activity_name"),
                   "Activity types retrieved")


def _activity(code):
    row = fetch_one("SELECT activity_type_id FROM activity_types WHERE activity_code = %s AND status = 'ACTIVE'", (str(code).upper(),))
    if not row:
        vfail("activity_type", "Unknown activity type. See GET /activity-types")
    return row["activity_type_id"]


def _clean_inputs(raw, farm_id):
    """Validate the inputs list; returns [(item_id, qty)]. Stock is NOT reserved or reduced until approval."""
    if raw is None:
        return None
    if not isinstance(raw, list) or len(raw) > 50:
        vfail("inputs", "Must be a list of at most 50 items")
    out, seen, errors = [], set(), []
    for i, it in enumerate(raw):
        if not isinstance(it, dict):
            errors.append({"field": f"inputs[{i}]", "message": "Must be an object"}); continue
        try:
            v = validate(it, INPUT_SCHEMA)
        except ValidationError as e:
            errors += [{"field": f"inputs[{i}].{x['field']}", "message": x["message"]} for x in e.errors]; continue
        if v["inventory_item_id"] in seen:
            errors.append({"field": f"inputs[{i}].inventory_item_id", "message": "Item listed twice"}); continue
        seen.add(v["inventory_item_id"])
        row = fetch_one("SELECT item_name, status FROM inventory_items WHERE item_id = %s AND farm_id = %s AND deleted_at IS NULL", (v["inventory_item_id"], farm_id))
        if not row:
            errors.append({"field": f"inputs[{i}].inventory_item_id", "message": "Item not found on this farm"})
        elif row["status"] != "ACTIVE":
            errors.append({"field": f"inputs[{i}].inventory_item_id", "message": "Item is inactive"})
        out.append((v["inventory_item_id"], v["quantity_used"]))
    if errors:
        raise ValidationError("Validation failed", errors)
    return out


def _stock_warnings(inputs):
    w = []
    for item_id, qty in inputs or []:
        it = fetch_one("SELECT item_name, current_quantity, unit_of_measure FROM inventory_items WHERE item_id = %s", (item_id,))
        if it and qty > it["current_quantity"]:
            w.append(f"{it['item_name']}: {fq(qty)} requested but only {fq(it['current_quantity'])} {it['unit_of_measure']} in stock (approval will fail until stock is received)")
    return w


def _check_date(d, cycle):
    if d > nairobi_today():
        vfail("activity_date", "Cannot be in the future")
    if d < cycle["planting_date"] - timedelta(days=MAX_DAYS_BEFORE_PLANTING):
        vfail("activity_date", f"Cannot be more than {MAX_DAYS_BEFORE_PLANTING} days before the planting date")


def _record_row(record_id):
    r = fetch_one(
        "SELECT p.record_id, p.cycle_id, p.farm_id, c.cycle_name, c.crop_id, cr.crop_name, c.block_id, b.block_name, p.activity_type_id, a.activity_code AS activity_type, "
        "a.activity_name, p.activity_date, p.activity_description, p.labour_used, p.labour_cost, p.equipment_cost, p.other_cost, p.activity_cost_total, "
        "COALESCE((SELECT SUM(i.total_cost) FROM production_record_inputs i WHERE i.record_id = p.record_id), 0) AS inputs_cost, "
        "p.approval_status, p.recorded_by, u.full_name AS recorded_by_name, p.reviewed_by, rv.full_name AS reviewed_by_name, p.reviewed_at, p.review_comment, "
        "p.remarks, p.created_at, p.updated_at FROM production_records p JOIN production_cycles c ON c.cycle_id = p.cycle_id JOIN crops cr ON cr.crop_id = c.crop_id "
        "JOIN farm_blocks b ON b.block_id = c.block_id JOIN activity_types a ON a.activity_type_id = p.activity_type_id JOIN users u ON u.user_id = p.recorded_by "
        "LEFT JOIN users rv ON rv.user_id = p.reviewed_by WHERE p.record_id = %s AND p.deleted_at IS NULL", (record_id,))
    if not r:
        raise NotFound("Production record not found")
    return r


def _record_detail(record_id):
    r = _record_row(record_id)
    r["inputs"] = fetch_all("SELECT i.id, i.inventory_item_id, ii.item_name, ii.brand_name, ii.unit_of_measure AS unit, i.quantity_used, i.unit_cost, i.total_cost, "
                            "i.inventory_transaction_id FROM production_record_inputs i JOIN inventory_items ii ON ii.item_id = i.inventory_item_id "
                            "WHERE i.record_id = %s ORDER BY ii.item_name", (record_id,))
    r["total_cost"] = (r["activity_cost_total"] or 0) + (r["inputs_cost"] or 0)
    r["costs_counted"] = r["approval_status"] == "APPROVED"
    r["files"] = fetch_all("SELECT file_id, original_name, mime_type, size_bytes, created_at FROM file_attachments WHERE entity_type = 'PRODUCTION_RECORD' AND entity_id = %s "
                           "AND deleted_at IS NULL ORDER BY created_at", (record_id,))
    return r


def _insert_inputs(record_id, inputs):
    for item_id, qty in inputs:
        execute("INSERT INTO production_record_inputs (record_id, inventory_item_id, quantity_used) VALUES (%s,%s,%s)", (record_id, item_id, qty))


def _notify_pending(rec):
    notify_farm_roles(rec["farm_id"], ["ADMIN"], "PENDING_APPROVAL", "Production record awaiting approval",
                      f"{g.current_user['full_name']} submitted {rec['activity_name']} ({rec['activity_date']}) for {rec['cycle_name']}.",
                      "NORMAL", "production_record", rec["record_id"], exclude_user_id=g.current_user["user_id"])


# ------------------------------------------------------------------ create
@bp.post("/production-records")
@jwt_required
def create_record():
    """POST /api/v1/production-records (AGRONOMIST)
    Body: cycle_id, activity_type (code), activity_date (required); activity_description?, labour_used?, labour_cost?, equipment_cost?, other_cost?, remarks?,
          inputs?: [{"inventory_item_id", "quantity_used"}], submit?: true (create directly as SUBMITTED instead of DRAFT).
    Inventory is only consumed when the record is approved."""
    body = get_json_body()
    data = validate(body, RECORD_SCHEMA)
    submit = body.get("submit") is True
    farm_id = require_entity_permission("cycle", data["cycle_id"], "production.create")
    cycle = fetch_one("SELECT * FROM production_cycles WHERE cycle_id = %s", (data["cycle_id"],))
    if cycle["cycle_status"] in ("COMPLETED", "CANCELLED"):
        raise Conflict(f"Records cannot be added to a {cycle['cycle_status'].lower()} cycle")
    _check_date(data["activity_date"], cycle)
    atid = _activity(data["activity_type"])
    inputs = _clean_inputs(body.get("inputs"), farm_id) or []
    rid = new_uuid()
    status = "SUBMITTED" if submit else "DRAFT"
    with transaction():
        execute("INSERT INTO production_records (record_id, cycle_id, farm_id, activity_type_id, activity_date, activity_description, labour_used, labour_cost, "
                "equipment_cost, other_cost, recorded_by, approval_status, remarks) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (rid, data["cycle_id"], farm_id, atid, data["activity_date"], data.get("activity_description"), data.get("labour_used"), data.get("labour_cost", 0),
                 data.get("equipment_cost", 0), data.get("other_cost", 0), g.current_user["user_id"], status, data.get("remarks")))
        _insert_inputs(rid, inputs)
        log_audit("CREATE", "production_records", rid, new={**data, "inputs": [(i, str(q)) for i, q in inputs], "approval_status": status}, farm_id=farm_id)
        rec = _record_row(rid)
        if submit:
            _notify_pending(rec)
    out = _record_detail(rid)
    warnings = _stock_warnings(inputs)
    if warnings:
        out["warnings"] = warnings
    return created(out, "Production record submitted for approval" if submit else "Production record saved as draft")


# ------------------------------------------------------------------ read
def _list(extra_where=None, extra_params=None):
    marks, ids = in_clause(requested_farm_scope("production.view"))
    where, params = [f"p.farm_id IN ({marks})", "p.deleted_at IS NULL"] + (extra_where or []), list(ids) + (extra_params or [])
    for arg, col in (("cycle_id", "p.cycle_id"), ("block_id", "c.block_id"), ("recorded_by", "p.recorded_by")):
        if request.args.get(arg) and not (extra_where and arg == "cycle_id"):
            where.append(f"{col} = %s"); params.append(validate_uuid_arg(request.args[arg], arg))
    if request.args.get("crop_id"):
        try:
            where.append("c.crop_id = %s"); params.append(int(request.args["crop_id"]))
        except ValueError:
            raise BadRequest("crop_id must be an integer")
    if request.args.get("activity_type"):
        where.append("a.activity_code = %s"); params.append(request.args["activity_type"].upper()[:40])
    if request.args.get("status"):
        where.append("p.approval_status = %s"); params.append(parse_enum_arg("status", STATUSES))
    if parse_date_arg("date_from"):
        where.append("p.activity_date >= %s"); params.append(parse_date_arg("date_from"))
    if parse_date_arg("date_to"):
        where.append("p.activity_date <= %s"); params.append(parse_date_arg("date_to"))
    if request.args.get("q"):
        where.append("p.activity_description LIKE %s"); params.append(like_pattern(request.args["q"][:100]))
    sql = ("SELECT p.record_id, p.cycle_id, c.cycle_name, p.farm_id, cr.crop_name, b.block_name, a.activity_code AS activity_type, a.activity_name, p.activity_date, "
           "p.activity_cost_total, COALESCE((SELECT SUM(i.total_cost) FROM production_record_inputs i WHERE i.record_id = p.record_id), 0) AS inputs_cost, "
           "p.approval_status, p.recorded_by, u.full_name AS recorded_by_name, p.reviewed_by, p.reviewed_at, p.created_at "
           "FROM production_records p JOIN production_cycles c ON c.cycle_id = p.cycle_id JOIN crops cr ON cr.crop_id = c.crop_id JOIN farm_blocks b ON b.block_id = c.block_id "
           "JOIN activity_types a ON a.activity_type_id = p.activity_type_id JOIN users u ON u.user_id = p.recorded_by WHERE " + " AND ".join(where))
    items, meta = paginate(sql, params, {"activity_date": "p.activity_date", "created_at": "p.created_at", "status": "p.approval_status", "activity_type": "a.activity_name",
                                         "crop_name": "cr.crop_name", "block_name": "b.block_name"}, "activity_date", "p.record_id", default_dir="desc")
    sums = fetch_one("SELECT COALESCE(SUM(CASE WHEN approval_status='APPROVED' THEN activity_cost_total END),0) AS approved_activity_cost, "
                     "SUM(approval_status='SUBMITTED') AS awaiting_approval FROM production_records p JOIN production_cycles c ON c.cycle_id = p.cycle_id "
                     "JOIN activity_types a ON a.activity_type_id = p.activity_type_id WHERE " + " AND ".join(where), params)
    meta["summary"] = {"approved_activity_cost": sums["approved_activity_cost"], "awaiting_approval": int(sums["awaiting_approval"] or 0)}
    return items, meta


@bp.get("/production-records")
@jwt_required
def list_records():
    """GET /api/v1/production-records?farm_id=&cycle_id=&block_id=&crop_id=&activity_type=&status=&recorded_by=&date_from=&date_to=&q=&page=&per_page=&sort_by=&sort_dir="""
    items, meta = _list()
    return success(items, "Production records retrieved", meta=meta)


@bp.get("/crop-cycles/<cycle_id>/production-records")
@jwt_required
def cycle_records(cycle_id):
    """GET /api/v1/crop-cycles/{cycle_id}/production-records (same filters)"""
    cycle_id = validate_uuid_arg(cycle_id, "cycle_id")
    require_entity_permission("cycle", cycle_id, "production.view")
    items, meta = _list(["p.cycle_id = %s"], [cycle_id])
    return success(items, "Production records retrieved", meta=meta)


@bp.get("/production-records/<record_id>")
@jwt_required
def get_record(record_id):
    """GET /api/v1/production-records/{record_id} -> record with inputs (and their cost once posted), totals and attached files"""
    record_id = validate_uuid_arg(record_id, "record_id")
    require_entity_permission("production_record", record_id, "production.view")
    return success(_record_detail(record_id), "Production record retrieved")


# ------------------------------------------------------------------ update / delete
@bp.put("/production-records/<record_id>")
@jwt_required
def update_record(record_id):
    """PUT /api/v1/production-records/{record_id}
    * Author (AGRONOMIST): only their own DRAFT or REJECTED records.
    * ADMIN (edit_any): DRAFT, SUBMITTED, REJECTED records; on APPROVED records only description/costs/remarks/date (inputs are locked: stock was already posted).
    Send `inputs` to replace the input list."""
    record_id = validate_uuid_arg(record_id, "record_id")
    farm_id = require_entity_permission("production_record", record_id, "production.view")
    perms = farm_permissions(farm_id)
    schema = {k: v for k, v in RECORD_SCHEMA.items() if k != "cycle_id"}
    body = get_json_body()
    data = validate(body, schema, partial=True)
    with transaction():
        old = fetch_one("SELECT * FROM production_records WHERE record_id = %s AND deleted_at IS NULL FOR UPDATE", (record_id,))
        mine = old["recorded_by"] == g.current_user["user_id"]
        can_any, can_own = "production.edit_any" in perms, mine and "production.edit_own" in perms
        if not (can_any or can_own):
            raise Forbidden("You can only edit your own production records")
        st = old["approval_status"]
        if not can_any and st not in ("DRAFT", "REJECTED"):
            raise Conflict("Only draft or rejected records can be edited by their author")
        if st == "APPROVED" and "inputs" in body:
            raise Conflict("Inputs of an approved record are locked because stock has been issued. Delete the record to reverse it, then record it again")
        cycle = fetch_one("SELECT * FROM production_cycles WHERE cycle_id = %s", (old["cycle_id"],))
        if cycle["cycle_status"] in ("COMPLETED", "CANCELLED"):
            raise Conflict(f"The cycle is {cycle['cycle_status'].lower()}; its records are locked")
        changes = dict(data)
        if "activity_type" in changes:
            changes["activity_type_id"] = _activity(changes.pop("activity_type"))
        if "activity_date" in changes:
            _check_date(changes["activity_date"], cycle)
        inputs = _clean_inputs(body.get("inputs"), farm_id) if "inputs" in body else None
        if not changes and inputs is None:
            raise BadRequest("Nothing to update")
        if changes:
            execute("UPDATE production_records SET " + ", ".join(f"{k} = %s" for k in changes) + " WHERE record_id = %s", list(changes.values()) + [record_id])
        if inputs is not None:
            execute("DELETE FROM production_record_inputs WHERE record_id = %s", (record_id,))
            _insert_inputs(record_id, inputs)
        log_audit("UPDATE", "production_records", record_id, previous={k: old.get(k) for k in changes},
                  new={**changes, **({"inputs": [(i, str(q)) for i, q in inputs]} if inputs is not None else {})}, farm_id=farm_id)
    out = _record_detail(record_id)
    if inputs:
        w = _stock_warnings(inputs)
        if w:
            out["warnings"] = w
    return success(out, "Production record updated")


def _reverse_inputs(record_id, farm_id, cycle_id, user_id):
    """Return the stock issued for an approved record (new RETURN transactions linked to the originals; the ledger is never edited)."""
    for i in fetch_all("SELECT i.id, i.inventory_item_id, i.quantity_used, i.unit_cost, i.inventory_transaction_id FROM production_record_inputs i "
                       "WHERE i.record_id = %s AND i.inventory_transaction_id IS NOT NULL", (record_id,)):
        inventory_service.receive_stock(i["inventory_item_id"], farm_id, i["quantity_used"], i["unit_cost"], user_id, tx_type="RETURN",
                                        cycle_id=cycle_id, production_record_id=record_id, linked_transaction_id=i["inventory_transaction_id"],
                                        reference_number=f"REV-{i['inventory_transaction_id']}", remarks="Reversal: production record deleted")


@bp.delete("/production-records/<record_id>")
@jwt_required
def delete_record(record_id):
    """DELETE /api/v1/production-records/{record_id} - soft delete.
    Author: own DRAFT/REJECTED only. ADMIN (production.delete): any status; deleting an APPROVED record returns its inputs to stock automatically."""
    record_id = validate_uuid_arg(record_id, "record_id")
    farm_id = require_entity_permission("production_record", record_id, "production.view")
    perms = farm_permissions(farm_id)
    with transaction():
        old = fetch_one("SELECT * FROM production_records WHERE record_id = %s AND deleted_at IS NULL FOR UPDATE", (record_id,))
        mine = old["recorded_by"] == g.current_user["user_id"]
        st = old["approval_status"]
        if "production.delete" in perms:
            pass
        elif mine and "production.edit_own" in perms and st in ("DRAFT", "REJECTED"):
            pass
        else:
            raise Forbidden("You can only delete your own draft or rejected records")
        if fetch_one("SELECT 1 AS x FROM production_cycles WHERE cycle_id = %s AND cycle_status IN ('COMPLETED','CANCELLED')", (old["cycle_id"],)) and st == "APPROVED":
            raise Conflict("Approved records of a completed or cancelled cycle are locked")
        if st == "APPROVED":
            _reverse_inputs(record_id, farm_id, old["cycle_id"], g.current_user["user_id"])
        soft_delete("production_records", "record_id", record_id, g.current_user["user_id"])
        log_audit("DELETE", "production_records", record_id, previous={"approval_status": st}, farm_id=farm_id)
    return success(None, "Production record deleted" + (" and its inputs were returned to stock" if st == "APPROVED" else ""))


# ------------------------------------------------------------------ workflow
@bp.post("/production-records/<record_id>/submit")
@jwt_required
def submit_record(record_id):
    """POST /api/v1/production-records/{record_id}/submit (author, or ADMIN) - DRAFT or REJECTED -> SUBMITTED; admins are notified."""
    record_id = validate_uuid_arg(record_id, "record_id")
    farm_id = require_entity_permission("production_record", record_id, "production.view")
    perms = farm_permissions(farm_id)
    with transaction():
        old = fetch_one("SELECT * FROM production_records WHERE record_id = %s AND deleted_at IS NULL FOR UPDATE", (record_id,))
        if not (old["recorded_by"] == g.current_user["user_id"] and "production.edit_own" in perms) and "production.edit_any" not in perms:
            raise Forbidden("Only the author can submit this record")
        if old["approval_status"] not in ("DRAFT", "REJECTED"):
            raise Conflict(f"A {old['approval_status'].lower()} record cannot be submitted")
        execute("UPDATE production_records SET approval_status = 'SUBMITTED', review_comment = NULL, reviewed_by = NULL, reviewed_at = NULL WHERE record_id = %s", (record_id,))
        log_audit("STATUS_CHANGE", "production_records", record_id, previous={"approval_status": old["approval_status"]}, new={"approval_status": "SUBMITTED"}, farm_id=farm_id)
        _notify_pending(_record_row(record_id))
    return success(_record_detail(record_id), "Production record submitted for approval")


@bp.post("/production-records/<record_id>/approve")
@jwt_required
def approve_record(record_id):
    """POST /api/v1/production-records/{record_id}/approve (ADMIN) {comment?}
    SUBMITTED -> APPROVED. In ONE database transaction this issues every input from stock at its weighted-average cost
    (STOCK_OUT linked to the cycle and record). If any item lacks stock the whole approval is refused (422) and nothing changes.
    You cannot approve a record you recorded yourself."""
    record_id = validate_uuid_arg(record_id, "record_id")
    farm_id = require_entity_permission("production_record", record_id, "production.approve")
    data = validate(request.get_json(silent=True) or {}, {"comment": {"type": "str", "max": 500}})
    me = g.current_user["user_id"]
    with transaction():
        old = fetch_one("SELECT * FROM production_records WHERE record_id = %s AND deleted_at IS NULL FOR UPDATE", (record_id,))
        if old["approval_status"] != "SUBMITTED":
            raise Conflict(f"Only submitted records can be approved (this one is {old['approval_status']})")
        if old["recorded_by"] == me:
            raise Forbidden("You cannot approve a record you recorded yourself")
        posted = []
        for i in fetch_all("SELECT id, inventory_item_id, quantity_used FROM production_record_inputs WHERE record_id = %s ORDER BY inventory_item_id FOR UPDATE", (record_id,)):
            tx = inventory_service.issue_stock(i["inventory_item_id"], farm_id, i["quantity_used"], me, cycle_id=old["cycle_id"], production_record_id=record_id,
                                               transaction_date=old["activity_date"], reference_number=f"PR-{record_id}-{i['id']}",
                                               remarks="Issued on approval of production record")
            execute("UPDATE production_record_inputs SET inventory_transaction_id = %s, unit_cost = %s WHERE id = %s", (tx["transaction_id"], tx["unit_cost"], i["id"]))
            posted.append({"item": tx["item_name"], "quantity": str(i["quantity_used"]), "unit_cost": str(tx["unit_cost"])})
        execute("UPDATE production_records SET approval_status = 'APPROVED', reviewed_by = %s, reviewed_at = NOW(), review_comment = %s WHERE record_id = %s",
                (me, data.get("comment"), record_id))
        log_audit("APPROVE", "production_records", record_id, previous={"approval_status": "SUBMITTED"}, new={"approval_status": "APPROVED", "stock_issued": posted}, farm_id=farm_id)
        notify_users([old["recorded_by"]], farm_id, "PRODUCTION_UPDATE", "Production record approved", f"Your record of {old['activity_date']} was approved.",
                     "NORMAL", "production_record", record_id)
    return success(_record_detail(record_id), "Production record approved")


@bp.post("/production-records/<record_id>/reject")
@jwt_required
def reject_record(record_id):
    """POST /api/v1/production-records/{record_id}/reject (ADMIN) {reason} - SUBMITTED -> REJECTED; the author is notified and can edit and resubmit."""
    record_id = validate_uuid_arg(record_id, "record_id")
    farm_id = require_entity_permission("production_record", record_id, "production.approve")
    data = validate(get_json_body(), {"reason": {"type": "str", "required": True, "max": 500}})
    with transaction():
        old = fetch_one("SELECT * FROM production_records WHERE record_id = %s AND deleted_at IS NULL FOR UPDATE", (record_id,))
        if old["approval_status"] != "SUBMITTED":
            raise Conflict(f"Only submitted records can be rejected (this one is {old['approval_status']})")
        execute("UPDATE production_records SET approval_status = 'REJECTED', reviewed_by = %s, reviewed_at = NOW(), review_comment = %s WHERE record_id = %s",
                (g.current_user["user_id"], data["reason"], record_id))
        log_audit("REJECT", "production_records", record_id, previous={"approval_status": "SUBMITTED"}, new={"approval_status": "REJECTED", "reason": data["reason"]}, farm_id=farm_id)
        notify_users([old["recorded_by"]], farm_id, "PRODUCTION_UPDATE", "Production record rejected", f"Reason: {data['reason']}", "HIGH", "production_record", record_id)
    return success(_record_detail(record_id), "Production record rejected")
