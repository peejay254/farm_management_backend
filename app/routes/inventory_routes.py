"""Inventory: categories, suppliers, items, stock movements, alerts and summaries."""
from datetime import date, timedelta
from decimal import Decimal

from flask import Blueprint, g, request

from app.database.db_helpers import (execute, fetch_all, fetch_one, in_clause, like_pattern, new_uuid, paginate, soft_delete, transaction)
from app.middleware.authentication import jwt_required
from app.middleware.permissions import (farm_permissions, farm_scope, permission_required, require_entity_permission, require_farm_permission, requested_farm_scope)
from app.services import inventory_service as inv
from app.services.audit_service import log_audit
from app.utils.lookups import require_unit, vfail
from app.utils.responses import BadRequest, Conflict, Forbidden, NotFound, ValidationError, created, success
from app.utils.validators import get_json_body, parse_date_arg, parse_enum_arg, validate, validate_uuid_arg
from app.utils.formatting import fq
from app.utils.timeutil import today as nairobi_today

bp = Blueprint("inventory", __name__, url_prefix="/api/v1/inventory")
TX_TYPES = ["STOCK_IN", "STOCK_OUT", "ADJUSTMENT", "RETURN", "STOCK_TRANSFER"]
TX_PERMISSION = {"STOCK_IN": "inventory.stock_in", "STOCK_OUT": "inventory.issue", "RETURN": "inventory.issue", "STOCK_TRANSFER": "inventory.issue", "ADJUSTMENT": "inventory.adjust"}


def _setting_int(key, default):
    row = fetch_one("SELECT setting_value FROM system_settings WHERE setting_key = %s", (key,))
    try:
        return int(row["setting_value"]) if row else default
    except ValueError:
        return default


# ====================================================================== categories & suppliers
@bp.get("/categories")
@jwt_required
@permission_required("inventory.view")
def categories():
    """GET /api/v1/inventory/categories"""
    return success(fetch_all("SELECT c.category_id, c.category_name, c.description, c.is_consumable, e.category_name AS expense_category "
                             "FROM inventory_categories c LEFT JOIN expense_categories e ON e.category_id = c.expense_category_id ORDER BY c.category_name"), "Categories retrieved")


SUPPLIER_SCHEMA = {"farm_id": {"type": "uuid", "required": True}, "supplier_name": {"type": "str", "required": True, "max": 150}, "contact_person": {"type": "str", "max": 120},
                   "phone_number": {"type": "phone"}, "email": {"type": "email", "max": 190}, "physical_address": {"type": "str", "max": 255},
                   "county_id": {"type": "int", "min": 1, "max": 47}, "status": {"type": "enum", "choices": ["ACTIVE", "INACTIVE"]}}


def _supplier(sid):
    s = fetch_one("SELECT s.*, c.county_name AS county FROM suppliers s LEFT JOIN counties c ON c.county_id = s.county_id WHERE s.supplier_id = %s AND s.deleted_at IS NULL", (sid,))
    if not s:
        raise NotFound("Supplier not found")
    return s


@bp.post("/suppliers")
@jwt_required
def create_supplier():
    """POST /api/v1/inventory/suppliers (ADMIN) - suppliers are kept per farm."""
    data = validate(get_json_body(), SUPPLIER_SCHEMA)
    require_farm_permission(data["farm_id"], "suppliers.manage")
    if fetch_one("SELECT 1 AS x FROM suppliers WHERE farm_id = %s AND supplier_name = %s", (data["farm_id"], data["supplier_name"])):
        raise Conflict("A supplier with that name already exists on this farm")
    sid = new_uuid()
    with transaction():
        cols = ["supplier_id", "created_by"] + list(data)
        execute(f"INSERT INTO suppliers ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})", [sid, g.current_user["user_id"]] + [data[c] for c in data])
        log_audit("CREATE", "suppliers", sid, new={k: v for k, v in data.items()}, farm_id=data["farm_id"])
    return created(_supplier(sid), "Supplier created successfully")


