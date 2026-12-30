"""Scheduled alert generation (run from cron / a scheduler): flask --app run generate-alerts
Creates in-app notifications for low stock and expiring inputs, once per item per day. Later batches add weather and crop-health alerts here."""
from app.database.db_helpers import fetch_all, fetch_one
from app.services.notification_service import notify_farm_roles
from app.utils.formatting import fq


def _setting(key, default):
    row = fetch_one("SELECT setting_value FROM system_settings WHERE setting_key = %s", (key,))
    try:
        return int(row["setting_value"]) if row else default
    except ValueError:
        return default


def _already_sent(ntype, related_id):
    return fetch_one("SELECT 1 AS x FROM notifications WHERE notification_type = %s AND related_id = %s AND created_at >= NOW() - INTERVAL 1 DAY LIMIT 1", (ntype, related_id)) is not None


def generate_inventory_alerts():
    days = _setting("expiry_alert_days", 30)
    low = expiring = 0
    for it in fetch_all("SELECT i.item_id, i.farm_id, i.item_name, i.unit_of_measure, i.current_quantity, i.reorder_level FROM inventory_items i JOIN farms f ON f.farm_id = i.farm_id "
                        "WHERE i.deleted_at IS NULL AND i.status = 'ACTIVE' AND f.deleted_at IS NULL AND f.status = 'ACTIVE' AND i.reorder_level > 0 AND i.current_quantity <= i.reorder_level"):
        if not _already_sent("LOW_STOCK", it["item_id"]):
            notify_farm_roles(it["farm_id"], ["ADMIN", "OWNER"], "LOW_STOCK", f"Low stock: {it['item_name']}",
                              f"{it['item_name']}: {fq(it['current_quantity'])} {it['unit_of_measure']} left (reorder level {fq(it['reorder_level'])}).", "HIGH", "inventory_item", it["item_id"])
            low += 1
    for it in fetch_all("SELECT i.item_id, i.farm_id, i.item_name, i.expiry_date, DATEDIFF(i.expiry_date, CURDATE()) AS d FROM inventory_items i JOIN farms f ON f.farm_id = i.farm_id "
                        "WHERE i.deleted_at IS NULL AND i.status = 'ACTIVE' AND f.deleted_at IS NULL AND f.status = 'ACTIVE' AND i.current_quantity > 0 AND i.expiry_date IS NOT NULL "
                        "AND i.expiry_date <= DATE_ADD(CURDATE(), INTERVAL %s DAY)", (days,)):
        if not _already_sent("EXPIRING_INPUT", it["item_id"]):
            msg = f"{it['item_name']} expired on {it['expiry_date']}." if it["d"] < 0 else f"{it['item_name']} expires on {it['expiry_date']} ({it['d']} days)."
            notify_farm_roles(it["farm_id"], ["ADMIN", "OWNER"], "EXPIRING_INPUT", f"Expiring input: {it['item_name']}", msg, "HIGH" if it["d"] <= 7 else "NORMAL", "inventory_item", it["item_id"])
            expiring += 1
    return {"low_stock": low, "expiring": expiring}


def generate_task_alerts():
    from app.services.notification_service import notify_users
    n = 0
    for t in fetch_all("SELECT t.task_id, t.farm_id, t.title, t.assigned_to, t.due_date FROM tasks t JOIN farms f ON f.farm_id = t.farm_id WHERE t.deleted_at IS NULL "
                       "AND t.status IN ('PENDING','IN_PROGRESS') AND t.due_date < CURDATE() AND f.deleted_at IS NULL AND f.status = 'ACTIVE'"):
        if not _already_sent("TASK_OVERDUE", t["task_id"]):
            notify_users([t["assigned_to"]], t["farm_id"], "TASK_OVERDUE", f"Overdue task: {t['title']}"[:180], f"This task was due on {t['due_date']}.", "HIGH", "task", t["task_id"])
            n += 1
    return n


def generate_harvest_reminders():
    """Reminders 7, 3, 1 and 0 days before the expected harvest date of ACTIVE cycles."""
    n = 0
    for c in fetch_all("SELECT c.cycle_id, c.farm_id, c.cycle_name, c.expected_harvest_date, DATEDIFF(c.expected_harvest_date, CURDATE()) AS d FROM production_cycles c JOIN farms f ON f.farm_id = c.farm_id "
                       "WHERE c.deleted_at IS NULL AND c.cycle_status = 'ACTIVE' AND f.deleted_at IS NULL AND f.status = 'ACTIVE' AND DATEDIFF(c.expected_harvest_date, CURDATE()) IN (7, 3, 1, 0)"):
        if not _already_sent("HARVEST_REMINDER", c["cycle_id"]):
            when = "today" if c["d"] == 0 else f"in {c['d']} day(s)"
            notify_farm_roles(c["farm_id"], ["ADMIN", "AGRONOMIST", "OWNER"], "HARVEST_REMINDER", f"Harvest due {when}: {c['cycle_name']}"[:180],
                              f"{c['cycle_name']} is expected to be ready for harvest on {c['expected_harvest_date']}.", "NORMAL", "production_cycle", c["cycle_id"])
            n += 1
    return n


def generate_all_alerts():
    r = generate_inventory_alerts()
    r["overdue_tasks"] = generate_task_alerts()
    r["harvest_reminders"] = generate_harvest_reminders()
    return r
