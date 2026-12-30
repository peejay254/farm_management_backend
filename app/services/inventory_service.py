"""Inventory movements. The ONLY code that changes inventory_items.current_quantity / average_unit_cost.

Every movement runs inside the caller's database transaction, locks the item row (SELECT ... FOR UPDATE), writes an immutable
ledger row in inventory_transactions and updates the cached balance, so ledger and balance can never disagree
(view v_inventory_reconciliation must always be empty). Costing method: weighted average.
"""
from decimal import Decimal, ROUND_HALF_UP

from flask import g

from app.database.db_helpers import execute, fetch_one, new_uuid
from app.utils.responses import Conflict, NotFound, ValidationError
from app.utils.formatting import fq

Q3, Q4 = Decimal("0.001"), Decimal("0.0001")


def lock_item(item_id, farm_id):
    item = fetch_one("SELECT * FROM inventory_items WHERE item_id = %s AND farm_id = %s AND deleted_at IS NULL FOR UPDATE", (item_id, farm_id))
    if not item:
        raise NotFound("Inventory item not found on this farm")
    return item


def _record(item, farm_id, tx_type, qty, delta, unit_cost, balance_after, user_id, **extra):
    tid = new_uuid()
    execute(
        "INSERT INTO inventory_transactions (transaction_id, farm_id, item_id, transaction_type, quantity, quantity_delta, unit_cost, balance_after, "
        "supplier_id, reference_number, transaction_date, expiry_date, cycle_id, production_record_id, destination_farm_id, linked_transaction_id, "
        "adjustment_reason, approved_by, recorded_by, remarks) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,COALESCE(%s, CURDATE()),%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (tid, farm_id, item["item_id"], tx_type, qty, delta, unit_cost, balance_after, extra.get("supplier_id"), extra.get("reference_number"),
         extra.get("transaction_date"), extra.get("expiry_date"), extra.get("cycle_id"), extra.get("production_record_id"), extra.get("destination_farm_id"),
         extra.get("linked_transaction_id"), extra.get("adjustment_reason"), extra.get("approved_by"), user_id, extra.get("remarks")))
    return tid


def issue_stock(item_id, farm_id, qty, user_id, tx_type="STOCK_OUT", **extra):
    """Remove stock at the current weighted-average cost. Raises 422 if it would make the balance negative."""
    qty = Decimal(qty).quantize(Q3)
    item = lock_item(item_id, farm_id)
    if item["status"] != "ACTIVE":
        raise Conflict(f"Inventory item '{item['item_name']}' is inactive")
    if qty > item["current_quantity"]:
        raise ValidationError(f"Insufficient stock for {item['item_name']}: available {fq(item['current_quantity'])} {item['unit_of_measure']}, requested {fq(qty)}",
                              [{"field": "quantity", "message": "Would make the stock balance negative"}])
    new_balance = item["current_quantity"] - qty
    execute("UPDATE inventory_items SET current_quantity = %s WHERE item_id = %s", (new_balance, item_id))
    unit_cost = item["average_unit_cost"]
    tid = _record(item, farm_id, tx_type, qty, -qty, unit_cost, new_balance, user_id, **extra)
    _low_stock_alert(item, new_balance)
    return {"transaction_id": tid, "unit_cost": unit_cost, "balance_after": new_balance, "item_name": item["item_name"]}


def receive_stock(item_id, farm_id, qty, unit_cost, user_id, tx_type="STOCK_IN", **extra):
    """Add stock (purchase, or a return of previously issued stock) and re-compute the weighted-average cost."""
    qty, unit_cost = Decimal(qty).quantize(Q3), Decimal(unit_cost).quantize(Q4)
    item = lock_item(item_id, farm_id)
    new_balance = item["current_quantity"] + qty
    new_avg = ((item["current_quantity"] * item["average_unit_cost"] + qty * unit_cost) / new_balance).quantize(Q4, rounding=ROUND_HALF_UP)
    execute("UPDATE inventory_items SET current_quantity = %s, average_unit_cost = %s WHERE item_id = %s", (new_balance, new_avg, item_id))
    tid = _record(item, farm_id, tx_type, qty, qty, unit_cost, new_balance, user_id, **extra)
    return {"transaction_id": tid, "unit_cost": unit_cost, "balance_after": new_balance, "average_unit_cost": new_avg, "item_name": item["item_name"]}


def _low_stock_alert(item, new_balance):
    """Notify admins/owner the moment stock crosses down through the reorder level (not on every later issue)."""
    reorder = item["reorder_level"]
    if reorder and reorder > 0 and item["current_quantity"] > reorder >= new_balance:
        from app.services.notification_service import notify_farm_roles
        notify_farm_roles(item["farm_id"], ["ADMIN", "OWNER"], "LOW_STOCK", f"Low stock: {item['item_name']}",
                          f"{item['item_name']} is down to {fq(new_balance)} {item['unit_of_measure']} (reorder level {fq(reorder)}).",
                          "HIGH", "inventory_item", item["item_id"])


def adjust_stock(item_id, farm_id, qty, direction, user_id, reason, approved_by, **extra):
    """Authorised correction (stock-take difference, damage, expiry write-off). direction INCREASE | DECREASE.
    Cost is the current weighted average, so the average does not move. DECREASE cannot make the balance negative."""
    qty = Decimal(qty).quantize(Q3)
    item = lock_item(item_id, farm_id)
    delta = qty if direction == "INCREASE" else -qty
    new_balance = item["current_quantity"] + delta
    if new_balance < 0:
        raise ValidationError(f"Insufficient stock for {item['item_name']}: available {fq(item['current_quantity'])} {item['unit_of_measure']}, decrease requested {fq(qty)}",
                              [{"field": "quantity", "message": "Would make the stock balance negative"}])
    execute("UPDATE inventory_items SET current_quantity = %s WHERE item_id = %s", (new_balance, item_id))
    tid = _record(item, farm_id, "ADJUSTMENT", qty, delta, item["average_unit_cost"], new_balance, user_id, adjustment_reason=reason, approved_by=approved_by, **extra)
    if delta < 0:
        _low_stock_alert(item, new_balance)
    return {"transaction_id": tid, "unit_cost": item["average_unit_cost"], "balance_after": new_balance, "item_name": item["item_name"]}


def update_expiry_after_receipt(item_id, new_batch_expiry, prev_qty, prev_expiry):
    """Item-level expiry = earliest expiry of stock on hand: a new batch replaces the date only when the shelf was empty,
    had no date, or the new batch expires sooner. (Exact per-batch tracking would need an inventory_batches table.)"""
    if new_batch_expiry is None:
        return
    if prev_qty <= 0 or prev_expiry is None or new_batch_expiry < prev_expiry:
        execute("UPDATE inventory_items SET expiry_date = %s WHERE item_id = %s", (new_batch_expiry, item_id))