@bp.get("/suppliers")
@jwt_required
def list_suppliers():
    """GET /api/v1/inventory/suppliers?farm_id=&status=&q="""
    marks, ids = in_clause(requested_farm_scope("inventory.view"))
    where, params = [f"s.farm_id IN ({marks})", "s.deleted_at IS NULL"], list(ids)
    if request.args.get("status"):
        where.append("s.status = %s"); params.append(parse_enum_arg("status", ["ACTIVE", "INACTIVE"]))
    if request.args.get("q"):
        like = like_pattern(request.args["q"][:100]); where.append("(s.supplier_name LIKE %s OR s.contact_person LIKE %s)"); params += [like, like]
    sql = ("SELECT s.supplier_id, s.farm_id, s.supplier_name, s.contact_person, s.phone_number, s.email, s.physical_address, s.county_id, c.county_name AS county, s.status, s.created_at "
           "FROM suppliers s LEFT JOIN counties c ON c.county_id = s.county_id WHERE " + " AND ".join(where))
    items, meta = paginate(sql, params, {"supplier_name": "s.supplier_name", "created_at": "s.created_at"}, "supplier_name", "s.supplier_id")
    return success(items, "Suppliers retrieved", meta=meta)


@bp.put("/suppliers/<supplier_id>")
@jwt_required
def update_supplier(supplier_id):
    """PUT /api/v1/inventory/suppliers/{id} (ADMIN)"""
    sid = validate_uuid_arg(supplier_id, "supplier_id")
    farm_id = require_entity_permission("supplier", sid, "suppliers.manage")
    data = validate(get_json_body(), {k: v for k, v in SUPPLIER_SCHEMA.items() if k != "farm_id"}, partial=True)
    if not data:
        raise BadRequest("Nothing to update")
    old = _supplier(sid)
    if "supplier_name" in data and fetch_one("SELECT 1 AS x FROM suppliers WHERE farm_id = %s AND supplier_name = %s AND supplier_id <> %s", (farm_id, data["supplier_name"], sid)):
        raise Conflict("A supplier with that name already exists on this farm")
    with transaction():
        execute("UPDATE suppliers SET " + ", ".join(f"{k} = %s" for k in data) + " WHERE supplier_id = %s", list(data.values()) + [sid])
        log_audit("UPDATE", "suppliers", sid, previous={k: old[k] for k in data}, new=data, farm_id=farm_id)
    return success(_supplier(sid), "Supplier updated")


@bp.delete("/suppliers/<supplier_id>")
@jwt_required
def delete_supplier(supplier_id):
    """DELETE /api/v1/inventory/suppliers/{id} (ADMIN) - soft delete; purchase history keeps pointing at the supplier."""
    sid = validate_uuid_arg(supplier_id, "supplier_id")
    farm_id = require_entity_permission("supplier", sid, "suppliers.manage")
    with transaction():
        soft_delete("suppliers", "supplier_id", sid, has_deleted_by=False)
        log_audit("DELETE", "suppliers", sid, farm_id=farm_id)
    return success(None, "Supplier deleted")


# ====================================================================== items
ITEM_SCHEMA = {
    "farm_id": {"type": "uuid", "required": True}, "category_id": {"type": "int", "required": True, "min": 1},
    "item_name": {"type": "str", "required": True, "max": 150}, "brand_name": {"type": "str", "max": 100},
    "product_description": {"type": "str", "max": 5000}, "unit_of_measure": {"type": "str", "required": True, "max": 20},
    "reorder_level": {"type": "decimal", "min": 0, "max": 100000000, "places": 3}, "storage_location": {"type": "str", "max": 120},
    "expiry_date": {"type": "date"}, "status": {"type": "enum", "choices": ["ACTIVE", "INACTIVE"]},
    "opening_quantity": {"type": "decimal", "min": 0, "max": 100000000, "places": 3}, "opening_unit_cost": {"type": "decimal", "min": 0, "max": 100000000, "places": 4},
}
ITEM_SELECT = ("SELECT i.item_id, i.farm_id, f.farm_name, i.category_id, c.category_name, i.item_name, i.brand_name, i.product_description, i.unit_of_measure, "
               "i.reorder_level, i.current_quantity, i.average_unit_cost, ROUND(i.current_quantity * i.average_unit_cost, 2) AS stock_value, "
               "(i.current_quantity <= i.reorder_level) AS is_low_stock, i.expiry_date, DATEDIFF(i.expiry_date, CURDATE()) AS days_to_expiry, "
               "i.storage_location, i.status, i.created_at, i.updated_at FROM inventory_items i JOIN farms f ON f.farm_id = i.farm_id "
               "JOIN inventory_categories c ON c.category_id = i.category_id ")


def _item(item_id):
    it = fetch_one(ITEM_SELECT + "WHERE i.item_id = %s AND i.deleted_at IS NULL", (item_id,))
    if not it:
        raise NotFound("Inventory item not found")
    it["is_low_stock"] = bool(it["is_low_stock"])
    return it


