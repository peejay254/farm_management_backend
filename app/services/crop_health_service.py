"""Crop-health safety checks shared by treatments and harvests."""
from app.database.db_helpers import fetch_all, fetch_one


def phi_conflicts(cycle_id, harvest_date):
    """Chemical treatments of the cycle whose pre-harvest interval has NOT elapsed on `harvest_date` (treated on/before that date)."""
    return fetch_all("SELECT treatment_id, treatment_date, earliest_harvest_date, product_name, active_ingredient, pre_harvest_interval_days FROM crop_treatments "
                     "WHERE cycle_id = %s AND deleted_at IS NULL AND treatment_type = 'CHEMICAL' AND pre_harvest_interval_days IS NOT NULL "
                     "AND treatment_date <= %s AND earliest_harvest_date > %s ORDER BY earliest_harvest_date DESC", (cycle_id, harvest_date, harvest_date))


def phi_message(rows):
    r = rows[0]
    what = r["product_name"] or r["active_ingredient"] or "a chemical treatment"
    return (f"Pre-harvest interval not elapsed: {what} was applied on {r['treatment_date']} (interval {r['pre_harvest_interval_days']} days). "
            f"The earliest safe harvest date is {r['earliest_harvest_date']}")


def resistance_count(cycle_id, active_ingredient):
    """How many chemical treatments of this cycle used the same active ingredient (case-insensitive)."""
    if not active_ingredient:
        return 0
    return fetch_one("SELECT COUNT(*) AS n FROM crop_treatments WHERE cycle_id = %s AND deleted_at IS NULL AND treatment_type = 'CHEMICAL' AND LOWER(active_ingredient) = LOWER(%s)",
                     (cycle_id, active_ingredient))["n"]
