"""Aggregations behind the dashboard endpoints (and the farm-summary report). Every figure is computed from live database rows - nothing is hard-coded.
Chart-friendly shapes: lists of {"name": ..., "value": ...} for pies/bars and lists of {"month": "2026-12", <series>: n} for time series (Recharts / Chart.js)."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from app.database.db_helpers import fetch_all, fetch_one, in_clause
from app.services import finance_service as fin
from app.utils.timeutil import today as nairobi_today

ZERO = Decimal(0)


def num(v, nd=2):
    return None if v is None else round(Decimal(v), nd)


def default_period():
    """Current financial year to date (Kenyan FY starts in July unless the setting says otherwise)."""
    t = nairobi_today()
    row = fetch_one("SELECT setting_value FROM system_settings WHERE setting_key = 'financial_year_start_month'")
    m = int(row["setting_value"]) if row else 7
    fy = t.year if t.month >= m else t.year - 1
    start, _, label = fin.financial_year_range(fy)
    return start, t, label


def _in(farm_ids):
    return in_clause(farm_ids)


def _cyc(cycle_ids, col="c.cycle_id"):
    if cycle_ids is None:
        return "", []
    m, ids = in_clause(cycle_ids)
    return f" AND {col} IN ({m})", list(ids)


def _between(col, d_from, d_to):
    sql, p = "", []
    if d_from:
        sql += f" AND {col} >= %s"; p.append(d_from)
    if d_to:
        sql += f" AND {col} <= %s"; p.append(d_to)
    return sql, p


def _pairs(rows, name, value):
    return [{"name": r[name], "value": r[value]} for r in rows]


# ====================================================================== overview
def overview(farm_ids, d_from, d_to, cycle_ids, caps):
    fm, fids = _in(farm_ids)
    cs, cp = _cyc(cycle_ids)
    farms = fetch_one(f"SELECT COUNT(*) AS active_farms, COALESCE(SUM(total_acreage),0) AS total_acreage FROM farms WHERE farm_id IN ({fm}) AND deleted_at IS NULL AND status = 'ACTIVE'", fids)
    open_c = fetch_one(f"SELECT COUNT(*) AS cycles, COALESCE(SUM(c.planted_area),0) AS acres, COUNT(DISTINCT c.crop_id) AS crops FROM production_cycles c WHERE c.farm_id IN ({fm}) AND c.deleted_at IS NULL "
                       f"AND c.cycle_status IN ('ACTIVE','HARVESTING'){cs}", list(fids) + cp)
    names = fetch_all(f"SELECT DISTINCT cr.crop_name AS name FROM production_cycles c JOIN crops cr ON cr.crop_id = c.crop_id WHERE c.farm_id IN ({fm}) AND c.deleted_at IS NULL "
                      f"AND c.cycle_status IN ('ACTIVE','HARVESTING'){cs} ORDER BY cr.crop_name", list(fids) + cp)
    hd, hp = _between("h.harvest_date", d_from, d_to)
    harvest = fetch_one(f"SELECT COALESCE(SUM(h.quantity_kg),0) AS kg, COUNT(*) AS sessions FROM harvest_records h WHERE h.farm_id IN ({fm}) AND h.deleted_at IS NULL{hd}"
                        + (f" AND h.cycle_id IN ({_in(cycle_ids)[0]})" if cycle_ids is not None else ""), list(fids) + hp + (list(_in(cycle_ids)[1]) if cycle_ids is not None else []))
    out = {"farms": {"active_farms": farms["active_farms"], "total_farm_acreage": num(farms["total_acreage"])},
           "production": {"acreage_under_production": num(open_c["acres"]), "active_cycles": open_c["cycles"], "crops_cultivated": open_c["crops"], "crop_names": [n["name"] for n in names],
                          "harvest_kg_in_period": num(harvest["kg"], 3), "harvest_sessions_in_period": harvest["sessions"]}}
    attention = {}
    if caps.get("approve"):
        am, aids = _in(caps["approve"])
        attention["production_records_awaiting_approval"] = fetch_one(f"SELECT COUNT(*) AS n FROM production_records WHERE farm_id IN ({am}) AND deleted_at IS NULL AND approval_status = 'SUBMITTED'", aids)["n"]
    if caps.get("inventory"):
        im, iids = _in(caps["inventory"])
        r = fetch_one(f"SELECT COALESCE(SUM(current_quantity <= reorder_level),0) AS low, COALESCE(SUM(expiry_date IS NOT NULL AND current_quantity > 0 AND expiry_date <= DATE_ADD(CURDATE(), INTERVAL 30 DAY)),0) AS exp, "
                      f"COALESCE(SUM(current_quantity * average_unit_cost),0) AS value FROM inventory_items WHERE farm_id IN ({im}) AND deleted_at IS NULL AND status = 'ACTIVE'", iids)
        attention["low_stock_items"], attention["expiring_items_30_days"] = int(r["low"]), int(r["exp"])
        out["inventory"] = {"stock_value": num(r["value"])}
    if caps.get("tasks_all") or caps.get("tasks_mine"):
        attention["overdue_tasks"] = _overdue_tasks(caps)
    if caps.get("weather"):
        wm, wids = _in(caps["weather"])
        attention["active_weather_alerts"] = fetch_one(f"SELECT COUNT(*) AS n FROM weather_alerts WHERE farm_id IN ({wm}) AND status = 'ACTIVE' AND (end_datetime IS NULL OR end_datetime >= NOW())", wids)["n"]
    if caps.get("scouting"):
        sm, sids = _in(caps["scouting"])
        attention["confirmed_pest_disease_last_30_days"] = fetch_one(f"SELECT COUNT(*) AS n FROM crop_scouting_records WHERE farm_id IN ({sm}) AND deleted_at IS NULL AND finding_status = 'CONFIRMED' "
                                                                  "AND scouting_date >= DATE_SUB(CURDATE(), INTERVAL 30 DAY)", sids)["n"]
    out["attention"] = attention
    if caps.get("finance"):
        s = fin.summary(caps["finance"], d_from, d_to, cycle_ids, False)
        out["financial"] = {k: s[k] for k in ("gross_profit", "net_profit")} | {"revenue": s["revenue"]["total"], "direct_costs": s["direct_costs"]["total"], "overheads": s["overheads"]["total"]}
    return out


def _overdue_tasks(caps):
    from flask import g
    parts, params = [], []
    if caps.get("tasks_all"):
        m, ids = _in(caps["tasks_all"]); parts.append(f"t.farm_id IN ({m})"); params += list(ids)
    if caps.get("tasks_mine"):
        m, ids = _in(caps["tasks_mine"]); parts.append(f"(t.farm_id IN ({m}) AND t.assigned_to = %s)"); params += list(ids) + [g.current_user["user_id"]]
    return fetch_one("SELECT COUNT(*) AS n FROM tasks t WHERE t.deleted_at IS NULL AND t.status IN ('PENDING','IN_PROGRESS') AND t.due_date < CURDATE() AND (" + " OR ".join(parts) + ")", params)["n"]


# ====================================================================== production
def production(farm_ids, d_from, d_to, cycle_ids):
    fm, fids = _in(farm_ids)
    cs, cp = _cyc(cycle_ids)
    ad, ap = _between("p.activity_date", d_from, d_to)
    base = f"FROM production_records p JOIN production_cycles c ON c.cycle_id = p.cycle_id JOIN activity_types a ON a.activity_type_id = p.activity_type_id WHERE p.farm_id IN ({fm}) AND p.deleted_at IS NULL{ad}{cs}"
    bp = list(fids) + ap + cp
    st = {r["approval_status"]: r["n"] for r in fetch_all(f"SELECT p.approval_status, COUNT(*) AS n {base} GROUP BY p.approval_status", bp)}
    by_act = fetch_all(f"SELECT a.activity_name AS name, COUNT(*) AS value, SUM(p.approval_status = 'APPROVED') AS approved {base} GROUP BY a.activity_name ORDER BY value DESC", bp)
    monthly = defaultdict(lambda: {"approved": 0, "pending": 0, "rejected": 0})
    for r in fetch_all(f"SELECT DATE_FORMAT(p.activity_date, '%%Y-%%m') AS m, p.approval_status AS s, COUNT(*) AS n {base} GROUP BY m, s", bp):
        monthly[r["m"]]["approved" if r["s"] == "APPROVED" else "rejected" if r["s"] == "REJECTED" else "pending"] += r["n"]
    hd, hp = _between("h.harvest_date", d_from, d_to)
    hc, hcp = _cyc(cycle_ids, "h.cycle_id")
    hbase = f"FROM harvest_records h JOIN production_cycles c ON c.cycle_id = h.cycle_id JOIN crops cr ON cr.crop_id = h.crop_id JOIN farm_blocks b ON b.block_id = c.block_id WHERE h.farm_id IN ({fm}) AND h.deleted_at IS NULL{hd}{hc}"
    hbp = list(fids) + hp + hcp
    by_crop = fetch_all(f"SELECT cr.crop_name AS name, ROUND(SUM(h.quantity_kg),3) AS value {hbase} GROUP BY cr.crop_name ORDER BY value DESC", hbp)
    by_block = fetch_all("SELECT x.block_name, x.farm_name, ROUND(SUM(x.kg),3) AS harvest_kg, ROUND(SUM(x.area),2) AS planted_acres, ROUND(SUM(x.kg) / NULLIF(SUM(x.area),0), 2) AS yield_kg_per_acre FROM ("
                         "SELECT c.cycle_id, b.block_name, f.farm_name, c.planted_area AS area, SUM(h.quantity_kg) AS kg " + hbase.replace("JOIN farm_blocks b ON b.block_id = c.block_id", "JOIN farm_blocks b ON b.block_id = c.block_id JOIN farms f ON f.farm_id = h.farm_id")
                         + " GROUP BY c.cycle_id, b.block_name, f.farm_name, c.planted_area) x GROUP BY x.block_name, x.farm_name ORDER BY harvest_kg DESC", hbp)
    stages = fetch_all(f"SELECT COALESCE(s.stage_name, 'Not logged') AS stage, cr.crop_name AS crop, COUNT(*) AS cycles FROM production_cycles c JOIN crops cr ON cr.crop_id = c.crop_id "
                       "LEFT JOIN crop_stage_logs l ON l.log_id = (SELECT l2.log_id FROM crop_stage_logs l2 WHERE l2.cycle_id = c.cycle_id ORDER BY l2.observation_date DESC, l2.created_at DESC LIMIT 1) "
                       f"LEFT JOIN crop_growth_stages s ON s.stage_id = l.stage_id WHERE c.farm_id IN ({fm}) AND c.deleted_at IS NULL AND c.cycle_status IN ('ACTIVE','HARVESTING'){cs} "
                       "GROUP BY stage, crop ORDER BY crop, stage", list(fids) + cp)
    stage_tot = defaultdict(int)
    for r in stages:
        stage_tot[r["stage"]] += r["cycles"]
    perf = fetch_all(f"SELECT p.cycle_id, c.cycle_name, cr.crop_name, b.block_name, p.planted_area, p.actual_yield_kg, p.yield_kg_per_acre, p.expected_yield, c.expected_yield_unit, c.cycle_status "
                     f"FROM v_cycle_profitability p JOIN production_cycles c ON c.cycle_id = p.cycle_id JOIN crops cr ON cr.crop_id = p.crop_id JOIN farm_blocks b ON b.block_id = p.block_id "
                     f"WHERE p.farm_id IN ({fm}) AND c.cycle_status IN ('ACTIVE','HARVESTING','COMPLETED'){cs} AND (c.planting_date <= %s) AND COALESCE(c.actual_harvest_end_date, c.expected_harvest_date, CURDATE()) >= %s "
                     "ORDER BY p.yield_kg_per_acre DESC", list(fids) + cp + [d_to or nairobi_today(), d_from or c_min_date()])
    for r in perf:
        exp_kg = r["expected_yield"] if r["expected_yield_unit"] == "KG" else None
        r["expected_kg"] = exp_kg
        r["actual_vs_expected_pct"] = fin.pct(r["actual_yield_kg"], exp_kg) if exp_kg else None
    return {"activities": {"completed": st.get("APPROVED", 0), "pending": st.get("DRAFT", 0) + st.get("SUBMITTED", 0), "awaiting_approval": st.get("SUBMITTED", 0), "rejected": st.get("REJECTED", 0),
                           "total": sum(st.values())},
            "activities_by_type": [{"name": r["name"], "value": r["value"], "approved": int(r["approved"])} for r in by_act],
            "activities_monthly": [{"month": m, **v} for m, v in sorted(monthly.items())],
            "production_by_crop_kg": by_crop, "production_by_block": by_block,
            "growth_stage_distribution": [{"name": k, "value": v} for k, v in sorted(stage_tot.items(), key=lambda x: -x[1])], "growth_stage_by_crop": stages,
            "yield_per_acre": [{"cycle_id": r["cycle_id"], "cycle_name": r["cycle_name"], "crop_name": r["crop_name"], "block_name": r["block_name"], "yield_kg_per_acre": r["yield_kg_per_acre"]} for r in perf if r["yield_kg_per_acre"] is not None],
            "actual_vs_expected_yield": [{k: r[k] for k in ("cycle_id", "cycle_name", "crop_name", "planted_area", "expected_kg", "actual_yield_kg", "actual_vs_expected_pct", "cycle_status")} for r in perf if r["expected_kg"]]}


def c_min_date():
    from datetime import date
    return date(2000, 1, 1)


# ====================================================================== inventory
def inventory(farm_ids, d_from, d_to):
    fm, fids = _in(farm_ids)
    days_row = fetch_one("SELECT setting_value FROM system_settings WHERE setting_key = 'expiry_alert_days'")
    days = int(days_row["setting_value"]) if days_row else 30
    base = f"i.farm_id IN ({fm}) AND i.deleted_at IS NULL AND i.status = 'ACTIVE'"
    t = fetch_one(f"SELECT COUNT(*) AS items, COALESCE(SUM(i.current_quantity * i.average_unit_cost),0) AS value, COALESCE(SUM(i.current_quantity <= i.reorder_level),0) AS low, "
                  f"COALESCE(SUM(i.current_quantity = 0),0) AS out_of_stock, COALESCE(SUM(i.expiry_date IS NOT NULL AND i.current_quantity > 0 AND i.expiry_date <= DATE_ADD(CURDATE(), INTERVAL %s DAY)),0) AS expiring "
                  f"FROM inventory_items i WHERE {base}", [days] + list(fids))
    low = fetch_all(f"SELECT i.item_id, i.item_name, c.category_name, i.current_quantity, i.unit_of_measure AS unit, i.reorder_level FROM inventory_items i JOIN inventory_categories c ON c.category_id = i.category_id "
                    f"WHERE {base} AND i.current_quantity <= i.reorder_level ORDER BY (i.current_quantity / NULLIF(i.reorder_level, 0)), i.item_name LIMIT 10", fids)
    exp = fetch_all(f"SELECT i.item_id, i.item_name, i.current_quantity, i.unit_of_measure AS unit, i.expiry_date, DATEDIFF(i.expiry_date, CURDATE()) AS days_to_expiry FROM inventory_items i "
                    f"WHERE {base} AND i.current_quantity > 0 AND i.expiry_date IS NOT NULL AND i.expiry_date <= DATE_ADD(CURDATE(), INTERVAL %s DAY) ORDER BY i.expiry_date LIMIT 10", list(fids) + [days])
    td, tp = _between("t.transaction_date", d_from, d_to)
    tb = f"FROM inventory_transactions t JOIN inventory_items i ON i.item_id = t.item_id WHERE t.farm_id IN ({fm}){td}"
    tbp = list(fids) + tp
    monthly = fetch_all(f"SELECT DATE_FORMAT(t.transaction_date, '%%Y-%%m') AS month, ROUND(SUM(CASE WHEN t.transaction_type = 'STOCK_OUT' THEN t.total_cost ELSE 0 END),2) AS consumption_value, "
                        f"ROUND(SUM(CASE WHEN t.transaction_type = 'STOCK_IN' THEN t.total_cost ELSE 0 END),2) AS purchases_value {tb} GROUP BY month ORDER BY month", tbp)
    by_cat = fetch_all(f"SELECT c.category_name AS name, ROUND(SUM(t.total_cost),2) AS value FROM inventory_transactions t JOIN inventory_items i ON i.item_id = t.item_id JOIN inventory_categories c ON c.category_id = i.category_id "
                       f"WHERE t.farm_id IN ({fm}) AND t.transaction_type = 'STOCK_OUT'{td} GROUP BY c.category_name ORDER BY value DESC", tbp)
    top = fetch_all(f"SELECT i.item_name AS name, i.unit_of_measure AS unit, ROUND(SUM(t.quantity),3) AS quantity, ROUND(SUM(t.total_cost),2) AS value FROM inventory_transactions t JOIN inventory_items i ON i.item_id = t.item_id "
                    f"WHERE t.farm_id IN ({fm}) AND t.transaction_type = 'STOCK_OUT'{td} GROUP BY i.item_id, i.item_name, i.unit_of_measure ORDER BY value DESC LIMIT 10", tbp)
    value_by_cat = fetch_all(f"SELECT c.category_name AS name, ROUND(SUM(i.current_quantity * i.average_unit_cost),2) AS value FROM inventory_items i JOIN inventory_categories c ON c.category_id = i.category_id WHERE {base} "
                             "GROUP BY c.category_name ORDER BY value DESC", fids)
    return {"totals": {"total_items": t["items"], "inventory_value": num(t["value"]), "low_stock_items": int(t["low"]), "out_of_stock_items": int(t["out_of_stock"]), "expiring_items": int(t["expiring"]), "expiry_alert_days": days},
            "low_stock": low, "expiring": exp, "inventory_value_by_category": value_by_cat, "consumption_trend_monthly": monthly, "consumption_value_by_category": by_cat, "top_consumed_items": top}


# ====================================================================== financial
def profitability_by_crop(farm_ids, d_from, d_to, cycle_ids):
    fm, fids = _in(farm_ids)
    cs, cp = _cyc(cycle_ids, "cycle_id")
    cd, cdp = _between("cost_date", d_from, d_to)
    rd, rdp = _between("transaction_date", d_from, d_to)
    costs = {r["crop_id"]: r["a"] for r in fetch_all(f"SELECT c.crop_id, SUM(l.amount) AS a FROM v_cycle_cost_lines l JOIN production_cycles c ON c.cycle_id = l.cycle_id WHERE l.farm_id IN ({fm}){cs.replace('cycle_id','l.cycle_id')}{cd.replace('cost_date','l.cost_date')} GROUP BY c.crop_id", list(fids) + cp + cdp)}
    revs = {r["crop_id"]: r["a"] for r in fetch_all(f"SELECT c.crop_id, SUM(r.total_amount) AS a FROM farm_revenue r JOIN production_cycles c ON c.cycle_id = r.cycle_id WHERE r.farm_id IN ({fm}) AND r.deleted_at IS NULL{cs.replace('cycle_id','r.cycle_id')}{rd.replace('transaction_date','r.transaction_date')} GROUP BY c.crop_id", list(fids) + cp + rdp)}
    names = {r["crop_id"]: r["crop_name"] for r in fetch_all("SELECT crop_id, crop_name FROM crops")}
    out = []
    for cid in sorted(set(costs) | set(revs)):
        c, r = Decimal(costs.get(cid) or 0), Decimal(revs.get(cid) or 0)
        out.append({"crop_id": cid, "crop_name": names[cid], "revenue": fin.q2(r), "direct_costs": fin.q2(c), "gross_profit": fin.q2(r - c), "gross_margin_pct": fin.pct(r - c, r)})
    return sorted(out, key=lambda x: -x["gross_profit"])


def financial(farm_ids, d_from, d_to, cycle_ids, allocate=False):
    s = fin.summary(farm_ids, d_from, d_to, cycle_ids, allocate)
    return {"headline": {"total_production_costs": s["direct_costs"]["total"], "total_operational_expenses": s["overheads"]["total"], "total_revenue": s["revenue"]["total"],
                         "gross_profit": s["gross_profit"], "gross_margin_pct": s["gross_margin_pct"], "net_profit": s["net_profit"], "net_margin_pct": s["net_margin_pct"],
                         "receivables_outstanding": s["revenue"]["receivables_outstanding"]},
            "cost_breakdown_by_category": [{"name": r["category_name"], "code": r["category_code"], "value": r["amount"], "percent": r["percent"]} for r in s["direct_costs"]["by_category"]],
            "overheads_by_category": s["overheads"]["by_category"], "revenue_by_source": [{"name": r["source"], "value": r["amount"], "percent": r["percent"]} for r in s["revenue"]["by_source"]],
            "profitability_by_crop": profitability_by_crop(farm_ids, d_from, d_to, cycle_ids), "monthly": s["monthly"], "metrics": s["metrics"], "overheads_note": s["overheads"]["note"]}


# ====================================================================== harvest
def harvest(farm_ids, d_from, d_to, cycle_ids, sales_farm_ids):
    fm, fids = _in(farm_ids)
    hd, hp = _between("h.harvest_date", d_from, d_to)
    hc, hcp = _cyc(cycle_ids, "h.cycle_id")
    base = f"FROM harvest_records h JOIN crops cr ON cr.crop_id = h.crop_id WHERE h.farm_id IN ({fm}) AND h.deleted_at IS NULL{hd}{hc}"
    bp = list(fids) + hp + hcp
    ratio = "h.quantity_kg / h.quantity_harvested"
    t = fetch_one(f"SELECT COUNT(*) AS sessions, COALESCE(SUM(h.quantity_kg),0) AS kg, COALESCE(SUM(h.grade_a_quantity * {ratio}),0) AS a, COALESCE(SUM(h.grade_b_quantity * {ratio}),0) AS b, "
                  f"COALESCE(SUM(h.grade_c_quantity * {ratio}),0) AS c, COALESCE(SUM(h.rejected_quantity * {ratio}),0) AS rej {base}", bp)
    by_crop = fetch_all(f"SELECT cr.crop_name AS name, ROUND(SUM(h.quantity_kg),3) AS value, COUNT(*) AS sessions {base} GROUP BY cr.crop_name ORDER BY value DESC", bp)
    trend = defaultdict(lambda: {"month": None, "total_kg": ZERO})
    crops_seen = set()
    for r in fetch_all(f"SELECT DATE_FORMAT(h.harvest_date, '%%Y-%%m') AS m, cr.crop_name AS crop, SUM(h.quantity_kg) AS kg {base} GROUP BY m, crop ORDER BY m", bp):
        row = trend[r["m"]]; row["month"] = r["m"]; row[r["crop"]] = num(r["kg"], 3); row["total_kg"] += r["kg"]; crops_seen.add(r["crop"])
    trend_list = [{**v, "total_kg": num(v["total_kg"], 3)} for _, v in sorted(trend.items())]
    graded = sum((t[k] for k in ("a", "b", "c", "rej")), ZERO)
    grades = [{"name": "Grade A", "value": num(t["a"], 3)}, {"name": "Grade B", "value": num(t["b"], 3)}, {"name": "Grade C", "value": num(t["c"], 3)},
              {"name": "Rejected", "value": num(t["rej"], 3)}, {"name": "Not graded", "value": num(Decimal(t["kg"]) - graded, 3)}]
    out = {"totals": {"harvest_sessions": t["sessions"], "total_harvested_kg": num(t["kg"], 3)}, "harvest_by_crop_kg": by_crop, "harvest_trend_monthly": trend_list, "trend_crops": sorted(crops_seen), "quality_grades_kg": grades,
           "sales": None}
    if sales_farm_ids:
        sm, sids = _in(sales_farm_ids)
        sd, sp = _between("s.sale_date", d_from, d_to)
        sc, scp = _cyc(cycle_ids, "h.cycle_id")
        sb = f"FROM harvest_sales s JOIN harvest_records h ON h.harvest_id = s.harvest_id JOIN crops cr ON cr.crop_id = h.crop_id WHERE h.farm_id IN ({sm}) AND s.cancelled_at IS NULL AND h.deleted_at IS NULL{sd}{sc}"
        sbp = list(sids) + sp + scp
        k = fetch_one(f"SELECT COUNT(*) AS sales, COALESCE(SUM(s.total_amount),0) AS revenue, COALESCE(SUM(s.amount_received),0) AS received, COALESCE(SUM(s.quantity_sold * {ratio}),0) AS sold_kg {sb}", sbp)
        st = fetch_one(f"SELECT COALESCE(SUM(h.saleable_quantity * {ratio}),0) AS saleable_kg, COALESCE((SELECT SUM(s2.quantity_sold * h2.quantity_kg / h2.quantity_harvested) FROM harvest_sales s2 JOIN harvest_records h2 ON h2.harvest_id = s2.harvest_id "
                       f"WHERE h2.farm_id IN ({sm}) AND s2.cancelled_at IS NULL AND h2.deleted_at IS NULL{hd.replace('h.', 'h2.')}{hc.replace('h.', 'h2.')}), 0) AS sold_kg FROM harvest_records h WHERE h.farm_id IN ({sm}) AND h.deleted_at IS NULL{hd}{hc}",
                       list(sids) + hp + hcp + list(sids) + hp + hcp)
        out["sales"] = {"sales_count": k["sales"], "revenue": fin.q2(k["revenue"]), "received": fin.q2(k["received"]), "outstanding": fin.q2(Decimal(k["revenue"]) - Decimal(k["received"])),
                        "sold_kg": num(k["sold_kg"], 3), "average_price_per_kg": fin.ratio(k["revenue"], k["sold_kg"]),
                        "sell_through_of_period_harvests_pct": fin.pct(st["sold_kg"], st["saleable_kg"]),
                        "revenue_by_crop": fetch_all(f"SELECT cr.crop_name AS name, ROUND(SUM(s.total_amount),2) AS value {sb} GROUP BY cr.crop_name ORDER BY value DESC", sbp),
                        "revenue_monthly": fetch_all(f"SELECT DATE_FORMAT(s.sale_date, '%%Y-%%m') AS month, ROUND(SUM(s.total_amount),2) AS revenue, ROUND(SUM(s.amount_received),2) AS received {sb} GROUP BY month ORDER BY month", sbp),
                        "payment_status": fetch_all(f"SELECT s.payment_status AS name, COUNT(*) AS value {sb} GROUP BY s.payment_status", sbp),
                        "top_customers": fetch_all(f"SELECT s.customer_name AS name, ROUND(SUM(s.total_amount),2) AS value {sb} GROUP BY s.customer_name ORDER BY value DESC LIMIT 5", sbp)}
    return out


# ====================================================================== crop performance
def crop_performance(farm_ids, d_from, d_to, cycle_ids, with_costs):
    fm, fids = _in(farm_ids)
    cs, cp = _cyc(cycle_ids, "c.cycle_id")
    where = f"p.farm_id IN ({fm}) AND c.cycle_status <> 'CANCELLED'{cs}"
    params = list(fids) + cp
    if d_from:
        where += " AND c.planting_date >= %s"; params.append(d_from)
    if d_to:
        where += " AND c.planting_date <= %s"; params.append(d_to)
    cycles = fetch_all("SELECT p.cycle_id, c.cycle_name, c.farm_id, p.block_id, b.block_name, p.crop_id, cr.crop_name, c.planting_date, c.cycle_status, p.planted_area, p.actual_yield_kg, p.yield_kg_per_acre, "
                       "c.expected_yield, c.expected_yield_unit, p.cost_per_kg, p.total_cost, p.total_revenue, p.gross_profit FROM v_cycle_profitability p JOIN production_cycles c ON c.cycle_id = p.cycle_id "
                       f"JOIN crops cr ON cr.crop_id = p.crop_id JOIN farm_blocks b ON b.block_id = p.block_id WHERE {where} ORDER BY p.crop_id, p.block_id, c.planting_date", params)
    prev = {}
    for c in cycles:                                                       # change versus the previous cycle of the same crop on the same block
        key = (c["block_id"], c["crop_id"])
        c["expected_kg"] = c["expected_yield"] if c["expected_yield_unit"] == "KG" else None
        c["actual_vs_expected_pct"] = fin.pct(c["actual_yield_kg"], c["expected_kg"]) if c["expected_kg"] else None
        p = prev.get(key)
        c["previous_cycle_yield_kg_per_acre"] = p["yield_kg_per_acre"] if p else None
        c["change_vs_previous_cycle_pct"] = (fin.pct(Decimal(c["yield_kg_per_acre"]) - Decimal(p["yield_kg_per_acre"]), p["yield_kg_per_acre"]) if p and p["yield_kg_per_acre"] and c["yield_kg_per_acre"] is not None else None)
        prev[key] = c
        if not with_costs:
            for k in ("cost_per_kg", "total_cost", "total_revenue", "gross_profit"):
                c.pop(k, None)
    by_block = defaultdict(lambda: {"cycles": 0, "area": ZERO, "kg": ZERO})
    by_crop = defaultdict(lambda: {"cycles": 0, "area": ZERO, "kg": ZERO, "exp": ZERO})
    for c in cycles:
        b = by_block[(c["crop_name"], c["block_name"])]; b["cycles"] += 1; b["area"] += c["planted_area"]; b["kg"] += c["actual_yield_kg"]
        k = by_crop[c["crop_name"]]; k["cycles"] += 1; k["area"] += c["planted_area"]; k["kg"] += c["actual_yield_kg"]; k["exp"] += c["expected_kg"] or ZERO
    return {"by_crop": [{"crop_name": n, "cycles": v["cycles"], "planted_acres": v["area"], "harvest_kg": num(v["kg"], 3), "avg_yield_kg_per_acre": fin.ratio(v["kg"], v["area"]),
                         "yield_vs_expected_pct": fin.pct(v["kg"], v["exp"]) if v["exp"] else None} for n, v in sorted(by_crop.items())],
            "block_comparison": [{"crop_name": c, "block_name": b, "cycles": v["cycles"], "avg_yield_kg_per_acre": fin.ratio(v["kg"], v["area"])} for (c, b), v in sorted(by_block.items())],
            "cycles": cycles}


# ====================================================================== weather (cache only - dashboards never call the provider)
def weather(farm_ids):
    out = []
    for f in fetch_all(f"SELECT f.farm_id, f.farm_name, l.location_id FROM farms f LEFT JOIN weather_locations l ON l.farm_id = f.farm_id AND l.is_primary = 1 WHERE f.farm_id IN ({_in(farm_ids)[0]}) "
                       "AND f.deleted_at IS NULL AND f.status = 'ACTIVE' ORDER BY f.farm_name", _in(farm_ids)[1]):
        item = {"farm_id": f["farm_id"], "farm_name": f["farm_name"], "has_location": f["location_id"] is not None, "current": None, "today_forecast": None, "next_7_days_rain_mm": None,
                "alerts": {"total": 0, "by_severity": {}}, "rainfall_last_30_days": [], "cache": None}
        if f["location_id"]:
            lid = f["location_id"]
            item["current"] = fetch_one("SELECT observation_datetime AS observed_at, temperature, rainfall, humidity, wind_speed, wind_direction, data_source FROM weather_observations WHERE location_id = %s AND observation_period = 'CURRENT' "
                                        "ORDER BY observation_datetime DESC LIMIT 1", (lid,))
            item["today_forecast"] = fetch_one("SELECT forecast_date, temperature_min, temperature_max, rainfall_probability, expected_rainfall, weather_description FROM weather_forecasts WHERE location_id = %s AND forecast_date = CURDATE() "
                                               "ORDER BY fetched_at DESC LIMIT 1", (lid,))
            r = fetch_one("SELECT ROUND(SUM(expected_rainfall),1) AS rain, MAX(fetched_at) AS fetched, TIMESTAMPDIFF(MINUTE, MAX(fetched_at), NOW()) AS age FROM weather_forecasts WHERE location_id = %s AND forecast_date >= CURDATE() AND forecast_date < DATE_ADD(CURDATE(), INTERVAL 7 DAY)", (lid,))
            item["next_7_days_rain_mm"], item["cache"] = r["rain"], {"fetched_at": r["fetched"], "age_minutes": r["age"]}
            item["rainfall_last_30_days"] = [{"date": x["d"], "rainfall_mm": x["rain"]} for x in fetch_all("SELECT DATE(observation_datetime) AS d, rainfall AS rain FROM weather_observations WHERE location_id = %s AND observation_period = 'DAILY' "
                                                                                                         "AND observation_datetime >= DATE_SUB(CURDATE(), INTERVAL 30 DAY) ORDER BY observation_datetime", (lid,))]
        al = fetch_all("SELECT severity, COUNT(*) AS n FROM weather_alerts WHERE farm_id = %s AND status = 'ACTIVE' AND (end_datetime IS NULL OR end_datetime >= NOW()) GROUP BY severity", (f["farm_id"],))
        item["alerts"] = {"total": sum(a["n"] for a in al), "by_severity": {a["severity"]: a["n"] for a in al}}
        out.append(item)
    return {"farms": out, "note": "Served from the MySQL cache; use POST /weather/refresh/{farm_id} or the scheduled job to update it."}


# ====================================================================== crop health
def crop_health(farm_ids, d_from, d_to, cycle_ids):
    fm, fids = _in(farm_ids)
    cs, cp = _cyc(cycle_ids, "s.cycle_id")
    sd, sp = _between("s.scouting_date", d_from, d_to)
    base = f"FROM crop_scouting_records s JOIN crops cr ON cr.crop_id = s.crop_id WHERE s.farm_id IN ({fm}) AND s.deleted_at IS NULL{sd}{cs}"
    bp = list(fids) + sp + cp
    t = fetch_one(f"SELECT COUNT(*) AS records, COALESCE(SUM(s.finding_type = 'NONE_OBSERVED'),0) AS clean, COALESCE(SUM(s.finding_type <> 'NONE_OBSERVED'),0) AS findings, "
                  f"COALESCE(SUM(s.finding_status = 'CONFIRMED'),0) AS confirmed, COALESCE(SUM(s.finding_status = 'SUSPECTED'),0) AS suspected, COALESCE(SUM(s.finding_status = 'RULED_OUT'),0) AS ruled_out {base}", bp)
    pests = fetch_all(f"SELECT p.pest_name AS name, COUNT(*) AS records, SUM(s.finding_status = 'CONFIRMED') AS confirmed, ROUND(AVG(s.incidence_percentage),1) AS avg_incidence_pct FROM crop_scouting_records s "
                      f"JOIN crops cr ON cr.crop_id = s.crop_id JOIN pests p ON p.pest_id = s.pest_id WHERE s.farm_id IN ({fm}) AND s.deleted_at IS NULL AND s.finding_status <> 'RULED_OUT'{sd}{cs} GROUP BY p.pest_id, p.pest_name ORDER BY records DESC LIMIT 10", bp)
    diseases = fetch_all(f"SELECT d.disease_name AS name, COUNT(*) AS records, SUM(s.finding_status = 'CONFIRMED') AS confirmed, ROUND(AVG(s.incidence_percentage),1) AS avg_incidence_pct FROM crop_scouting_records s "
                         f"JOIN crops cr ON cr.crop_id = s.crop_id JOIN diseases d ON d.disease_id = s.disease_id WHERE s.farm_id IN ({fm}) AND s.deleted_at IS NULL AND s.finding_status <> 'RULED_OUT'{sd}{cs} GROUP BY d.disease_id, d.disease_name ORDER BY records DESC LIMIT 10", bp)
    crops = fetch_all(f"SELECT cr.crop_name AS name, COUNT(*) AS findings, SUM(s.finding_status = 'CONFIRMED') AS confirmed, SUM(s.severity IN ('HIGH','SEVERE')) AS high_severity, ROUND(AVG(s.incidence_percentage),1) AS avg_incidence_pct "
                      f"{base} AND s.finding_type <> 'NONE_OBSERVED' AND s.finding_status <> 'RULED_OUT' GROUP BY cr.crop_name ORDER BY findings DESC", bp)
    sev = fetch_all(f"SELECT s.severity AS name, COUNT(*) AS value {base} AND s.finding_type <> 'NONE_OBSERVED' AND s.finding_status <> 'RULED_OUT' GROUP BY s.severity ORDER BY FIELD(s.severity,'LOW','MODERATE','HIGH','SEVERE')", bp)
    monthly = fetch_all(f"SELECT DATE_FORMAT(s.scouting_date, '%%Y-%%m') AS month, COUNT(*) AS scouting_rounds, SUM(s.finding_type <> 'NONE_OBSERVED' AND s.finding_status <> 'RULED_OUT') AS findings {base} GROUP BY month ORDER BY month", bp)
    td, tp = _between("t.treatment_date", d_from, d_to)
    tc, tcp = _cyc(cycle_ids, "t.cycle_id")
    tb = f"FROM crop_treatments t JOIN production_cycles c ON c.cycle_id = t.cycle_id JOIN crops cr ON cr.crop_id = c.crop_id WHERE t.farm_id IN ({fm}) AND t.deleted_at IS NULL{td}{tc}"
    tbp = list(fids) + tp + tcp
    tt = fetch_one(f"SELECT COUNT(*) AS n, COALESCE(SUM(t.treatment_type = 'CHEMICAL'),0) AS chemical, COALESCE(SUM(t.earliest_harvest_date > CURDATE()),0) AS intervals_running, COALESCE(SUM(t.label_followed = 0),0) AS label_not_followed {tb}", tbp)
    return {"scouting": {"records": t["records"], "clean_rounds": int(t["clean"]), "findings": int(t["findings"]), "confirmed": int(t["confirmed"]), "suspected": int(t["suspected"]), "ruled_out": int(t["ruled_out"])},
            "pest_incidences": [{**p, "confirmed": int(p["confirmed"])} for p in pests], "disease_incidences": [{**d, "confirmed": int(d["confirmed"])} for d in diseases],
            "most_affected_crops": [{**c, "confirmed": int(c["confirmed"]), "high_severity": int(c["high_severity"])} for c in crops], "severity_distribution": sev,
            "scouting_activity_monthly": [{"month": m["month"], "scouting_rounds": m["scouting_rounds"], "findings": int(m["findings"])} for m in monthly],
            "treatments": {"total": tt["n"], "chemical": int(tt["chemical"]), "pre_harvest_intervals_running": int(tt["intervals_running"]), "label_not_followed": int(tt["label_not_followed"]),
                           "by_type": fetch_all(f"SELECT t.treatment_type AS name, COUNT(*) AS value {tb} GROUP BY t.treatment_type ORDER BY value DESC", tbp),
                           "by_crop": fetch_all(f"SELECT cr.crop_name AS name, COUNT(*) AS value {tb} GROUP BY cr.crop_name ORDER BY value DESC", tbp)}}