@bp.post("/items")
@jwt_required
def create_item():
    """POST /api/v1/inventory/items (ADMIN) - farm_id, category_id, item_name, unit_of_measure required.
    Optional opening_quantity + opening_unit_cost record an opening-balance STOCK_IN in the same transaction."""
    data = validate(get_json_body(), ITEM_SCHEMA)
    farm_id = data["farm_id"]
    require_farm_permission(farm_id, "inventory.manage_items")
    if not fetch_one("SELECT 1 AS x FROM inventory_categories WHERE category_id = %s", (data["category_id"],)):
        vfail("category_id", "Unknown category")
    data["unit_of_measure"] = require_unit(data["unit_of_measure"], "unit_of_measure")
    qty = data.pop("opening_quantity", None) or Decimal(0)
    cost = data.pop("opening_unit_cost", None)
    if qty > 0 and cost is None:
        vfail("opening_unit_cost", "Required when an opening quantity is given")
    brand = data.get("brand_name") or ""
    if fetch_one("SELECT 1 AS x FROM inventory_items WHERE farm_id = %s AND item_name = %s AND brand_name = %s", (farm_id, data["item_name"], brand)):
        raise Conflict("An item with that name and brand already exists on this farm")
    iid = new_uuid()
    with transaction():
        execute("INSERT INTO inventory_items (item_id, farm_id, category_id, item_name, brand_name, product_description, unit_of_measure, reorder_level, storage_location, "
                "expiry_date, status, created_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (iid, farm_id, data["category_id"], data["item_name"], brand, data.get("product_description"), data["unit_of_measure"], data.get("reorder_level", 0),
                 data.get("storage_location"), data.get("expiry_date"), data.get("status", "ACTIVE"), g.current_user["user_id"]))
        if qty > 0:
            inv.receive_stock(iid, farm_id, qty, cost, g.current_user["user_id"], reference_number="OPENING-" + iid[:8], remarks="Opening balance")
        log_audit("CREATE", "inventory_items", iid, new={**{k: v for k, v in data.items()}, "opening_quantity": qty}, farm_id=farm_id)
    return created(_item(iid), "Inventory item created successfully")


@bp.get("/items")
@jwt_required
def list_items():
    """GET /api/v1/inventory/items?farm_id=&category_id=&status=&low_stock=true&expiring_days=30&q=&sort_by=item_name|current_quantity|stock_value|expiry_date|category_name"""
    marks, ids = in_clause(requested_farm_scope("inventory.view"))
    where, params = [f"i.farm_id IN ({marks})", "i.deleted_at IS NULL"], list(ids)
    if request.args.get("category_id"):
        try:
            where.append("i.category_id = %s"); params.append(int(request.args["category_id"]))
        except ValueError:
            raise BadRequest("category_id must be an integer")
    if request.args.get("status"):
        where.append("i.status = %s"); params.append(parse_enum_arg("status", ["ACTIVE", "INACTIVE"]))
    if request.args.get("low_stock", "").lower() == "true":
        where.append("i.current_quantity <= i.reorder_level")
    if request.args.get("expiring_days"):
        try:
            where.append("i.expiry_date IS NOT NULL AND i.expiry_date <= DATE_ADD(CURDATE(), INTERVAL %s DAY) AND i.current_quantity > 0"); params.append(int(request.args["expiring_days"]))
        except ValueError:
            raise BadRequest("expiring_days must be an integer")
    if request.args.get("q"):
        like = like_pattern(request.args["q"][:100]); where.append("(i.item_name LIKE %s OR i.brand_name LIKE %s)"); params += [like, like]
    sql = ITEM_SELECT + "WHERE " + " AND ".join(where)
    items, meta = paginate(sql, params, {"item_name": "i.item_name", "current_quantity": "i.current_quantity", "stock_value": "stock_value", "expiry_date": "i.expiry_date",
                                         "category_name": "c.category_name", "created_at": "i.created_at"}, "item_name", "i.item_id")
    for it in items:
        it["is_low_stock"] = bool(it["is_low_stock"])
    return success(items, "Inventory items retrieved", meta=meta)


