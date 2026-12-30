"""Financial calculations. Everything is derived from the reporting views (see docs/ACCOUNTING_MODEL.md):
  direct costs  = v_cycle_cost_lines   (approved production records incl. inputs consumed, harvest labour, direct expenses)
  overheads     = v_farm_overheads     (farm_expenses of type OVERHEAD)
  revenue       = farm_revenue         (one row per sale + other income)
  GROSS profit  = revenue - direct costs;   NET profit = gross profit - overheads
"""
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from flask import request

from app.database.db_helpers import fetch_all, fetch_one, in_clause
from app.utils.responses import BadRequest
from app.utils.validators import parse_date_arg, validate_uuid_arg

ZERO = Decimal(0)
C2 = Decimal("0.01")


def q2(v):
    return (Decimal(v or 0)).quantize(C2, rounding=ROUND_HALF_UP)


def pct(part, whole):
    whole = Decimal(whole or 0)
    return None if whole == 0 else (Decimal(part or 0) * 100 / whole).quantize(C2, rounding=ROUND_HALF_UP)


def ratio(a, b):
    b = Decimal(b or 0)
    return None if b == 0 else (Decimal(a or 0) / b).quantize(C2, rounding=ROUND_HALF_UP)


# ------------------------------------------------------------------ request helpers
def financial_year_range(fy):
    row = fetch_one("SELECT setting_value FROM system_settings WHERE setting_key = 'financial_year_start_month'")
    m = int(row["setting_value"]) if row else 7
    start = date(fy, m, 1)
    end = date(fy + 1, m, 1) - timedelta(days=1)
    return start, end, f"FY{fy}/{str(fy + 1)[-2:]}" if m != 1 else f"FY{fy}"


def resolve_period():
    """?date_from & ?date_to  or  ?financial_year=2026 (Kenyan FY: July 2026 - June 2027, configurable)."""
    d_from, d_to = parse_date_arg("date_from"), parse_date_arg("date_to")
    fy = request.args.get("financial_year")
    label = None
    if fy:
        if d_from or d_to:
            raise BadRequest("Use either financial_year or date_from/date_to, not both")
        try:
            d_from, d_to, label = financial_year_range(int(fy))
        except ValueError:
            raise BadRequest("financial_year must be a year such as 2026")
    if d_from and d_to and d_to < d_from:
        raise BadRequest("date_to cannot be before date_from")
    return d_from, d_to, label


def cycle_filter(farm_ids):
    """Optional cycle-level filters (cycle_id, crop_id, block_id, season_id) -> list of cycle ids, or None when no filter is given."""
    conds, params = [], []
    for arg in ("cycle_id", "block_id", "season_id"):
        if request.args.get(arg):
            conds.append(f"c.{arg} = %s"); params.append(validate_uuid_arg(request.args[arg], arg))
    if request.args.get("crop_id"):
        try:
            conds.append("c.crop_id = %s"); params.append(int(request.args["crop_id"]))
        except ValueError:
            raise BadRequest("crop_id must be an integer")
    if not conds:
        return None
    marks, ids = in_clause(farm_ids)
    rows = fetch_all(f"SELECT c.cycle_id FROM production_cycles c WHERE c.farm_id IN ({marks}) AND c.deleted_at IS NULL AND " + " AND ".join(conds), list(ids) + params)
    return [r["cycle_id"] for r in rows]


def _dates(col, d_from, d_to):
    sql, params = "", []
    if d_from:
        sql += f" AND {col} >= %s"; params.append(d_from)
    if d_to:
        sql += f" AND {col} <= %s"; params.append(d_to)
    return sql, params


def _names():
    return {r["category_code"]: r["category_name"] for r in fetch_all("SELECT category_code, category_name FROM expense_categories")}


def _breakdown(rows, key, total):
    names = _names()
    out = [{key: r[key], "category_name": names.get(r[key], r[key]), "amount": q2(r["amount"]), "percent": pct(r["amount"], total)} for r in rows]
    return sorted(out, key=lambda x: -x["amount"])


