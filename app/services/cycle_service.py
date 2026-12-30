"""Production-cycle helpers: calendar sync and summaries."""
from app.database.db_helpers import execute, fetch_one, new_uuid


def sync_cycle_events(cycle):
    """Keep the two auto-generated calendar events (planting, expected harvest) in step with the cycle."""
    for etype, title, date_col in (("PLANTING", "Planting", "planting_date"), ("EXPECTED_HARVEST", "Expected harvest", "expected_harvest_date")):
        d = cycle.get(date_col)
        row = fetch_one("SELECT event_id FROM calendar_events WHERE cycle_id = %s AND event_type = %s AND auto_generated = 1 AND deleted_at IS NULL", (cycle["cycle_id"], etype))
        label = f"{title}: {cycle.get('cycle_name') or ''}".strip()[:180]
        if d is None:
            if row:
                execute("UPDATE calendar_events SET deleted_at = NOW() WHERE event_id = %s", (row["event_id"],))
        elif row:
            execute("UPDATE calendar_events SET scheduled_date = %s, title = %s, block_id = %s WHERE event_id = %s", (d, label, cycle["block_id"], row["event_id"]))
        else:
            execute("INSERT INTO calendar_events (event_id, farm_id, block_id, cycle_id, event_type, title, scheduled_date, auto_generated, created_by) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,1,%s)", (new_uuid(), cycle["farm_id"], cycle["block_id"], cycle["cycle_id"], etype, label, d, cycle.get("created_by")))


def cycle_status_closes_events(cycle_id, status):
    """Cancelled/completed cycles: remaining auto events are closed."""
    st = "CANCELLED" if status == "CANCELLED" else "COMPLETED"
    execute("UPDATE calendar_events SET status = %s, completed_at = NOW() WHERE cycle_id = %s AND auto_generated = 1 AND status = 'SCHEDULED' AND deleted_at IS NULL", (st, cycle_id))