@bp.get("/lookup")
@jwt_required
def lookup_items():
    """GET /api/v1/inventory/lookup?farm_id=&q=&category_id=&page=&per_page=
    A deliberately small, READ-ONLY item picker for people who record work but do not manage stock (AGRONOMIST): choose which input was used on a production record.
    Allowed on farms where the caller holds inventory.view OR production.create. Returns only ACTIVE items and only what a picker needs
    (name, brand, unit, category, quantity in store): never costs, stock value, suppliers or movements. Approval still posts the stock-out."""
    allowed = sorted(set(farm_scope("inventory.view")) | set(farm_scope("production.create")))
    if not allowed:
        raise Forbidden("Your role does not have access to this resource")
    if request.args.get("farm_id"):
        wanted = validate_uuid_arg(request.args["farm_id"], "farm_id")
        if wanted not in allowed:
            raise Forbidden("You do not have access to this farm")
        allowed = [wanted]
    marks, ids = in_clause(allowed)
    where, params = [f"i.farm_id IN ({marks})", "i.deleted_at IS NULL", "i.status = 'ACTIVE'"], list(ids)
    if request.args.get("category_id"):
        try:
            where.append("i.category_id = %s"); params.append(int(request.args["category_id"]))
        except ValueError:
            raise BadRequest("category_id must be an integer")
    if request.args.get("q"):
        like = like_pattern(request.args["q"][:100]); where.append("(i.item_name LIKE %s OR i.brand_name LIKE %s)"); params += [like, like]
    sql = ("SELECT i.item_id, i.farm_id, i.item_name, i.brand_name, i.unit_of_measure, c.category_name, i.current_quantity, (i.current_quantity <= i.reorder_level) AS is_low_stock "
           "FROM inventory_items i JOIN inventory_categories c ON c.category_id = i.category_id WHERE " + " AND ".join(where))
    items, meta = paginate(sql, params, {"item_name": "i.item_name", "category_name": "c.category_name"}, "item_name", "i.item_id")
    for it in items:
        it["is_low_stock"] = bool(it["is_low_stock"])
    return success(items, "Inventory items retrieved", meta=meta)


@bp.get("/items/<item_id>")
@jwt_required
def get_item(item_id):
    """GET /api/v1/inventory/items/{item_id} -> item with its 10 most recent movements"""
    iid = validate_uuid_arg(item_id, "item_id")
    require_entity_permission("inventory_item", iid, "inventory.view")
    it = _item(iid)
    it["recent_transactions"] = _tx_rows("t.item_id = %s", [iid], limit=10)
    return success(it, "Inventory item retrieved")


@bp.put("/items/<item_id>")
@jwt_required
def update_item(item_id):
    """PUT /api/v1/inventory/items/{item_id} (ADMIN) - descriptive fields, category, reorder level, status. Quantity and cost change only through transactions.
    The unit cannot change once the item has movements."""
    iid = validate_uuid_arg(item_id, "item_id")
    farm_id = require_entity_permission("inventory_item", iid, "inventory.manage_items")
    schema = {k: v for k, v in ITEM_SCHEMA.items() if k not in ("farm_id", "opening_quantity", "opening_unit_cost")}
    data = validate(get_json_body(), schema, partial=True)
    if not data:
        raise BadRequest("Nothing to update")
    with transaction():
        old = fetch_one("SELECT * FROM inventory_items WHERE item_id = %s AND deleted_at IS NULL FOR UPDATE", (iid,))
        if "category_id" in data and not fetch_one("SELECT 1 AS x FROM inventory_categories WHERE category_id = %s", (data["category_id"],)):
            vfail("category_id", "Unknown category")
        if "unit_of_measure" in data:
            data["unit_of_measure"] = require_unit(data["unit_of_measure"], "unit_of_measure")
            if data["unit_of_measure"] != old["unit_of_measure"] and fetch_one("SELECT 1 AS x FROM inventory_transactions WHERE item_id = %s LIMIT 1", (iid,)):
                raise Conflict("The unit cannot be changed after the item has stock movements")
        if ("item_name" in data or "brand_name" in data):
            name, brand = data.get("item_name", old["item_name"]), (data.get("brand_name") if "brand_name" in data else old["brand_name"]) or ""
            data["brand_name"] = brand
            if fetch_one("SELECT 1 AS x FROM inventory_items WHERE farm_id = %s AND item_name = %s AND brand_name = %s AND item_id <> %s", (farm_id, name, brand, iid)):
                raise Conflict("An item with that name and brand already exists on this farm")
        execute("UPDATE inventory_items SET " + ", ".join(f"{k} = %s" for k in data) + " WHERE item_id = %s", list(data.values()) + [iid])
        log_audit("UPDATE", "inventory_items", iid, previous={k: old[k] for k in data}, new=data, farm_id=farm_id)
    return success(_item(iid), "Inventory item updated")