# ------------------------------------------------------------------ period summary (cash-flow style, by date)
def summary(farm_ids, d_from, d_to, cycle_ids=None, allocate=False):
    marks, fids = in_clause(farm_ids)
    cyc_sql, cyc_params = "", []
    if cycle_ids is not None:
        cm, cids = in_clause(cycle_ids)
        cyc_sql, cyc_params = f" AND cycle_id IN ({cm})", list(cids)
    ds_cost, p_cost = _dates("cost_date", d_from, d_to)
    ds_rev, p_rev = _dates("transaction_date", d_from, d_to)
    ds_ovh, p_ovh = _dates("payment_date", d_from, d_to)

    by_cat = fetch_all(f"SELECT category_code, SUM(amount) AS amount FROM v_cycle_cost_lines WHERE farm_id IN ({marks}){cyc_sql}{ds_cost} GROUP BY category_code", list(fids) + cyc_params + p_cost)
    by_src = fetch_all(f"SELECT cost_source, SUM(amount) AS amount FROM v_cycle_cost_lines WHERE farm_id IN ({marks}){cyc_sql}{ds_cost} GROUP BY cost_source", list(fids) + cyc_params + p_cost)
    direct = sum((Decimal(r["amount"]) for r in by_cat), ZERO)

    rev_rows = fetch_all(f"SELECT revenue_source, SUM(total_amount) AS amount FROM farm_revenue WHERE farm_id IN ({marks}) AND deleted_at IS NULL{cyc_sql}{ds_rev} GROUP BY revenue_source", list(fids) + cyc_params + p_rev)
    revenue = sum((Decimal(r["amount"]) for r in rev_rows), ZERO)
    rec = fetch_one(f"SELECT COALESCE(SUM(s.total_amount - s.amount_received), 0) AS outstanding FROM harvest_sales s JOIN harvest_records h ON h.harvest_id = s.harvest_id "
                    f"WHERE h.farm_id IN ({marks}) AND s.cancelled_at IS NULL" + (f" AND h.cycle_id IN ({in_clause(cycle_ids)[0]})" if cycle_ids is not None else "")
                    + _dates("s.sale_date", d_from, d_to)[0], list(fids) + (list(in_clause(cycle_ids)[1]) if cycle_ids is not None else []) + _dates("s.sale_date", d_from, d_to)[1])

    # overheads: whole amount when no cycle filter; with a cycle filter only if allocate=true (planted-area share), otherwise excluded
    ov_rows = fetch_all(f"SELECT category_code, SUM(amount) AS amount FROM v_farm_overheads WHERE farm_id IN ({marks}){ds_ovh} GROUP BY category_code", list(fids) + p_ovh)
    ov_total = sum((Decimal(r["amount"]) for r in ov_rows), ZERO)
    share, allocated, note = Decimal(1), False, None
    if cycle_ids is not None:
        if allocate and ov_total:
            ow, ids2 = _overlap_sql(d_from, d_to)
            all_area = fetch_one(f"SELECT COALESCE(SUM(planted_area),0) AS a FROM production_cycles WHERE farm_id IN ({marks}) AND deleted_at IS NULL AND cycle_status <> 'CANCELLED'{ow}", list(fids) + ids2)["a"]
            sel_area = fetch_one(f"SELECT COALESCE(SUM(planted_area),0) AS a FROM production_cycles WHERE cycle_id IN ({in_clause(cycle_ids)[0]})", list(in_clause(cycle_ids)[1]))["a"]
            share = (Decimal(sel_area) / Decimal(all_area)) if all_area else ZERO
            allocated = True
            note = "Overheads allocated by planted-area share of the cycles that overlap the period"
        else:
            share = ZERO
            note = "Overheads are not attributed to individual cycles; pass allocate_overheads=true for an area-based allocation"
    overheads = q2(ov_total * share)
    ov_breakdown = [{"category_code": r["category_code"], "amount": q2(Decimal(r["amount"]) * share)} for r in ov_rows] if share else []

    gross = revenue - direct
    net = gross - overheads

    # per-acre / per-kg metrics over the cycles that had cost or revenue in the period
    cyc_with_activity = fetch_all(f"SELECT DISTINCT cycle_id FROM v_cycle_cost_lines WHERE farm_id IN ({marks}){cyc_sql}{ds_cost} "
                                  f"UNION SELECT DISTINCT cycle_id FROM farm_revenue WHERE farm_id IN ({marks}) AND deleted_at IS NULL AND cycle_id IS NOT NULL{cyc_sql}{ds_rev}",
                                  list(fids) + cyc_params + p_cost + list(fids) + cyc_params + p_rev)
    area = harvest_kg = ZERO
    if cyc_with_activity:
        am, aids = in_clause([r["cycle_id"] for r in cyc_with_activity])
        area = fetch_one(f"SELECT COALESCE(SUM(planted_area),0) AS a FROM production_cycles WHERE cycle_id IN ({am})", aids)["a"]
        hd, hp = _dates("harvest_date", d_from, d_to)
        harvest_kg = fetch_one(f"SELECT COALESCE(SUM(quantity_kg),0) AS k FROM harvest_records WHERE deleted_at IS NULL AND cycle_id IN ({am}){hd}", list(aids) + hp)["k"]

    months = {}
    def put(rows, field):
        for r in rows:
            m = months.setdefault(r["m"], {"month": r["m"], "revenue": ZERO, "direct_costs": ZERO, "overheads": ZERO})
            m[field] += Decimal(r["amount"])
    put(fetch_all(f"SELECT DATE_FORMAT(transaction_date, '%%Y-%%m') AS m, SUM(total_amount) AS amount FROM farm_revenue WHERE farm_id IN ({marks}) AND deleted_at IS NULL{cyc_sql}{ds_rev} GROUP BY m", list(fids) + cyc_params + p_rev), "revenue")
    put(fetch_all(f"SELECT DATE_FORMAT(cost_date, '%%Y-%%m') AS m, SUM(amount) AS amount FROM v_cycle_cost_lines WHERE farm_id IN ({marks}){cyc_sql}{ds_cost} GROUP BY m", list(fids) + cyc_params + p_cost), "direct_costs")
    if share:
        rows = fetch_all(f"SELECT DATE_FORMAT(payment_date, '%%Y-%%m') AS m, SUM(amount) AS amount FROM v_farm_overheads WHERE farm_id IN ({marks}){ds_ovh} GROUP BY m", list(fids) + p_ovh)
        for r in rows:
            r["amount"] = Decimal(r["amount"]) * share
        put(rows, "overheads")
    monthly = []
    for m in sorted(months):
        v = months[m]
        monthly.append({"month": m, "revenue": q2(v["revenue"]), "direct_costs": q2(v["direct_costs"]), "overheads": q2(v["overheads"]),
                        "gross_profit": q2(v["revenue"] - v["direct_costs"]), "net_profit": q2(v["revenue"] - v["direct_costs"] - v["overheads"])})
    return {
        "revenue": {"total": q2(revenue), "by_source": [{"source": r["revenue_source"], "amount": q2(r["amount"]), "percent": pct(r["amount"], revenue)} for r in rev_rows],
                    "receivables_outstanding": q2(rec["outstanding"])},
        "direct_costs": {"total": q2(direct), "by_category": _breakdown(by_cat, "category_code", direct),
                         "by_source": [{"source": r["cost_source"], "amount": q2(r["amount"])} for r in by_src]},
        "overheads": {"total": overheads, "allocated": allocated, "note": note, "by_category": ov_breakdown},
        "gross_profit": q2(gross), "gross_margin_pct": pct(gross, revenue), "net_profit": q2(net), "net_margin_pct": pct(net, revenue),
        "metrics": {"planted_area_acres": area, "cost_per_acre": ratio(direct, area), "revenue_per_acre": ratio(revenue, area), "harvest_kg": harvest_kg,
                    "cost_per_kg": ratio(direct, harvest_kg), "revenue_per_kg": ratio(revenue, harvest_kg),
                    "basis": "cycles that had cost or revenue in the period"},
        "monthly": monthly,
    }


