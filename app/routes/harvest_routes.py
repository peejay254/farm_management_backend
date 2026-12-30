"""Harvest records and sales. Every sale also writes exactly one farm_revenue row (same transaction), so revenue is never double counted."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from flask import Blueprint, g, request

from app.database.db_helpers import execute, fetch_all, fetch_one, in_clause, new_uuid, paginate, soft_delete, transaction
from app.middleware.authentication import jwt_required
from app.middleware.permissions import farm_role_name, farm_scope, require_entity_permission, requested_farm_scope
from app.routes.upload_routes import IMG, register_entity_rule
from app.services.audit_service import log_audit
from app.services.crop_health_service import phi_conflicts, phi_message
from app.utils.lookups import require_unit, vfail
from app.utils.responses import BadRequest, Conflict, Forbidden, NotFound, ValidationError, created, success
from app.utils.validators import get_json_body, parse_date_arg, parse_enum_arg, validate, validate_uuid_arg
from app.utils.formatting import fq
from app.utils.timeutil import today as nairobi_today

bp = Blueprint("harvest", __name__, url_prefix="/api/v1")
Q3 = Decimal("0.001")
PAY_METHODS = ["CASH", "MPESA", "BANK_TRANSFER", "CHEQUE", "CREDIT", "OTHER"]

register_entity_rule("HARVEST", dict(farm_sql="SELECT farm_id FROM harvest_records WHERE harvest_id = %s AND deleted_at IS NULL",
                                    perms=("harvest.create", "harvest.update"), photo=None, allowed=IMG))

QTY = {"type": "decimal", "min": 0, "max": 100000000, "places": 3}
HARVEST_SCHEMA = {
    "cycle_id": {"type": "uuid", "required": True}, "harvest_date": {"type": "date", "required": True},
    "quantity_harvested": {"type": "decimal", "required": True, "gt": 0, "max": 100000000, "places": 3}, "unit": {"type": "str", "max": 20},
    "quantity_kg": {"type": "decimal", "gt": 0, "max": 100000000, "places": 3},
    "grade_a_quantity": QTY, "grade_b_quantity": QTY, "grade_c_quantity": QTY, "rejected_quantity": QTY,
    "quality_notes": {"type": "str", "max": 5000}, "harvesting_labour_cost": {"type": "decimal", "min": 0, "max": 1000000000, "places": 2}, "remarks": {"type": "str", "max": 5000},
}
SALE_FIELDS = ("quantity_sold", "quantity_available")


def to_kg(qty, unit, given_kg):
    """Normalise a harvested quantity to kilograms (needed for yield per acre and cost per kg)."""
    row = fetch_one("SELECT unit_type, to_base_factor FROM units_of_measure WHERE unit_code = %s", (unit,))
    if not row:
        vfail("unit", "Unknown unit")
    if row["unit_type"] == "MASS" and row["to_base_factor"]:
        return (qty * row["to_base_factor"]).quantize(Q3, rounding=ROUND_HALF_UP)
    if given_kg is None:
        vfail("quantity_kg", f"Required when the unit is {unit} (it cannot be converted to kg automatically): give the total weight in kg")
    return given_kg


def _check_grades(d):
    total = sum((d.get(k) or Decimal(0)) for k in ("grade_a_quantity", "grade_b_quantity", "grade_c_quantity", "rejected_quantity"))
    if total > d["quantity_harvested"]:
        vfail("grade_a_quantity", f"Grades plus rejected ({fq(total)}) cannot exceed the quantity harvested ({fq(d['quantity_harvested'])})")


SELECT = ("SELECT h.harvest_id, h.cycle_id, c.cycle_name, h.farm_id, h.crop_id, cr.crop_name, c.block_id, b.block_name, h.harvest_date, h.quantity_harvested, h.unit, h.quantity_kg, "
          "h.grade_a_quantity, h.grade_b_quantity, h.grade_c_quantity, h.rejected_quantity, h.saleable_quantity, h.quality_notes, h.harvesting_labour_cost, h.recorded_by, "
          "u.full_name AS recorded_by_name, h.remarks, h.created_at, h.updated_at, "
          "COALESCE((SELECT SUM(s.quantity_sold) FROM harvest_sales s WHERE s.harvest_id = h.harvest_id AND s.cancelled_at IS NULL), 0) AS quantity_sold "
          "FROM harvest_records h JOIN production_cycles c ON c.cycle_id = h.cycle_id JOIN crops cr ON cr.crop_id = h.crop_id JOIN farm_blocks b ON b.block_id = c.block_id "
          "JOIN users u ON u.user_id = h.recorded_by ")


def _present(rows):
    """Agronomists do not see sales information (sales.view is an owner/admin permission)."""
    allowed = set(farm_scope("sales.view"))
    for r in rows:
        r["quantity_available"] = r["saleable_quantity"] - r["quantity_sold"]
        if r["farm_id"] not in allowed:
            for k in SALE_FIELDS:
                r.pop(k, None)
    return rows


def _harvest(hid):
    h = fetch_one(SELECT + "WHERE h.harvest_id = %s AND h.deleted_at IS NULL", (hid,))
    if not h:
        raise NotFound("Harvest record not found")
    return _present([h])[0]


def _can_modify(farm_id, rec):
    """ADMIN may correct any harvest; others (AGRONOMIST) only their own."""
    return farm_role_name(farm_id) == "ADMIN" or rec["recorded_by"] == g.current_user["user_id"]


@bp.post("/harvests")
@jwt_required
def create_harvest():
    """POST /api/v1/harvests (AGRONOMIST)  cycle_id, harvest_date, quantity_harvested (required); unit (default = crop's yield unit), quantity_kg (needed for units that are not
    weights, e.g. CRATE), grade_a/b/c_quantity, rejected_quantity, quality_notes, harvesting_labour_cost, remarks.
    A cycle can have many harvest sessions. The first harvest moves an ACTIVE cycle to HARVESTING."""
    d = validate(get_json_body(), HARVEST_SCHEMA)
    farm_id = require_entity_permission("cycle", d["cycle_id"], "harvest.create")
    cycle = fetch_one("SELECT c.*, cr.default_yield_unit FROM production_cycles c JOIN crops cr ON cr.crop_id = c.crop_id WHERE c.cycle_id = %s", (d["cycle_id"],))
    if cycle["cycle_status"] not in ("ACTIVE", "HARVESTING"):
        raise Conflict(f"Harvests can only be recorded for ACTIVE or HARVESTING cycles (this one is {cycle['cycle_status']})")
    if d["harvest_date"] > nairobi_today():
        vfail("harvest_date", "Cannot be in the future")
    if d["harvest_date"] < cycle["planting_date"]:
        vfail("harvest_date", "Cannot be before the planting date")
    conflicts = phi_conflicts(d["cycle_id"], d["harvest_date"])
    if conflicts:
        vfail("harvest_date", phi_message(conflicts))                       # food-safety guard: never record a harvest inside a pre-harvest interval
    unit = require_unit(d.get("unit") or cycle["default_yield_unit"], "unit")
    _check_grades(d)
    kg = to_kg(d["quantity_harvested"], unit, d.get("quantity_kg"))
    hid = new_uuid()
    with transaction():
        execute("INSERT INTO harvest_records (harvest_id, cycle_id, farm_id, crop_id, harvest_date, quantity_harvested, unit, quantity_kg, grade_a_quantity, grade_b_quantity, "
                "grade_c_quantity, rejected_quantity, quality_notes, harvesting_labour_cost, recorded_by, remarks) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (hid, d["cycle_id"], farm_id, cycle["crop_id"], d["harvest_date"], d["quantity_harvested"], unit, kg, d.get("grade_a_quantity", 0), d.get("grade_b_quantity", 0),
                 d.get("grade_c_quantity", 0), d.get("rejected_quantity", 0), d.get("quality_notes"), d.get("harvesting_labour_cost", 0), g.current_user["user_id"], d.get("remarks")))
        if cycle["cycle_status"] == "ACTIVE":
            execute("UPDATE production_cycles SET cycle_status = 'HARVESTING' WHERE cycle_id = %s", (d["cycle_id"],))
        log_audit("CREATE", "harvest_records", hid, new={**d, "unit": unit, "quantity_kg": kg}, farm_id=farm_id)
    return created(_harvest(hid), "Harvest recorded successfully")


def _list(extra_where=None, extra_params=None):
    marks, ids = in_clause(requested_farm_scope("harvest.view"))
    where, params = [f"h.farm_id IN ({marks})", "h.deleted_at IS NULL"] + (extra_where or []), list(ids) + (extra_params or [])
    for arg, col in (("cycle_id", "h.cycle_id"), ("block_id", "c.block_id")):
        if request.args.get(arg) and not (extra_where and arg == "cycle_id"):
            where.append(f"{col} = %s"); params.append(validate_uuid_arg(request.args[arg], arg))
    if request.args.get("crop_id"):
        try:
            where.append("h.crop_id = %s"); params.append(int(request.args["crop_id"]))
        except ValueError:
            raise BadRequest("crop_id must be an integer")
    if parse_date_arg("date_from"):
        where.append("h.harvest_date >= %s"); params.append(parse_date_arg("date_from"))
    if parse_date_arg("date_to"):
        where.append("h.harvest_date <= %s"); params.append(parse_date_arg("date_to"))
    items, meta = paginate(SELECT + "WHERE " + " AND ".join(where), params,
                           {"harvest_date": "h.harvest_date", "created_at": "h.created_at", "quantity_kg": "h.quantity_kg", "crop_name": "cr.crop_name"},
                           "harvest_date", "h.harvest_id", default_dir="desc")
    s = fetch_one("SELECT COUNT(*) AS sessions, COALESCE(SUM(h.quantity_kg),0) AS total_kg, "
                  "COALESCE(SUM(h.grade_a_quantity * h.quantity_kg / h.quantity_harvested),0) AS grade_a_kg, COALESCE(SUM(h.grade_b_quantity * h.quantity_kg / h.quantity_harvested),0) AS grade_b_kg, "
                  "COALESCE(SUM(h.grade_c_quantity * h.quantity_kg / h.quantity_harvested),0) AS grade_c_kg, COALESCE(SUM(h.rejected_quantity * h.quantity_kg / h.quantity_harvested),0) AS rejected_kg "
                  "FROM harvest_records h JOIN production_cycles c ON c.cycle_id = h.cycle_id WHERE " + " AND ".join(where), params)
    meta["summary"] = {k: (round(v, 3) if isinstance(v, Decimal) else v) for k, v in s.items()}
    return _present(items), meta


@bp.get("/harvests")
@jwt_required
def list_harvests():
    """GET /api/v1/harvests?farm_id=&cycle_id=&block_id=&crop_id=&date_from=&date_to=&page=&per_page=&sort_by=harvest_date|created_at|quantity_kg|crop_name&sort_dir=
    meta.summary = sessions, total kg and kg by grade for the filter. Sales figures are shown only to roles with sales.view."""
    items, meta = _list()
    return success(items, "Harvest records retrieved", meta=meta)


@bp.get("/crop-cycles/<cycle_id>/harvests")
@jwt_required
def cycle_harvests(cycle_id):
    """GET /api/v1/crop-cycles/{cycle_id}/harvests"""
    cid = validate_uuid_arg(cycle_id, "cycle_id")
    require_entity_permission("cycle", cid, "harvest.view")
    items, meta = _list(["h.cycle_id = %s"], [cid])
    return success(items, "Harvest records retrieved", meta=meta)


@bp.get("/harvests/<harvest_id>")
@jwt_required
def get_harvest(harvest_id):
    """GET /api/v1/harvests/{harvest_id}"""
    hid = validate_uuid_arg(harvest_id, "harvest_id")
    farm_id = require_entity_permission("harvest", hid, "harvest.view")
    h = _harvest(hid)
    h["files"] = fetch_all("SELECT file_id, original_name, mime_type, size_bytes, created_at FROM file_attachments WHERE entity_type = 'HARVEST' AND entity_id = %s AND deleted_at IS NULL", (hid,))
    return success(h, "Harvest record retrieved")


@bp.put("/harvests/<harvest_id>")
@jwt_required
def update_harvest(harvest_id):
    """PUT /api/v1/harvests/{harvest_id} - AGRONOMIST (own records) / ADMIN (any). Cycle and crop cannot change; quantity cannot drop below what has already been sold."""
    hid = validate_uuid_arg(harvest_id, "harvest_id")
    farm_id = require_entity_permission("harvest", hid, "harvest.update")
    data = validate(get_json_body(), {k: v for k, v in HARVEST_SCHEMA.items() if k != "cycle_id"}, partial=True)
    if not data:
        raise BadRequest("Nothing to update")
    with transaction():
        old = fetch_one("SELECT * FROM harvest_records WHERE harvest_id = %s AND deleted_at IS NULL FOR UPDATE", (hid,))
        if not _can_modify(farm_id, old):
            raise Forbidden("You can only edit harvest records you recorded")
        cyc = fetch_one("SELECT planting_date, cycle_status FROM production_cycles WHERE cycle_id = %s", (old["cycle_id"],))
        if cyc["cycle_status"] in ("COMPLETED", "CANCELLED"):
            raise Conflict(f"The cycle is {cyc['cycle_status'].lower()}; its harvest records are locked")
        merged = {**old, **data}
        if "harvest_date" in data and not (cyc["planting_date"] <= data["harvest_date"] <= nairobi_today()):
            vfail("harvest_date", "Must be between the planting date and today")
        if "harvest_date" in data:
            conflicts = phi_conflicts(old["cycle_id"], data["harvest_date"])
            if conflicts:
                vfail("harvest_date", phi_message(conflicts))
        sold = fetch_one("SELECT COALESCE(SUM(quantity_sold),0) AS q, COUNT(*) AS n FROM harvest_sales WHERE harvest_id = %s AND cancelled_at IS NULL", (hid,))
        if "unit" in data:
            data["unit"] = merged["unit"] = require_unit(data["unit"], "unit")
            if data["unit"] != old["unit"] and fetch_one("SELECT 1 AS x FROM harvest_sales WHERE harvest_id = %s LIMIT 1", (hid,)):
                raise Conflict("The unit cannot change once sales exist for this harvest")
        _check_grades(merged)
        if {"quantity_harvested", "unit", "quantity_kg"} & data.keys():
            data["quantity_kg"] = to_kg(merged["quantity_harvested"], merged["unit"], data.get("quantity_kg") or (old["quantity_kg"] if merged["unit"] == old["unit"] and "quantity_harvested" not in data else None))
        saleable = merged["quantity_harvested"] - merged["rejected_quantity"]
        if saleable < sold["q"]:
            vfail("quantity_harvested", f"{fq(sold['q'])} {old['unit']} has already been sold; the saleable quantity cannot fall below that")
        execute("UPDATE harvest_records SET " + ", ".join(f"{k} = %s" for k in data) + " WHERE harvest_id = %s", list(data.values()) + [hid])
        log_audit("UPDATE", "harvest_records", hid, previous={k: old[k] for k in data}, new=data, farm_id=farm_id)
    return success(_harvest(hid), "Harvest record updated")


@bp.delete("/harvests/<harvest_id>")
@jwt_required
def delete_harvest(harvest_id):
    """DELETE /api/v1/harvests/{harvest_id} - soft delete; refused while active sales exist (cancel them first)."""
    hid = validate_uuid_arg(harvest_id, "harvest_id")
    farm_id = require_entity_permission("harvest", hid, "harvest.update")
    with transaction():
        old = fetch_one("SELECT * FROM harvest_records WHERE harvest_id = %s AND deleted_at IS NULL FOR UPDATE", (hid,))
        if not _can_modify(farm_id, old):
            raise Forbidden("You can only delete harvest records you recorded")
        if fetch_one("SELECT 1 AS x FROM harvest_sales WHERE harvest_id = %s AND cancelled_at IS NULL LIMIT 1", (hid,)):
            raise Conflict("This harvest has sales. Cancel them first")
        if fetch_one("SELECT 1 AS x FROM production_cycles WHERE cycle_id = %s AND cycle_status IN ('COMPLETED','CANCELLED')", (old["cycle_id"],)):
            raise Conflict("Harvest records of a completed or cancelled cycle are locked")
        soft_delete("harvest_records", "harvest_id", hid, g.current_user["user_id"])
        log_audit("DELETE", "harvest_records", hid, previous={"quantity_harvested": old["quantity_harvested"], "unit": old["unit"]}, farm_id=farm_id)
    return success(None, "Harvest record deleted")


# ====================================================================== sales
def _pay_status(total, received):
    if received <= 0:
        return "PENDING"
    return "PAID" if received >= total else "PARTIAL"


def _sale(sid):
    s = fetch_one("SELECT s.sale_id, s.harvest_id, s.unit, s.customer_name, s.customer_phone, s.quantity_sold, s.selling_price_per_unit, s.total_amount, s.amount_received, "
                  "s.total_amount - s.amount_received AS amount_outstanding, s.sale_date, s.payment_status, s.payment_method, s.recorded_by, u.full_name AS recorded_by_name, "
                  "s.created_at, s.cancelled_at FROM harvest_sales s JOIN users u ON u.user_id = s.recorded_by WHERE s.sale_id = %s", (sid,))
    if not s:
        raise NotFound("Sale not found")
    return s


SALE_SCHEMA = {
    "customer_name": {"type": "str", "required": True, "max": 150}, "customer_phone": {"type": "phone"},
    "quantity_sold": {"type": "decimal", "required": True, "gt": 0, "max": 100000000, "places": 3},
    "selling_price_per_unit": {"type": "decimal", "required": True, "min": 0, "max": 100000000, "places": 2},
    "sale_date": {"type": "date"}, "payment_method": {"type": "enum", "choices": PAY_METHODS},
    "amount_received": {"type": "decimal", "min": 0, "max": 100000000000, "places": 2},
}


@bp.post("/harvests/<harvest_id>/sales")
@jwt_required
def create_sale(harvest_id):
    """POST /api/v1/harvests/{harvest_id}/sales (ADMIN)  customer_name, quantity_sold, selling_price_per_unit required; sale_date (default today), payment_method,
    amount_received (payment_status is derived: 0 = PENDING, part = PARTIAL, full = PAID), customer_phone.
    Partial sales are supported; the total sold can never exceed the saleable quantity (checked here and again by a database trigger).
    One revenue entry is created automatically."""
    hid = validate_uuid_arg(harvest_id, "harvest_id")
    farm_id = require_entity_permission("harvest", hid, "sales.create")
    d = validate(get_json_body(), SALE_SCHEMA)
    sid = new_uuid()
    with transaction():
        h = fetch_one("SELECT h.*, cr.crop_name, c.cycle_status FROM harvest_records h JOIN crops cr ON cr.crop_id = h.crop_id JOIN production_cycles c ON c.cycle_id = h.cycle_id "
                      "WHERE h.harvest_id = %s AND h.deleted_at IS NULL FOR UPDATE", (hid,))
        if h["cycle_status"] == "CANCELLED":
            raise Conflict("The cycle is cancelled")
        sale_date = d.get("sale_date") or nairobi_today()
        if sale_date < h["harvest_date"] or sale_date > nairobi_today():
            vfail("sale_date", "Must be between the harvest date and today")
        sold = fetch_one("SELECT COALESCE(SUM(quantity_sold),0) AS q FROM harvest_sales WHERE harvest_id = %s AND cancelled_at IS NULL", (hid,))["q"]
        available = h["saleable_quantity"] - sold
        if d["quantity_sold"] > available:
            raise ValidationError(f"Only {fq(available)} {h['unit']} is still available to sell from this harvest (harvested {fq(h['quantity_harvested'])}, rejected {fq(h['rejected_quantity'])}, already sold {fq(sold)})",
                                  [{"field": "quantity_sold", "message": f"Maximum {fq(available)} {h['unit']}"}])
        total = (d["quantity_sold"] * d["selling_price_per_unit"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        received = d.get("amount_received") or Decimal(0)
        if received > total:
            vfail("amount_received", f"Cannot exceed the sale total ({fq(total)})")
        status = _pay_status(total, received)
        execute("INSERT INTO harvest_sales (sale_id, harvest_id, unit, customer_name, customer_phone, quantity_sold, selling_price_per_unit, amount_received, sale_date, payment_status, "
                "payment_method, recorded_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (sid, hid, h["unit"], d["customer_name"], d.get("customer_phone"), d["quantity_sold"], d["selling_price_per_unit"], received, sale_date, status,
                 d.get("payment_method", "CASH"), g.current_user["user_id"]))
        execute("INSERT INTO farm_revenue (revenue_id, farm_id, cycle_id, harvest_id, sale_id, revenue_source, description, quantity, unit_price, total_amount, transaction_date, payment_status, recorded_by) "
                "VALUES (%s,%s,%s,%s,%s,'CROP_SALE',%s,%s,%s,%s,%s,%s,%s)",
                (new_uuid(), farm_id, h["cycle_id"], hid, sid, f"Sale of {h['crop_name']} to {d['customer_name']}"[:255], d["quantity_sold"], d["selling_price_per_unit"], total, sale_date, status, g.current_user["user_id"]))
        log_audit("CREATE", "harvest_sales", sid, new={"harvest_id": hid, "quantity_sold": d["quantity_sold"], "total_amount": total, "customer": d["customer_name"]}, farm_id=farm_id)
    out = _sale(sid)
    out["quantity_available_after"] = available - d["quantity_sold"]
    return created(out, "Sale recorded successfully")


@bp.get("/harvests/<harvest_id>/sales")
@jwt_required
def list_sales(harvest_id):
    """GET /api/v1/harvests/{harvest_id}/sales?include_cancelled=true (OWNER, ADMIN) -> sales + totals"""
    hid = validate_uuid_arg(harvest_id, "harvest_id")
    require_entity_permission("harvest", hid, "sales.view")
    cond = "" if request.args.get("include_cancelled", "").lower() == "true" else " AND s.cancelled_at IS NULL"
    rows = fetch_all("SELECT s.sale_id, s.harvest_id, s.unit, s.customer_name, s.customer_phone, s.quantity_sold, s.selling_price_per_unit, s.total_amount, s.amount_received, "
                     "s.total_amount - s.amount_received AS amount_outstanding, s.sale_date, s.payment_status, s.payment_method, s.recorded_by, u.full_name AS recorded_by_name, "
                     "s.created_at, s.cancelled_at FROM harvest_sales s JOIN users u ON u.user_id = s.recorded_by WHERE s.harvest_id = %s" + cond + " ORDER BY s.sale_date DESC, s.created_at DESC", (hid,))
    live = [r for r in rows if r["cancelled_at"] is None]
    h = _harvest(hid)
    totals = {"saleable_quantity": h["saleable_quantity"], "quantity_sold": sum((r["quantity_sold"] for r in live), Decimal(0)), "unit": h["unit"],
              "revenue": sum((r["total_amount"] for r in live), Decimal(0)), "received": sum((r["amount_received"] for r in live), Decimal(0))}
    totals["quantity_available"] = totals["saleable_quantity"] - totals["quantity_sold"]
    totals["outstanding"] = totals["revenue"] - totals["received"]
    return success(rows, "Sales retrieved", meta={"totals": totals})


@bp.patch("/harvests/<harvest_id>/sales/<sale_id>/payment")
@jwt_required
def record_payment(harvest_id, sale_id):
    """PATCH /api/v1/harvests/{harvest_id}/sales/{sale_id}/payment (ADMIN)  {"amount_received": <cumulative amount>, "payment_method"?}"""
    hid, sid = validate_uuid_arg(harvest_id, "harvest_id"), validate_uuid_arg(sale_id, "sale_id")
    farm_id = require_entity_permission("harvest", hid, "sales.create")
    d = validate(get_json_body(), {"amount_received": {"type": "decimal", "required": True, "min": 0, "max": 100000000000, "places": 2}, "payment_method": {"type": "enum", "choices": PAY_METHODS}})
    with transaction():
        s = fetch_one("SELECT * FROM harvest_sales WHERE sale_id = %s AND harvest_id = %s FOR UPDATE", (sid, hid))
        if not s:
            raise NotFound("Sale not found")
        if s["cancelled_at"]:
            raise Conflict("The sale is cancelled")
        if d["amount_received"] > s["total_amount"]:
            vfail("amount_received", f"Cannot exceed the sale total ({fq(s['total_amount'])})")
        status = _pay_status(s["total_amount"], d["amount_received"])
        execute("UPDATE harvest_sales SET amount_received = %s, payment_status = %s, payment_method = COALESCE(%s, payment_method) WHERE sale_id = %s", (d["amount_received"], status, d.get("payment_method"), sid))
        execute("UPDATE farm_revenue SET payment_status = %s WHERE sale_id = %s", (status, sid))
        log_audit("UPDATE", "harvest_sales", sid, previous={"amount_received": s["amount_received"], "payment_status": s["payment_status"]},
                  new={"amount_received": d["amount_received"], "payment_status": status}, farm_id=farm_id)
    return success(_sale(sid), "Payment recorded")


@bp.delete("/harvests/<harvest_id>/sales/<sale_id>")
@jwt_required
def cancel_sale(harvest_id, sale_id):
    """DELETE /api/v1/harvests/{harvest_id}/sales/{sale_id} (ADMIN) - cancels the sale: the quantity becomes available again and its revenue entry is removed (history kept)."""
    hid, sid = validate_uuid_arg(harvest_id, "harvest_id"), validate_uuid_arg(sale_id, "sale_id")
    farm_id = require_entity_permission("harvest", hid, "sales.create")
    with transaction():
        s = fetch_one("SELECT * FROM harvest_sales WHERE sale_id = %s AND harvest_id = %s FOR UPDATE", (sid, hid))
        if not s or s["cancelled_at"]:
            raise NotFound("Active sale not found")
        execute("UPDATE harvest_sales SET cancelled_at = NOW() WHERE sale_id = %s", (sid,))
        execute("UPDATE farm_revenue SET deleted_at = NOW() WHERE sale_id = %s", (sid,))
        log_audit("DELETE", "harvest_sales", sid, previous={"quantity_sold": s["quantity_sold"], "total_amount": s["total_amount"]}, farm_id=farm_id)
    return success(None, "Sale cancelled")