@bp.delete("/items/<item_id>")
@jwt_required
def delete_item(item_id):
    """DELETE /api/v1/inventory/items/{item_id} (ADMIN) - soft delete; refused while stock remains (adjust or use it first). History is kept."""
    iid = validate_uuid_arg(item_id, "item_id")
    farm_id = require_entity_permission("inventory_item", iid, "inventory.manage_items")
    with transaction():
        old = fetch_one("SELECT current_quantity FROM inventory_items WHERE item_id = %s AND deleted_at IS NULL FOR UPDATE", (iid,))
        if old["current_quantity"] > 0:
            raise Conflict("The item still has stock on hand. Use it up or write it off with an authorised adjustment first")
        if fetch_one("SELECT 1 AS x FROM production_record_inputs i JOIN production_records p ON p.record_id = i.record_id WHERE i.inventory_item_id = %s "
                     "AND p.deleted_at IS NULL AND p.approval_status IN ('DRAFT','SUBMITTED') LIMIT 1", (iid,)):
            raise Conflict("Draft or submitted production records still use this item")
        soft_delete("inventory_items", "item_id", iid, has_deleted_by=False)
        log_audit("DELETE", "inventory_items", iid, farm_id=farm_id)
    return success(None, "Inventory item deleted. Its history is preserved")


# ====================================================================== transactions
def _tx_rows(where, params, limit=None):
    sql = ("SELECT t.transaction_id, t.farm_id, t.item_id, i.item_name, i.unit_of_measure AS unit, t.transaction_type, t.quantity, t.quantity_delta, t.unit_cost, t.total_cost, "
           "t.balance_after, t.supplier_id, s.supplier_name, t.reference_number, t.transaction_date, t.expiry_date, t.cycle_id, t.production_record_id, t.destination_farm_id, "
           "t.linked_transaction_id, t.adjustment_reason, t.approved_by, t.recorded_by, u.full_name AS recorded_by_name, t.remarks, t.created_at "
           "FROM inventory_transactions t JOIN inventory_items i ON i.item_id = t.item_id JOIN users u ON u.user_id = t.recorded_by "
           "LEFT JOIN suppliers s ON s.supplier_id = t.supplier_id WHERE " + where + " ORDER BY t.transaction_date DESC, t.created_at DESC, t.quantity_delta ASC")
    if limit:
        return fetch_all(sql + " LIMIT %s", list(params) + [limit])
    return fetch_all(sql, params)


TX_SCHEMA = {
    "farm_id": {"type": "uuid", "required": True}, "item_id": {"type": "uuid", "required": True},
    "transaction_type": {"type": "enum", "required": True, "choices": TX_TYPES},
    "quantity": {"type": "decimal", "required": True, "gt": 0, "max": 100000000, "places": 3},
    "unit_cost": {"type": "decimal", "min": 0, "max": 100000000, "places": 4},
    "supplier_id": {"type": "uuid"}, "reference_number": {"type": "str", "max": 60}, "transaction_date": {"type": "date"}, "expiry_date": {"type": "date"},
    "cycle_id": {"type": "uuid"}, "direction": {"type": "enum", "choices": ["INCREASE", "DECREASE"]}, "reason": {"type": "str", "max": 255},
    "destination_farm_id": {"type": "uuid"}, "destination_item_id": {"type": "uuid"}, "linked_transaction_id": {"type": "uuid"}, "remarks": {"type": "str", "max": 2000},
}


