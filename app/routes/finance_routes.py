"""Expenses, revenue and financial summaries (see docs/ACCOUNTING_MODEL.md for the no-double-counting rules)."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from flask import Blueprint, g, request

from app.database.db_helpers import execute, fetch_all, fetch_one, in_clause, like_pattern, new_uuid, paginate, soft_delete, transaction
from app.middleware.authentication import jwt_required
from app.middleware.permissions import farm_scope, permission_required, require_entity_permission, require_farm_permission, requested_farm_scope
from app.routes.upload_routes import IMG, register_entity_rule
from app.services import finance_service as fin
from app.services.audit_service import log_audit
from app.utils.lookups import vfail
from app.utils.responses import BadRequest, Conflict, NotFound, ValidationError, created, success
from app.utils.validators import get_json_body, parse_date_arg, parse_enum_arg, validate, validate_uuid_arg
from app.utils.formatting import fq
from app.utils.timeutil import today as nairobi_today

bp = Blueprint("finance", __name__, url_prefix="/api/v1")
PAY_METHODS = ["CASH", "MPESA", "BANK_TRANSFER", "CHEQUE", "CREDIT", "OTHER"]
REVENUE_SOURCES = ["BYPRODUCT_SALE", "SERVICE_INCOME", "GRANT_SUBSIDY", "OTHER"]       # CROP_SALE is created only by POST /harvests/{id}/sales

register_entity_rule("EXPENSE_RECEIPT", dict(farm_sql="SELECT farm_id FROM farm_expenses WHERE expense_id = %s AND deleted_at IS NULL",
                                            perms=("expenses.create", "expenses.update"), photo=("farm_expenses", "expense_id", "receipt_image"), allowed=IMG + ("pdf",)))


# ====================================================================== expenses
@bp.get("/expense-categories")
@jwt_required
@permission_required("expenses.view")
def expense_categories():
    """GET /api/v1/expense-categories - with the flags that decide where a cost must be recorded.
    is_inventory_backed: record purchases as inventory STOCK_IN (cost is counted when the stock is used). is_activity_backed: record through production / harvest records."""
    return success(fetch_all("SELECT category_id, category_code, category_name, description, is_inventory_backed, is_activity_backed FROM expense_categories WHERE status = 'ACTIVE' ORDER BY category_name"),
                   "Expense categories retrieved")


EXP_SCHEMA = {
    "farm_id": {"type": "uuid", "required": True}, "category": {"type": "str", "max": 30}, "category_id": {"type": "int", "min": 1},
    "expense_description": {"type": "str", "required": True, "max": 255}, "amount": {"type": "decimal", "required": True, "gt": 0, "max": 100000000000, "places": 2},
    "payment_date": {"type": "date", "required": True}, "payment_method": {"type": "enum", "choices": PAY_METHODS},
    "cycle_id": {"type": "uuid"}, "block_id": {"type": "uuid"}, "reference_number": {"type": "str", "max": 60},
}


def _category(data):
    if data.get("category_id"):
        row = fetch_one("SELECT * FROM expense_categories WHERE category_id = %s AND status = 'ACTIVE'", (data["category_id"],))
    elif data.get("category"):
        row = fetch_one("SELECT * FROM expense_categories WHERE category_code = %s AND status = 'ACTIVE'", (data["category"].upper(),))
    else:
        vfail("category", "Give a category code (e.g. TRANSPORT) or category_id. See GET /expense-categories")
    if not row:
        vfail("category", "Unknown expense category. See GET /expense-categories")
    return row


def _check_expense(farm_id, cat, cycle_id, block_id):
    """Apply the accounting rules that keep costs from being counted twice."""
    etype = "DIRECT" if cycle_id else "OVERHEAD"
    if cat["is_inventory_backed"]:
        vfail("category", f"'{cat['category_name']}' purchases must be recorded as inventory stock received (STOCK_IN). The cost is counted when the stock is used on a crop, so recording it here would count it twice")
    if etype == "DIRECT" and cat["is_activity_backed"]:
        vfail("category", f"'{cat['category_name']}' costs of a crop are recorded on the production or harvest record (labour, equipment and other cost fields), not as a separate expense")
    if cycle_id and not fetch_one("SELECT 1 AS x FROM production_cycles WHERE cycle_id = %s AND farm_id = %s AND deleted_at IS NULL AND cycle_status <> 'CANCELLED'", (cycle_id, farm_id)):
        vfail("cycle_id", "Cycle not found on this farm (or it is cancelled)")
    if block_id and not fetch_one("SELECT 1 AS x FROM farm_blocks WHERE block_id = %s AND farm_id = %s AND deleted_at IS NULL", (block_id, farm_id)):
        vfail("block_id", "Block not found on this farm")
    return etype


EXP_SELECT = ("SELECT e.expense_id, e.farm_id, f.farm_name, e.expense_type, e.cycle_id, c.cycle_name, e.block_id, b.block_name, e.category_id, ec.category_code, ec.category_name, "
              "e.expense_description, e.amount, e.payment_date, e.payment_method, e.reference_number, e.receipt_image, e.recorded_by, u.full_name AS recorded_by_name, e.created_at, e.updated_at "
              "FROM farm_expenses e JOIN farms f ON f.farm_id = e.farm_id JOIN expense_categories ec ON ec.category_id = e.category_id JOIN users u ON u.user_id = e.recorded_by "
              "LEFT JOIN production_cycles c ON c.cycle_id = e.cycle_id LEFT JOIN farm_blocks b ON b.block_id = e.block_id ")


def _expense(eid):
    e = fetch_one(EXP_SELECT + "WHERE e.expense_id = %s AND e.deleted_at IS NULL", (eid,))
    if not e:
        raise NotFound("Expense not found")
    return e


@bp.post("/expenses")
@jwt_required
def create_expense():
    """POST /api/v1/expenses (ADMIN)  farm_id, category (code) or category_id, expense_description, amount, payment_date required; payment_method, reference_number, cycle_id, block_id optional.
    With cycle_id it is a DIRECT cost of that cycle; without it, a farm OVERHEAD. Seeds/fertilizer/chemical/packaging purchases belong in inventory, and crop labour/land-prep/irrigation/harvesting costs
    on production or harvest records - recording them here is refused (422) so nothing is counted twice. Attach a receipt with POST /files (EXPENSE_RECEIPT)."""
    d = validate(get_json_body(), EXP_SCHEMA)
    require_farm_permission(d["farm_id"], "expenses.create")
    if d["payment_date"] > nairobi_today():
        vfail("payment_date", "Cannot be in the future")
    cat = _category(d)
    etype = _check_expense(d["farm_id"], cat, d.get("cycle_id"), d.get("block_id"))
    eid = new_uuid()
    with transaction():
        execute("INSERT INTO farm_expenses (expense_id, farm_id, expense_type, cycle_id, block_id, category_id, expense_description, amount, payment_date, payment_method, reference_number, recorded_by) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", (eid, d["farm_id"], etype, d.get("cycle_id"), d.get("block_id"), cat["category_id"], d["expense_description"], d["amount"],
                                                                 d["payment_date"], d.get("payment_method", "CASH"), d.get("reference_number"), g.current_user["user_id"]))
        log_audit("CREATE", "farm_expenses", eid, new={**{k: v for k, v in d.items()}, "expense_type": etype, "category": cat["category_code"]}, farm_id=d["farm_id"])
    return created(_expense(eid), "Expense recorded successfully")


@bp.get("/expenses")
@jwt_required
def list_expenses():
    """GET /api/v1/expenses?farm_id=&cycle_id=&block_id=&category=&type=DIRECT|OVERHEAD&date_from=&date_to=&q=&page=&per_page=&sort_by=payment_date|amount|category_name|created_at (OWNER, ADMIN)"""
    marks, ids = in_clause(requested_farm_scope("expenses.view"))
    where, params = [f"e.farm_id IN ({marks})", "e.deleted_at IS NULL"], list(ids)
    for arg, col in (("cycle_id", "e.cycle_id"), ("block_id", "e.block_id")):
        if request.args.get(arg):
            where.append(f"{col} = %s"); params.append(validate_uuid_arg(request.args[arg], arg))
    if request.args.get("category"):
        where.append("ec.category_code = %s"); params.append(request.args["category"].upper()[:30])
    if request.args.get("type"):
        where.append("e.expense_type = %s"); params.append(parse_enum_arg("type", ["DIRECT", "OVERHEAD"]))
    if parse_date_arg("date_from"):
        where.append("e.payment_date >= %s"); params.append(parse_date_arg("date_from"))
    if parse_date_arg("date_to"):
        where.append("e.payment_date <= %s"); params.append(parse_date_arg("date_to"))
    if request.args.get("q"):
        like = like_pattern(request.args["q"][:100]); where.append("(e.expense_description LIKE %s OR e.reference_number LIKE %s)"); params += [like, like]
    items, meta = paginate(EXP_SELECT + "WHERE " + " AND ".join(where), params, {"payment_date": "e.payment_date", "amount": "e.amount", "category_name": "ec.category_name", "created_at": "e.created_at"},
                           "payment_date", "e.expense_id", default_dir="desc")
    s = fetch_one("SELECT COALESCE(SUM(e.amount),0) AS total, COALESCE(SUM(CASE WHEN e.expense_type='DIRECT' THEN e.amount END),0) AS direct, "
                  "COALESCE(SUM(CASE WHEN e.expense_type='OVERHEAD' THEN e.amount END),0) AS overhead FROM farm_expenses e JOIN expense_categories ec ON ec.category_id = e.category_id WHERE " + " AND ".join(where), params)
    meta["summary"] = {k: fin.q2(v) for k, v in s.items()}
    return success(items, "Expenses retrieved", meta=meta)


@bp.get("/expenses/<expense_id>")
@jwt_required
def get_expense(expense_id):
    """GET /api/v1/expenses/{expense_id}"""
    eid = validate_uuid_arg(expense_id, "expense_id")
    require_entity_permission("expense", eid, "expenses.view")
    e = _expense(eid)
    e["files"] = fetch_all("SELECT file_id, original_name, mime_type, size_bytes, created_at FROM file_attachments WHERE entity_type = 'EXPENSE_RECEIPT' AND entity_id = %s AND deleted_at IS NULL", (eid,))
    return success(e, "Expense retrieved")


@bp.put("/expenses/<expense_id>")
@jwt_required
def update_expense(expense_id):
    """PUT /api/v1/expenses/{expense_id} (ADMIN) - all fields except the farm. Send cycle_id: null to turn a direct cost into an overhead."""
    eid = validate_uuid_arg(expense_id, "expense_id")
    farm_id = require_entity_permission("expense", eid, "expenses.update")
    body = get_json_body()
    data = validate(body, {k: v for k, v in EXP_SCHEMA.items() if k != "farm_id"}, partial=True)
    if not data:
        raise BadRequest("Nothing to update")
    with transaction():
        old = fetch_one("SELECT * FROM farm_expenses WHERE expense_id = %s AND deleted_at IS NULL FOR UPDATE", (eid,))
        cat = _category(data) if ("category" in data or "category_id" in data) else fetch_one("SELECT * FROM expense_categories WHERE category_id = %s", (old["category_id"],))
        cycle_id = data["cycle_id"] if "cycle_id" in data else old["cycle_id"]
        block_id = data["block_id"] if "block_id" in data else old["block_id"]
        if "payment_date" in data and data["payment_date"] > nairobi_today():
            vfail("payment_date", "Cannot be in the future")
        etype = _check_expense(farm_id, cat, cycle_id, block_id)
        changes = {k: v for k, v in data.items() if k not in ("category", "category_id")}
        changes.update(category_id=cat["category_id"], expense_type=etype, cycle_id=cycle_id, block_id=block_id)
        execute("UPDATE farm_expenses SET " + ", ".join(f"{k} = %s" for k in changes) + " WHERE expense_id = %s", list(changes.values()) + [eid])
        log_audit("UPDATE", "farm_expenses", eid, previous={k: old[k] for k in changes}, new=changes, farm_id=farm_id)
    return success(_expense(eid), "Expense updated")


@bp.delete("/expenses/<expense_id>")
@jwt_required
def delete_expense(expense_id):
    """DELETE /api/v1/expenses/{expense_id} (ADMIN) - soft delete (kept in the audit trail)."""
    eid = validate_uuid_arg(expense_id, "expense_id")
    farm_id = require_entity_permission("expense", eid, "expenses.update")
    with transaction():
        old = _expense(eid)
        soft_delete("farm_expenses", "expense_id", eid, g.current_user["user_id"])
        log_audit("DELETE", "farm_expenses", eid, previous={"amount": old["amount"], "category": old["category_code"]}, farm_id=farm_id)
    return success(None, "Expense deleted")


# ====================================================================== revenue
REV_SELECT = ("SELECT r.revenue_id, r.farm_id, f.farm_name, r.cycle_id, c.cycle_name, r.harvest_id, r.sale_id, r.revenue_source, r.description, r.quantity, r.unit_price, r.total_amount, "
              "r.transaction_date, r.payment_status, r.recorded_by, u.full_name AS recorded_by_name, r.created_at FROM farm_revenue r JOIN farms f ON f.farm_id = r.farm_id "
              "JOIN users u ON u.user_id = r.recorded_by LEFT JOIN production_cycles c ON c.cycle_id = r.cycle_id ")


@bp.post("/revenue")
@jwt_required
def create_revenue():
    """POST /api/v1/revenue (ADMIN) - income that is NOT a crop sale: revenue_source BYPRODUCT_SALE | SERVICE_INCOME | GRANT_SUBSIDY | OTHER.
    Give total_amount, or quantity + unit_price. Crop sales are recorded with POST /harvests/{id}/sales (which creates the revenue entry itself)."""
    body = get_json_body()
    if str(body.get("revenue_source", "")).upper() == "CROP_SALE":
        raise ValidationError("Validation failed", [{"field": "revenue_source", "message": "Crop sales are recorded with POST /harvests/{harvest_id}/sales so revenue stays linked to the harvest and is never double counted"}])
    d = validate(body, {"farm_id": {"type": "uuid", "required": True}, "revenue_source": {"type": "enum", "required": True, "choices": REVENUE_SOURCES},
                        "description": {"type": "str", "max": 255}, "quantity": {"type": "decimal", "gt": 0, "max": 100000000, "places": 3},
                        "unit_price": {"type": "decimal", "min": 0, "max": 100000000, "places": 2}, "total_amount": {"type": "decimal", "min": 0, "max": 100000000000, "places": 2},
                        "transaction_date": {"type": "date", "required": True}, "payment_status": {"type": "enum", "choices": ["PENDING", "PARTIAL", "PAID"]}, "cycle_id": {"type": "uuid"}})
    require_farm_permission(d["farm_id"], "revenue.create")
    if d["transaction_date"] > nairobi_today():
        vfail("transaction_date", "Cannot be in the future")
    if d.get("quantity") is not None and d.get("unit_price") is not None:
        calc = (d["quantity"] * d["unit_price"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if d.get("total_amount") is not None and abs(d["total_amount"] - calc) >= Decimal("0.01"):
            vfail("total_amount", f"Does not equal quantity x unit_price ({fq(calc)})")
        d["total_amount"] = calc
    if d.get("total_amount") is None:
        vfail("total_amount", "Give total_amount, or quantity and unit_price")
    if d.get("cycle_id") and not fetch_one("SELECT 1 AS x FROM production_cycles WHERE cycle_id = %s AND farm_id = %s AND deleted_at IS NULL", (d["cycle_id"], d["farm_id"])):
        vfail("cycle_id", "Cycle not found on this farm")
    rid = new_uuid()
    with transaction():
        execute("INSERT INTO farm_revenue (revenue_id, farm_id, cycle_id, revenue_source, description, quantity, unit_price, total_amount, transaction_date, payment_status, recorded_by) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", (rid, d["farm_id"], d.get("cycle_id"), d["revenue_source"], d.get("description"), d.get("quantity"), d.get("unit_price"),
                                                              d["total_amount"], d["transaction_date"], d.get("payment_status", "PAID"), g.current_user["user_id"]))
        log_audit("CREATE", "farm_revenue", rid, new=d, farm_id=d["farm_id"])
    return created(fetch_one(REV_SELECT + "WHERE r.revenue_id = %s", (rid,)), "Revenue recorded successfully")


@bp.get("/revenue")
@jwt_required
def list_revenue():
    """GET /api/v1/revenue?farm_id=&cycle_id=&source=&payment_status=&date_from=&date_to=&page=&per_page=&sort_by=transaction_date|total_amount|created_at (OWNER, ADMIN)"""
    marks, ids = in_clause(requested_farm_scope("revenue.view"))
    where, params = [f"r.farm_id IN ({marks})", "r.deleted_at IS NULL"], list(ids)
    if request.args.get("cycle_id"):
        where.append("r.cycle_id = %s"); params.append(validate_uuid_arg(request.args["cycle_id"], "cycle_id"))
    if request.args.get("source"):
        where.append("r.revenue_source = %s"); params.append(parse_enum_arg("source", ["CROP_SALE"] + REVENUE_SOURCES))
    if request.args.get("payment_status"):
        where.append("r.payment_status = %s"); params.append(parse_enum_arg("payment_status", ["PENDING", "PARTIAL", "PAID"]))
    if parse_date_arg("date_from"):
        where.append("r.transaction_date >= %s"); params.append(parse_date_arg("date_from"))
    if parse_date_arg("date_to"):
        where.append("r.transaction_date <= %s"); params.append(parse_date_arg("date_to"))
    items, meta = paginate(REV_SELECT + "WHERE " + " AND ".join(where), params, {"transaction_date": "r.transaction_date", "total_amount": "r.total_amount", "created_at": "r.created_at"},
                           "transaction_date", "r.revenue_id", default_dir="desc")
    meta["summary"] = {"total": fin.q2(fetch_one("SELECT COALESCE(SUM(r.total_amount),0) AS t FROM farm_revenue r WHERE " + " AND ".join(where), params)["t"])}
    return success(items, "Revenue retrieved", meta=meta)


# ====================================================================== financial summaries
def _scope():
    farm_ids = requested_farm_scope("finance.view_summary")
    if not farm_ids:
        raise BadRequest("No farm available for financial reporting")
    return farm_ids


@bp.get("/financial/summary")
@jwt_required
def financial_summary():
    """GET /api/v1/financial/summary?farm_id=&date_from=&date_to=|financial_year=2026&cycle_id=&crop_id=&block_id=&season_id=&allocate_overheads=true (OWNER, ADMIN)
    Period summary: revenue, direct (production) costs by category and source, overheads, GROSS profit (revenue - direct costs) and NET profit (gross - overheads), margins,
    cost/revenue per acre and per kg, and a monthly series for charts. With a cycle/crop/block/season filter overheads are excluded unless allocate_overheads=true."""
    farm_ids = _scope()
    d_from, d_to, fy = fin.resolve_period()
    cycles = fin.cycle_filter(farm_ids)
    data = fin.summary(farm_ids, d_from, d_to, cycles, request.args.get("allocate_overheads", "").lower() == "true")
    data["period"] = {"date_from": d_from, "date_to": d_to, "financial_year": fy}
    data["scope"] = {"farm_ids": farm_ids, "cycle_filter_applied": cycles is not None, "cycles_matched": None if cycles is None else len(cycles), "currency": "KES"}
    return success(data, "Financial summary retrieved")


@bp.get("/financial/crop-profitability")
@jwt_required
def crop_profitability():
    """GET /api/v1/financial/crop-profitability?farm_id=&date_from=&date_to=|financial_year=&season_id= (OWNER, ADMIN)
    Cycle-based profitability (cycles planted in the period/season) grouped by crop, plus every cycle: cost, revenue, gross profit and margin, cost per acre and per kg, yield per acre,
    actual vs expected yield. Gross profit only - overheads are period costs (see /financial/summary)."""
    farm_ids = _scope()
    d_from, d_to, fy = fin.resolve_period()
    season = validate_uuid_arg(request.args["season_id"], "season_id") if request.args.get("season_id") else None
    data = fin.crop_profitability(farm_ids, d_from, d_to, season)
    data["period"] = {"planting_from": d_from, "planting_to": d_to, "financial_year": fy, "season_id": season}
    return success(data, "Crop profitability retrieved")