def _overlap_sql(d_from, d_to):
    sql, params = "", []
    if d_to:
        sql += " AND planting_date <= %s"; params.append(d_to)
    if d_from:
        sql += " AND COALESCE(actual_harvest_end_date, expected_harvest_date, CURDATE()) >= %s"; params.append(d_from)
    return sql, params


# ------------------------------------------------------------------ cycle-based profitability
def crop_profitability(farm_ids, d_from, d_to, season_id=None):
    """Profitability of whole production cycles (planting date in the period / season), grouped by crop. Gross profit only:
    overheads are period costs and are reported by summary()."""
    marks, fids = in_clause(farm_ids)
    where, params = [f"p.farm_id IN ({marks})"], list(fids)
    if d_from:
        where.append("c.planting_date >= %s"); params.append(d_from)
    if d_to:
        where.append("c.planting_date <= %s"); params.append(d_to)
    if season_id:
        where.append("c.season_id = %s"); params.append(season_id)
    where.append("c.cycle_status <> 'CANCELLED'")
    cycles = fetch_all("SELECT p.cycle_id, c.cycle_name, p.farm_id, p.block_id, b.block_name, p.crop_id, cr.crop_name, c.planting_date, c.cycle_status, p.planted_area, "
                       "p.expected_yield, c.expected_yield_unit, p.actual_yield_kg, p.total_cost, p.total_revenue, p.gross_profit, p.gross_margin_pct, p.cost_per_acre, p.revenue_per_acre, "
                       "p.cost_per_kg, p.yield_kg_per_acre FROM v_cycle_profitability p JOIN production_cycles c ON c.cycle_id = p.cycle_id JOIN crops cr ON cr.crop_id = p.crop_id "
                       "JOIN farm_blocks b ON b.block_id = p.block_id WHERE " + " AND ".join(where) + " ORDER BY c.planting_date DESC", params)
    groups = {}
    for c in cycles:
        g = groups.setdefault(c["crop_id"], {"crop_id": c["crop_id"], "crop_name": c["crop_name"], "cycles": 0, "planted_area": ZERO, "actual_yield_kg": ZERO, "expected_kg": ZERO,
                                             "total_cost": ZERO, "total_revenue": ZERO})
        g["cycles"] += 1
        g["planted_area"] += c["planted_area"]; g["actual_yield_kg"] += c["actual_yield_kg"]
        g["total_cost"] += c["total_cost"]; g["total_revenue"] += c["total_revenue"]
        if c["expected_yield"] is not None and c["expected_yield_unit"] == "KG":
            g["expected_kg"] += c["expected_yield"]
    by_crop = []
    for g in groups.values():
        gp = g["total_revenue"] - g["total_cost"]
        by_crop.append({"crop_id": g["crop_id"], "crop_name": g["crop_name"], "cycles": g["cycles"], "planted_area": g["planted_area"], "actual_yield_kg": g["actual_yield_kg"],
                        "yield_kg_per_acre": ratio(g["actual_yield_kg"], g["planted_area"]), "expected_yield_kg": g["expected_kg"] or None,
                        "yield_vs_expected_pct": pct(g["actual_yield_kg"], g["expected_kg"]), "total_cost": q2(g["total_cost"]), "total_revenue": q2(g["total_revenue"]),
                        "gross_profit": q2(gp), "gross_margin_pct": pct(gp, g["total_revenue"]), "cost_per_acre": ratio(g["total_cost"], g["planted_area"]),
                        "revenue_per_acre": ratio(g["total_revenue"], g["planted_area"]), "cost_per_kg": ratio(g["total_cost"], g["actual_yield_kg"])})
    by_crop.sort(key=lambda x: -x["gross_profit"])
    tc = sum((g["total_cost"] for g in groups.values()), ZERO); tr = sum((g["total_revenue"] for g in groups.values()), ZERO)
    return {"by_crop": by_crop, "by_cycle": cycles, "totals": {"cycles": len(cycles), "total_cost": q2(tc), "total_revenue": q2(tr), "gross_profit": q2(tr - tc), "gross_margin_pct": pct(tr - tc, tr)}}