@bp.post("/transactions")
@jwt_required
def create_transaction():
    """POST /api/v1/inventory/transactions
    STOCK_IN  (ADMIN)  purchase / stock received: unit_cost required; supplier_id, reference_number, expiry_date optional.
    STOCK_OUT (ADMIN)  manual issue: remarks (purpose) required; cycle_id optional for traceability. Costs reach a cycle through approved production records.
    RETURN    (ADMIN)  unused stock back to the store: linked_transaction_id of the STOCK_OUT; returned at the original cost; cannot exceed what was issued.
    ADJUSTMENT(inventory.adjust, OWNER by default)  direction INCREASE|DECREASE + reason. The only way to correct stock; never allows a negative balance.
    STOCK_TRANSFER (ADMIN on both farms)  destination_farm_id (+ optional destination_item_id; otherwise a matching item is found or created).
    Every movement runs in one database transaction with the item row locked."""
    d = validate(get_json_body(), TX_SCHEMA)
    farm_id, tt, qty, me = d["farm_id"], d["transaction_type"], d["quantity"], g.current_user["user_id"]
    require_farm_permission(farm_id, TX_PERMISSION[tt])
    tdate = d.get("transaction_date") or nairobi_today()
    if tdate > nairobi_today():
        vfail("transaction_date", "Cannot be in the future")
    if d.get("supplier_id") and not fetch_one("SELECT 1 AS x FROM suppliers WHERE supplier_id = %s AND farm_id = %s AND deleted_at IS NULL", (d["supplier_id"], farm_id)):
        vfail("supplier_id", "Supplier not found on this farm")
    if d.get("cycle_id") and not fetch_one("SELECT 1 AS x FROM production_cycles WHERE cycle_id = %s AND farm_id = %s AND deleted_at IS NULL", (d["cycle_id"], farm_id)):
        vfail("cycle_id", "Cycle not found on this farm")
    common = {"reference_number": d.get("reference_number"), "transaction_date": tdate, "remarks": d.get("remarks")}
    with transaction():
        if tt == "STOCK_IN":
            if d.get("unit_cost") is None:
                vfail("unit_cost", "Required for stock received")
            if d.get("expiry_date") and d["expiry_date"] < tdate:
                vfail("expiry_date", "Cannot be before the transaction date")
            before = inv.lock_item(d["item_id"], farm_id)
            res = inv.receive_stock(d["item_id"], farm_id, qty, d["unit_cost"], me, supplier_id=d.get("supplier_id"), expiry_date=d.get("expiry_date"), **common)
            inv.update_expiry_after_receipt(d["item_id"], d.get("expiry_date"), before["current_quantity"], before["expiry_date"])
        elif tt == "STOCK_OUT":
            if not d.get("remarks"):
                vfail("remarks", "State the purpose of the issue (e.g. 'Issued to Block B1 team')")
            res = inv.issue_stock(d["item_id"], farm_id, qty, me, cycle_id=d.get("cycle_id"), **common)
        elif tt == "RETURN":
            if not d.get("linked_transaction_id"):
                vfail("linked_transaction_id", "Required: the STOCK_OUT being returned")
            orig = fetch_one("SELECT * FROM inventory_transactions WHERE transaction_id = %s AND farm_id = %s AND item_id = %s AND transaction_type = 'STOCK_OUT' FOR UPDATE",
                             (d["linked_transaction_id"], farm_id, d["item_id"]))
            if not orig:
                vfail("linked_transaction_id", "No such STOCK_OUT for this item on this farm")
            back = fetch_one("SELECT COALESCE(SUM(quantity),0) AS q FROM inventory_transactions WHERE linked_transaction_id = %s AND transaction_type = 'RETURN'", (orig["transaction_id"],))["q"]
            if qty > orig["quantity"] - back:
                vfail("quantity", f"Only {fq(orig['quantity'] - back)} of the {fq(orig['quantity'])} issued can still be returned")
            res = inv.receive_stock(d["item_id"], farm_id, qty, orig["unit_cost"], me, tx_type="RETURN", linked_transaction_id=orig["transaction_id"], cycle_id=orig["cycle_id"], **common)
        elif tt == "ADJUSTMENT":
            if not d.get("direction") or not d.get("reason"):
                raise ValidationError("Validation failed", [{"field": "direction", "message": "direction (INCREASE|DECREASE) and reason are required for adjustments"}])
            res = inv.adjust_stock(d["item_id"], farm_id, qty, d["direction"], me, d["reason"], me, **common)
        else:                                                                       # STOCK_TRANSFER
            dest_farm = d.get("destination_farm_id")
            if not dest_farm or dest_farm == farm_id:
                vfail("destination_farm_id", "Required and must differ from the source farm")
            require_farm_permission(dest_farm, "inventory.stock_in")
            src = inv.lock_item(d["item_id"], farm_id)
            dest_item = d.get("destination_item_id")
            if dest_item:
                if not fetch_one("SELECT 1 AS x FROM inventory_items WHERE item_id = %s AND farm_id = %s AND unit_of_measure = %s AND deleted_at IS NULL", (dest_item, dest_farm, src["unit_of_measure"])):
                    vfail("destination_item_id", "Item not found on the destination farm or its unit differs")
            else:
                row = fetch_one("SELECT item_id FROM inventory_items WHERE farm_id = %s AND item_name = %s AND brand_name = %s AND unit_of_measure = %s AND deleted_at IS NULL",
                                (dest_farm, src["item_name"], src["brand_name"], src["unit_of_measure"]))
                dest_item = row["item_id"] if row else new_uuid()
                if not row:
                    execute("INSERT INTO inventory_items (item_id, farm_id, category_id, item_name, brand_name, product_description, unit_of_measure, storage_location, created_by) "
                            "VALUES (%s,%s,%s,%s,%s,%s,%s,NULL,%s)", (dest_item, dest_farm, src["category_id"], src["item_name"], src["brand_name"], src["product_description"], src["unit_of_measure"], me))
            res = inv.issue_stock(d["item_id"], farm_id, qty, me, tx_type="STOCK_TRANSFER", destination_farm_id=dest_farm, **common)
            dest = inv.receive_stock(dest_item, dest_farm, qty, res["unit_cost"], me, tx_type="STOCK_IN", linked_transaction_id=res["transaction_id"],
                                     reference_number=f"TRF-{res['transaction_id']}", transaction_date=tdate, remarks=f"Transfer in from farm {farm_id}")
            res["destination_transaction_id"], res["destination_item_id"] = dest["transaction_id"], dest_item
        log_audit("STOCK_ADJUSTMENT" if tt == "ADJUSTMENT" else "CREATE", "inventory_transactions", res["transaction_id"],
                  new={"type": tt, "item_id": d["item_id"], "quantity": str(qty), "balance_after": str(res["balance_after"]), "reason": d.get("reason"), "direction": d.get("direction")}, farm_id=farm_id)
    tx = _tx_rows("t.transaction_id = %s", [res["transaction_id"]])[0]
    tx["item"] = _item(d["item_id"])
    if "destination_transaction_id" in res:
        tx["destination_transaction_id"], tx["destination_item_id"] = res["destination_transaction_id"], res["destination_item_id"]
    return created(tx, f"{tt.replace('_', ' ').title()} recorded")


@bp.get("/transactions")
@jwt_required
def list_transactions():
    """GET /api/v1/inventory/transactions?farm_id=&item_id=&type=&supplier_id=&cycle_id=&date_from=&date_to=&q=&page=&per_page=&sort_by=transaction_date|created_at|quantity|transaction_type"""
    marks, ids = in_clause(requested_farm_scope("inventory.view"))
    where, params = [f"t.farm_id IN ({marks})"], list(ids)
    for arg, col in (("item_id", "t.item_id"), ("supplier_id", "t.supplier_id"), ("cycle_id", "t.cycle_id")):
        if request.args.get(arg):
            where.append(f"{col} = %s"); params.append(validate_uuid_arg(request.args[arg], arg))
    if request.args.get("type"):
        where.append("t.transaction_type = %s"); params.append(parse_enum_arg("type", TX_TYPES))
    if parse_date_arg("date_from"):
        where.append("t.transaction_date >= %s"); params.append(parse_date_arg("date_from"))
    if parse_date_arg("date_to"):
        where.append("t.transaction_date <= %s"); params.append(parse_date_arg("date_to"))
    if request.args.get("q"):
        where.append("t.reference_number LIKE %s"); params.append(like_pattern(request.args["q"][:60]))
    sql = ("SELECT t.transaction_id, t.farm_id, t.item_id, i.item_name, i.unit_of_measure AS unit, t.transaction_type, t.quantity, t.quantity_delta, t.unit_cost, t.total_cost, "
           "t.balance_after, t.supplier_id, s.supplier_name, t.reference_number, t.transaction_date, t.expiry_date, t.cycle_id, t.production_record_id, t.adjustment_reason, "
           "t.recorded_by, u.full_name AS recorded_by_name, t.remarks, t.created_at FROM inventory_transactions t JOIN inventory_items i ON i.item_id = t.item_id "
           "JOIN users u ON u.user_id = t.recorded_by LEFT JOIN suppliers s ON s.supplier_id = t.supplier_id WHERE " + " AND ".join(where))
    items, meta = paginate(sql, params, {"transaction_date": "t.transaction_date", "created_at": "t.created_at", "quantity": "t.quantity", "transaction_type": "t.transaction_type"},
                           "transaction_date", "t.created_at DESC, t.transaction_id", default_dir="desc")
    return success(items, "Inventory transactions retrieved", meta=meta)


@bp.get("/items/<item_id>/history")
@jwt_required
def item_history(item_id):
    """GET /api/v1/inventory/items/{item_id}/history -> the item plus its full ledger with running balance (newest first)"""
    iid = validate_uuid_arg(item_id, "item_id")
    require_entity_permission("inventory_item", iid, "inventory.view")
    sql = ("SELECT t.transaction_id, t.transaction_type, t.quantity, t.quantity_delta, t.unit_cost, t.total_cost, t.balance_after, t.transaction_date, t.reference_number, "
           "s.supplier_name, t.cycle_id, t.production_record_id, t.adjustment_reason, t.recorded_by, u.full_name AS recorded_by_name, t.remarks, t.created_at "
           "FROM inventory_transactions t JOIN users u ON u.user_id = t.recorded_by LEFT JOIN suppliers s ON s.supplier_id = t.supplier_id WHERE t.item_id = %s")
    rows, meta = paginate(sql, [iid], {"transaction_date": "t.transaction_date", "created_at": "t.created_at"}, "created_at", "t.transaction_id", default_dir="desc")
    meta["item"] = _item(iid)
    return success(rows, "Item history retrieved", meta=meta)


# ====================================================================== alerts & summary
@bp.get("/low-stock")
@jwt_required
def low_stock():
    """GET /api/v1/inventory/low-stock?farm_id= -> active items at or below their reorder level (items with no stock count as low)"""
    marks, ids = in_clause(requested_farm_scope("inventory.view"))
    rows = fetch_all(ITEM_SELECT + f"WHERE i.farm_id IN ({marks}) AND i.deleted_at IS NULL AND i.status = 'ACTIVE' AND i.current_quantity <= i.reorder_level "
                     "ORDER BY (i.current_quantity / NULLIF(i.reorder_level, 0)) ASC, i.item_name", ids)
    for r in rows:
        r["is_low_stock"] = True
        r["shortfall"] = r["reorder_level"] - r["current_quantity"]
    return success(rows, "Low-stock items retrieved", meta={"total": len(rows)})


@bp.get("/expiring")
@jwt_required
def expiring():
    """GET /api/v1/inventory/expiring?days=30&farm_id= -> items with stock expiring within `days` (default: system setting expiry_alert_days); `expired` = already past"""
    try:
        days = int(request.args["days"]) if request.args.get("days") else _setting_int("expiry_alert_days", 30)
    except ValueError:
        raise BadRequest("days must be an integer")
    if not 0 <= days <= 3650:
        raise BadRequest("days must be between 0 and 3650")
    marks, ids = in_clause(requested_farm_scope("inventory.view"))
    rows = fetch_all(ITEM_SELECT + f"WHERE i.farm_id IN ({marks}) AND i.deleted_at IS NULL AND i.status = 'ACTIVE' AND i.current_quantity > 0 AND i.expiry_date IS NOT NULL "
                     "AND i.expiry_date <= DATE_ADD(CURDATE(), INTERVAL %s DAY) ORDER BY i.expiry_date, i.item_name", list(ids) + [days])
    for r in rows:
        r["is_low_stock"] = bool(r["is_low_stock"])
        r["expired"] = r["days_to_expiry"] < 0
    return success(rows, "Expiring items retrieved", meta={"total": len(rows), "within_days": days, "already_expired": sum(1 for r in rows if r["expired"])})


@bp.get("/stock-summary")
@jwt_required
def stock_summary():
    """GET /api/v1/inventory/stock-summary?farm_id= -> totals, stock value, low-stock and expiring counts, plus value by category (chart-ready)"""
    marks, ids = in_clause(requested_farm_scope("inventory.view"))
    days = _setting_int("expiry_alert_days", 30)
    base = f"i.farm_id IN ({marks}) AND i.deleted_at IS NULL AND i.status = 'ACTIVE'"
    t = fetch_one("SELECT COUNT(*) AS total_items, COALESCE(SUM(i.current_quantity * i.average_unit_cost), 0) AS total_value, COALESCE(SUM(i.current_quantity <= i.reorder_level), 0) AS low_stock_items, "
                  "COALESCE(SUM(i.expiry_date IS NOT NULL AND i.current_quantity > 0 AND i.expiry_date <= DATE_ADD(CURDATE(), INTERVAL %s DAY)), 0) AS expiring_items, "
                  "COALESCE(SUM(i.current_quantity = 0), 0) AS out_of_stock_items FROM inventory_items i WHERE " + base, [days] + list(ids))
    cats = fetch_all("SELECT c.category_id, c.category_name, COUNT(*) AS items, ROUND(COALESCE(SUM(i.current_quantity * i.average_unit_cost), 0), 2) AS stock_value "
                     "FROM inventory_items i JOIN inventory_categories c ON c.category_id = i.category_id WHERE " + base + " GROUP BY c.category_id, c.category_name ORDER BY stock_value DESC", ids)
    farms = fetch_all("SELECT f.farm_id, f.farm_name, COUNT(*) AS items, ROUND(COALESCE(SUM(i.current_quantity * i.average_unit_cost), 0), 2) AS stock_value "
                      "FROM inventory_items i JOIN farms f ON f.farm_id = i.farm_id WHERE " + base + " GROUP BY f.farm_id, f.farm_name ORDER BY f.farm_name", ids)
    return success({"total_items": t["total_items"], "total_value": round(t["total_value"], 2), "low_stock_items": int(t["low_stock_items"]), "out_of_stock_items": int(t["out_of_stock_items"]),
                    "expiring_items": int(t["expiring_items"]), "expiry_alert_days": days, "by_category": cats, "by_farm": farms}, "Stock summary retrieved")
