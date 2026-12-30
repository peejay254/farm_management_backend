"""Reports: build a neutral dataset (sections of columns + rows + totals), then render it as JSON, CSV, Excel (XLSX) or PDF.
Spreadsheet-injection safe: any text cell that starts with = + - @ is stored as text (prefixed with an apostrophe), in CSV and XLSX alike."""
import csv
import io
import re
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

from flask import current_app, g

from app.database.db_helpers import fetch_all, fetch_one, in_clause
from app.services import dashboard_service as ds
from app.services import finance_service as fin
from app.utils.responses import APIError, ValidationError
from app.utils.timeutil import now as nairobi_now

MAX_PDF_ROWS = 5000
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


# ====================================================================== dataset helpers
def col(key, label, typ="text", width=None):
    return {"key": key, "label": label, "type": typ, "width": width}


def section(title, columns, rows, totals=None, note=None):
    return {"title": title, "columns": columns, "rows": rows, "totals": totals, "note": note}


def cap():
    return current_app.config.get("MAX_REPORT_ROWS", 50000)


def check_cap(rows):
    if len(rows) > cap():
        raise ValidationError(f"The report has more than {cap()} rows. Narrow it with date, farm, crop or cycle filters", [{"field": "filters", "message": "Too many rows"}])


def sum_cols(rows, keys):
    return {k: sum((Decimal(str(r[k])) for r in rows if r.get(k) is not None), Decimal(0)) for k in keys}


def where_in(col_name, ids):
    m, p = in_clause(ids)
    return f"{col_name} IN ({m})", list(p)


def cyc_filter(col_name, cycle_ids):
    if cycle_ids is None:
        return "", []
    m, p = in_clause(cycle_ids)
    return f" AND {col_name} IN ({m})", list(p)


def date_filter(col_name, d_from, d_to):
    sql, p = "", []
    if d_from:
        sql += f" AND {col_name} >= %s"; p.append(d_from)
    if d_to:
        sql += f" AND {col_name} <= %s"; p.append(d_to)
    return sql, p


def describe_filters(farm_ids, args, d_from, d_to, fy_label):
    out = []
    names = [r["farm_name"] for r in fetch_all(f"SELECT farm_name FROM farms WHERE farm_id IN ({in_clause(farm_ids)[0]}) ORDER BY farm_name", in_clause(farm_ids)[1])]
    out.append(("Farm(s)", ", ".join(names[:4]) + (f" (+{len(names) - 4} more)" if len(names) > 4 else "")))
    if args.get("crop_id"):
        r = fetch_one("SELECT crop_name FROM crops WHERE crop_id = %s", (args["crop_id"],)) if str(args["crop_id"]).isdigit() else None
        out.append(("Crop", r["crop_name"] if r else str(args["crop_id"])))
    if args.get("cycle_id"):
        r = fetch_one("SELECT cycle_name FROM production_cycles WHERE cycle_id = %s", (args["cycle_id"],))
        out.append(("Production cycle", (r or {}).get("cycle_name") or args["cycle_id"]))
    if args.get("block_id"):
        r = fetch_one("SELECT block_name FROM farm_blocks WHERE block_id = %s", (args["block_id"],))
        out.append(("Block", (r or {}).get("block_name") or args["block_id"]))
    if args.get("season_id"):
        r = fetch_one("SELECT season_name FROM seasons WHERE season_id = %s", (args["season_id"],))
        out.append(("Season", (r or {}).get("season_name") or args["season_id"]))
    if fy_label:
        out.append(("Financial year", f"{fy_label} ({d_from} to {d_to})"))
    elif d_from or d_to:
        out.append(("Period", f"{d_from or 'start'} to {d_to or 'today'}"))
    else:
        out.append(("Period", "All dates"))
    return out


def dataset(name, title, filters, sections, notes=None):
    return {"name": name, "title": title, "filters": filters, "sections": sections, "notes": notes or [], "generated_at": nairobi_now(),
            "generated_by": g.current_user["full_name"] if "current_user" in g else None}


# ====================================================================== report builders
# ctx = {"farms": [...], "d_from", "d_to", "cycles": [...]|None, "args": request args, "flags": {...}}
def production_report(ctx):
    w, p = where_in("p.farm_id", ctx["farms"])
    cs, cp = cyc_filter("p.cycle_id", ctx["cycles"])
    ds_, dp = date_filter("p.activity_date", ctx["d_from"], ctx["d_to"])
    st = ""
    if ctx["args"].get("status"):
        status = ctx["args"]["status"].upper()
        if status not in ("DRAFT", "SUBMITTED", "APPROVED", "REJECTED"):
            raise APIError("status must be DRAFT, SUBMITTED, APPROVED or REJECTED", status_code=400)
        st, sp = " AND p.approval_status = %s", [status]
    else:
        sp = []
    rows = fetch_all("SELECT p.activity_date AS date, f.farm_name AS farm, b.block_name AS block, cr.crop_name AS crop, c.cycle_name AS cycle, a.activity_name AS activity, p.activity_description AS description, "
                     "p.labour_used, p.labour_cost, p.equipment_cost, p.other_cost, COALESCE((SELECT SUM(i.total_cost) FROM production_record_inputs i WHERE i.record_id = p.record_id), 0) AS inputs_cost, "
                     "p.approval_status AS status, u.full_name AS recorded_by FROM production_records p JOIN production_cycles c ON c.cycle_id = p.cycle_id JOIN farms f ON f.farm_id = p.farm_id "
                     "JOIN farm_blocks b ON b.block_id = c.block_id JOIN crops cr ON cr.crop_id = c.crop_id JOIN activity_types a ON a.activity_type_id = p.activity_type_id JOIN users u ON u.user_id = p.recorded_by "
                     f"WHERE {w} AND p.deleted_at IS NULL{cs}{ds_}{st} ORDER BY p.activity_date, f.farm_name, c.cycle_name LIMIT %s", p + cp + dp + sp + [cap() + 1])
    check_cap(rows)
    for r in rows:
        r["total_cost"] = Decimal(r["labour_cost"]) + Decimal(r["equipment_cost"]) + Decimal(r["other_cost"]) + Decimal(r["inputs_cost"])
    appr = [r for r in rows if r["status"] == "APPROVED"]
    cols = [col("date", "Date", "date"), col("farm", "Farm"), col("block", "Block"), col("crop", "Crop"), col("cycle", "Cycle"), col("activity", "Activity"), col("description", "Description", "text", 3),
            col("labour_used", "Labour (person-days)", "qty"), col("labour_cost", "Labour cost", "money"), col("equipment_cost", "Equipment cost", "money"), col("other_cost", "Other cost", "money"),
            col("inputs_cost", "Inputs cost", "money"), col("total_cost", "Total cost", "money"), col("status", "Status"), col("recorded_by", "Recorded by")]
    tot = {"date": "Approved records total", **sum_cols(appr, ["labour_cost", "equipment_cost", "other_cost", "inputs_cost", "total_cost"])}
    by_act = {}
    for r in rows:
        a = by_act.setdefault(r["activity"], {"activity": r["activity"], "records": 0, "approved": 0, "approved_cost": Decimal(0)})
        a["records"] += 1
        if r["status"] == "APPROVED":
            a["approved"] += 1; a["approved_cost"] += r["total_cost"]
    s2 = section("Summary by activity", [col("activity", "Activity"), col("records", "Records", "int"), col("approved", "Approved", "int"), col("approved_cost", "Approved cost", "money")],
                 sorted(by_act.values(), key=lambda x: -x["records"]))
    counts = {s: sum(1 for r in rows if r["status"] == s) for s in ("DRAFT", "SUBMITTED", "APPROVED", "REJECTED")}
    return dataset("production", "Production Activities Report", ctx["filters"], [section("Production records", cols, rows, tot,
                   f"Records: {len(rows)} (approved {counts['APPROVED']}, submitted {counts['SUBMITTED']}, draft {counts['DRAFT']}, rejected {counts['REJECTED']}). Only approved records count towards costs."), s2])


def harvest_report(ctx):
    w, p = where_in("h.farm_id", ctx["farms"])
    cs, cp = cyc_filter("h.cycle_id", ctx["cycles"])
    ds_, dp = date_filter("h.harvest_date", ctx["d_from"], ctx["d_to"])
    show_sales = bool(ctx["flags"].get("sales"))
    rows = fetch_all("SELECT h.harvest_date AS date, h.farm_id, f.farm_name AS farm, b.block_name AS block, cr.crop_name AS crop, c.cycle_name AS cycle, h.quantity_harvested, h.unit, h.quantity_kg, h.grade_a_quantity, "
                     "h.grade_b_quantity, h.grade_c_quantity, h.rejected_quantity, h.saleable_quantity, "
                     "COALESCE((SELECT SUM(s.quantity_sold) FROM harvest_sales s WHERE s.harvest_id = h.harvest_id AND s.cancelled_at IS NULL), 0) AS sold, h.harvesting_labour_cost, u.full_name AS recorded_by "
                     "FROM harvest_records h JOIN production_cycles c ON c.cycle_id = h.cycle_id JOIN farms f ON f.farm_id = h.farm_id JOIN farm_blocks b ON b.block_id = c.block_id JOIN crops cr ON cr.crop_id = h.crop_id "
                     f"JOIN users u ON u.user_id = h.recorded_by WHERE {w} AND h.deleted_at IS NULL{cs}{ds_} ORDER BY h.harvest_date, f.farm_name LIMIT %s", p + cp + dp + [cap() + 1])
    check_cap(rows)
    allowed = set(ctx["flags"].get("sales_farms", []))
    for r in rows:
        r["available"] = r["saleable_quantity"] - r["sold"] if r["farm_id"] in allowed else None
        if r["farm_id"] not in allowed:
            r["sold"] = None
    cols = [col("date", "Date", "date"), col("farm", "Farm"), col("block", "Block"), col("crop", "Crop"), col("cycle", "Cycle"), col("quantity_harvested", "Quantity harvested", "qty"), col("unit", "Unit"),
            col("quantity_kg", "Weight (kg)", "qty"), col("grade_a_quantity", "Grade A", "qty"), col("grade_b_quantity", "Grade B", "qty"), col("grade_c_quantity", "Grade C", "qty"),
            col("rejected_quantity", "Rejected", "qty"), col("saleable_quantity", "Saleable", "qty")]
    if show_sales:
        cols += [col("sold", "Sold", "qty"), col("available", "Still available", "qty")]
    cols += [col("harvesting_labour_cost", "Harvest labour cost", "money"), col("recorded_by", "Recorded by")]
    tot = {"date": "Total", **sum_cols(rows, ["quantity_kg", "harvesting_labour_cost"])}
    by_crop = {}
    for r in rows:
        c = by_crop.setdefault(r["crop"], {"crop": r["crop"], "sessions": 0, "kg": Decimal(0), "labour": Decimal(0)})
        c["sessions"] += 1; c["kg"] += r["quantity_kg"]; c["labour"] += r["harvesting_labour_cost"]
    s2 = section("Summary by crop", [col("crop", "Crop"), col("sessions", "Harvest sessions", "int"), col("kg", "Weight (kg)", "qty"), col("labour", "Harvest labour cost", "money")], sorted(by_crop.values(), key=lambda x: -x["kg"]))
    return dataset("harvest", "Harvest Report", ctx["filters"], [section("Harvest records", cols, rows, tot, "Quantities are in each record's own unit; weight (kg) is normalised for comparison. Grade, rejected and saleable quantities use the record's unit."), s2])


def inventory_report(ctx):
    kind = (ctx["args"].get("type") or "stock").lower()
    if kind not in ("stock", "movements"):
        raise APIError("type must be 'stock' or 'movements'", status_code=400)
    w, p = where_in("i.farm_id", ctx["farms"])
    if kind == "stock":
        rows = fetch_all("SELECT f.farm_name AS farm, c.category_name AS category, i.item_name AS item, i.brand_name AS brand, i.unit_of_measure AS unit, i.current_quantity AS quantity, i.average_unit_cost AS avg_cost, "
                         "ROUND(i.current_quantity * i.average_unit_cost, 2) AS value, i.reorder_level, (i.current_quantity <= i.reorder_level) AS low_stock, i.expiry_date, DATEDIFF(i.expiry_date, CURDATE()) AS days_to_expiry, "
                         "i.storage_location AS location, i.status FROM inventory_items i JOIN farms f ON f.farm_id = i.farm_id JOIN inventory_categories c ON c.category_id = i.category_id "
                         f"WHERE {w} AND i.deleted_at IS NULL ORDER BY f.farm_name, c.category_name, i.item_name LIMIT %s", p + [cap() + 1])
        check_cap(rows)
        for r in rows:
            r["low_stock"] = bool(r["low_stock"])
        cols = [col("farm", "Farm"), col("category", "Category"), col("item", "Item"), col("brand", "Brand"), col("unit", "Unit"), col("quantity", "Quantity", "qty"), col("avg_cost", "Average unit cost", "money"),
                col("value", "Stock value", "money"), col("reorder_level", "Reorder level", "qty"), col("low_stock", "Low stock", "bool"), col("expiry_date", "Expiry date", "date"),
                col("days_to_expiry", "Days to expiry", "int"), col("location", "Storage location"), col("status", "Status")]
        cat = {}
        for r in rows:
            if r["status"] == "ACTIVE":
                c = cat.setdefault(r["category"], {"category": r["category"], "items": 0, "value": Decimal(0)}); c["items"] += 1; c["value"] += r["value"]
        return dataset("inventory", "Inventory Stock Report", ctx["filters"], [section("Stock on hand (as at " + str(nairobi_now().date()) + ")", cols, rows, {"farm": "Total value (active items)", **{"value": sum((r["value"] for r in rows if r["status"] == "ACTIVE"), Decimal(0))}}),
                                                                                  section("Value by category", [col("category", "Category"), col("items", "Items", "int"), col("value", "Stock value", "money")], sorted(cat.values(), key=lambda x: -x["value"]))])
    td, tp = date_filter("t.transaction_date", ctx["d_from"], ctx["d_to"])
    cs, cp = cyc_filter("t.cycle_id", ctx["cycles"])
    w2, p2 = where_in("t.farm_id", ctx["farms"])
    rows = fetch_all("SELECT t.transaction_date AS date, f.farm_name AS farm, i.item_name AS item, i.unit_of_measure AS unit, t.transaction_type AS type, t.quantity_delta AS quantity, t.unit_cost, t.total_cost, "
                     "s.supplier_name AS supplier, t.reference_number AS reference, c.cycle_name AS cycle, t.adjustment_reason AS reason, u.full_name AS recorded_by, t.remarks "
                     "FROM inventory_transactions t JOIN inventory_items i ON i.item_id = t.item_id JOIN farms f ON f.farm_id = t.farm_id JOIN users u ON u.user_id = t.recorded_by "
                     "LEFT JOIN suppliers s ON s.supplier_id = t.supplier_id LEFT JOIN production_cycles c ON c.cycle_id = t.cycle_id "
                     f"WHERE {w2}{td}{cs} ORDER BY t.transaction_date, t.created_at LIMIT %s", p2 + tp + cp + [cap() + 1])
    check_cap(rows)
    cols = [col("date", "Date", "date"), col("farm", "Farm"), col("item", "Item"), col("unit", "Unit"), col("type", "Type"), col("quantity", "Quantity (+in / -out)", "qty"), col("unit_cost", "Unit cost", "money"),
            col("total_cost", "Total cost", "money"), col("supplier", "Supplier"), col("reference", "Reference"), col("cycle", "Cycle"), col("reason", "Adjustment reason"), col("recorded_by", "Recorded by"), col("remarks", "Remarks", "text", 3)]
    bt = {}
    for r in rows:
        b = bt.setdefault(r["type"], {"type": r["type"], "movements": 0, "value": Decimal(0)}); b["movements"] += 1; b["value"] += r["total_cost"]
    return dataset("inventory", "Inventory Movements Report", ctx["filters"], [section("Stock movements", cols, rows), section("Totals by type", [col("type", "Type"), col("movements", "Movements", "int"), col("value", "Value", "money")], list(bt.values()))])


def expenses_report(ctx):
    w, p = where_in("e.farm_id", ctx["farms"])
    cs, cp = cyc_filter("e.cycle_id", ctx["cycles"])
    ds_, dp = date_filter("e.payment_date", ctx["d_from"], ctx["d_to"])
    extra, ep = "", []
    if ctx["args"].get("category"):
        extra, ep = " AND ec.category_code = %s", [ctx["args"]["category"].upper()[:30]]
    if ctx["args"].get("type"):
        t = ctx["args"]["type"].upper()
        if t not in ("DIRECT", "OVERHEAD"):
            raise APIError("type must be DIRECT or OVERHEAD", status_code=400)
        extra += " AND e.expense_type = %s"; ep.append(t)
    rows = fetch_all("SELECT e.payment_date AS date, f.farm_name AS farm, e.expense_type AS type, ec.category_name AS category, e.expense_description AS description, c.cycle_name AS cycle, b.block_name AS block, "
                     "e.amount, e.payment_method AS method, e.reference_number AS reference, u.full_name AS recorded_by FROM farm_expenses e JOIN farms f ON f.farm_id = e.farm_id "
                     "JOIN expense_categories ec ON ec.category_id = e.category_id JOIN users u ON u.user_id = e.recorded_by LEFT JOIN production_cycles c ON c.cycle_id = e.cycle_id LEFT JOIN farm_blocks b ON b.block_id = e.block_id "
                     f"WHERE {w} AND e.deleted_at IS NULL{cs}{ds_}{extra} ORDER BY e.payment_date, f.farm_name LIMIT %s", p + cp + dp + ep + [cap() + 1])
    check_cap(rows)
    cols = [col("date", "Date", "date"), col("farm", "Farm"), col("type", "Type"), col("category", "Category"), col("description", "Description", "text", 3), col("cycle", "Cycle"), col("block", "Block"),
            col("amount", "Amount (KES)", "money"), col("method", "Payment method"), col("reference", "Reference"), col("recorded_by", "Recorded by")]
    by_cat = {}
    for r in rows:
        c = by_cat.setdefault((r["category"], r["type"]), {"category": r["category"], "type": r["type"], "count": 0, "amount": Decimal(0)}); c["count"] += 1; c["amount"] += r["amount"]
    return dataset("expenses", "Farm Expenses Report", ctx["filters"], [section("Expenses", cols, rows, {"date": "Total", **sum_cols(rows, ["amount"])},
                   "Purchases of inventory items are not expenses until the stock is used (see the profitability report). DIRECT = attributed to a cycle; OVERHEAD = general farm cost."),
                   section("Summary by category", [col("category", "Category"), col("type", "Type"), col("count", "Entries", "int"), col("amount", "Amount (KES)", "money")], sorted(by_cat.values(), key=lambda x: -x["amount"]))])


def revenue_report(ctx):
    w, p = where_in("r.farm_id", ctx["farms"])
    cs, cp = cyc_filter("r.cycle_id", ctx["cycles"])
    ds_, dp = date_filter("r.transaction_date", ctx["d_from"], ctx["d_to"])
    rows = fetch_all("SELECT r.transaction_date AS date, f.farm_name AS farm, r.revenue_source AS source, r.description, c.cycle_name AS cycle, r.quantity, r.unit_price, r.total_amount AS amount, r.payment_status AS payment, "
                     "u.full_name AS recorded_by FROM farm_revenue r JOIN farms f ON f.farm_id = r.farm_id JOIN users u ON u.user_id = r.recorded_by LEFT JOIN production_cycles c ON c.cycle_id = r.cycle_id "
                     f"WHERE {w} AND r.deleted_at IS NULL{cs}{ds_} ORDER BY r.transaction_date, f.farm_name LIMIT %s", p + cp + dp + [cap() + 1])
    check_cap(rows)
    cols = [col("date", "Date", "date"), col("farm", "Farm"), col("source", "Source"), col("description", "Description", "text", 3), col("cycle", "Cycle"), col("quantity", "Quantity", "qty"),
            col("unit_price", "Unit price", "money"), col("amount", "Amount (KES)", "money"), col("payment", "Payment status"), col("recorded_by", "Recorded by")]
    by_src = {}
    for r in rows:
        c = by_src.setdefault(r["source"], {"source": r["source"], "count": 0, "amount": Decimal(0)}); c["count"] += 1; c["amount"] += r["amount"]
    return dataset("revenue", "Farm Revenue Report", ctx["filters"], [section("Revenue", cols, rows, {"date": "Total", **sum_cols(rows, ["amount"])}),
                   section("Summary by source", [col("source", "Source"), col("count", "Entries", "int"), col("amount", "Amount (KES)", "money")], sorted(by_src.values(), key=lambda x: -x["amount"]))])


def _pl_rows(s):
    return [{"line": "Revenue", "amount": s["revenue"]["total"], "pct": None}, {"line": "Direct production costs", "amount": s["direct_costs"]["total"], "pct": fin.pct(s["direct_costs"]["total"], s["revenue"]["total"])},
            {"line": "Gross profit (revenue - direct costs)", "amount": s["gross_profit"], "pct": s["gross_margin_pct"]}, {"line": "Farm overheads", "amount": s["overheads"]["total"], "pct": fin.pct(s["overheads"]["total"], s["revenue"]["total"])},
            {"line": "Net profit (gross profit - overheads)", "amount": s["net_profit"], "pct": s["net_margin_pct"]}, {"line": "Receivables still outstanding", "amount": s["revenue"]["receivables_outstanding"], "pct": None}]


def profitability_report(ctx):
    season = ctx["args"].get("season_id")
    data = fin.crop_profitability(ctx["farms"], ctx["d_from"], ctx["d_to"], season)
    cycles = [c for c in data["by_cycle"] if ctx["cycles"] is None or c["cycle_id"] in set(ctx["cycles"])]
    check_cap(cycles)
    cols = [col("planting_date", "Planted", "date"), col("crop_name", "Crop"), col("block_name", "Block"), col("cycle_name", "Cycle"), col("cycle_status", "Status"), col("planted_area", "Area (acres)", "qty"),
            col("actual_yield_kg", "Harvest (kg)", "qty"), col("yield_kg_per_acre", "Yield (kg/acre)", "qty"), col("total_cost", "Direct cost", "money"), col("total_revenue", "Revenue", "money"),
            col("gross_profit", "Gross profit", "money"), col("gross_margin_pct", "Gross margin %", "pct"), col("cost_per_acre", "Cost / acre", "money"), col("revenue_per_acre", "Revenue / acre", "money"), col("cost_per_kg", "Cost / kg", "money")]
    tc, tr = sum((Decimal(c["total_cost"]) for c in cycles), Decimal(0)), sum((Decimal(c["total_revenue"]) for c in cycles), Decimal(0))
    tot = {"planting_date": "Total", **sum_cols(cycles, ["planted_area", "actual_yield_kg", "total_cost", "total_revenue", "gross_profit"]), "gross_margin_pct": fin.pct(tr - tc, tr)}
    by_crop = [c for c in data["by_crop"] if ctx["cycles"] is None or any(x["crop_id"] == c["crop_id"] for x in cycles)]
    s2 = section("Profitability by crop (gross)", [col("crop_name", "Crop"), col("cycles", "Cycles", "int"), col("planted_area", "Area (acres)", "qty"), col("actual_yield_kg", "Harvest (kg)", "qty"), col("total_cost", "Direct cost", "money"),
                                                  col("total_revenue", "Revenue", "money"), col("gross_profit", "Gross profit", "money"), col("gross_margin_pct", "Gross margin %", "pct"), col("cost_per_kg", "Cost / kg", "money"),
                                                  col("yield_vs_expected_pct", "Yield vs expected %", "pct")], by_crop)
    summ = fin.summary(ctx["farms"], ctx["d_from"], ctx["d_to"], ctx["cycles"], bool(ctx["args"].get("allocate_overheads")))
    s3 = section("Cost breakdown by category (period)", [col("category_name", "Category"), col("amount", "Amount (KES)", "money"), col("percent", "% of direct costs", "pct")], summ["direct_costs"]["by_category"])
    s4 = section("Profit and loss for the period (net profit after overheads)", [col("line", "Line"), col("amount", "Amount (KES)", "money"), col("pct", "% of revenue", "pct")], _pl_rows(summ), None, summ["overheads"]["note"])
    return dataset("profitability", "Profitability Report", ctx["filters"], [section("Cycle profitability (gross profit = revenue - direct costs)", cols, cycles, tot,
                   "Cycles planted in the period. Net profit also deducts farm overheads, which are period costs - see the profit and loss section."), s2, s3, s4])


def crop_performance_report(ctx):
    data = ds.crop_performance(ctx["farms"], ctx["d_from"], ctx["d_to"], ctx["cycles"], bool(ctx["flags"].get("finance")))
    check_cap(data["cycles"])
    cols = [col("crop_name", "Crop"), col("block_name", "Block"), col("cycle_name", "Cycle"), col("planting_date", "Planted", "date"), col("cycle_status", "Status"), col("planted_area", "Area (acres)", "qty"),
            col("actual_yield_kg", "Harvest (kg)", "qty"), col("yield_kg_per_acre", "Yield (kg/acre)", "qty"), col("expected_kg", "Expected (kg)", "qty"), col("actual_vs_expected_pct", "Actual vs expected %", "pct"),
            col("previous_cycle_yield_kg_per_acre", "Previous cycle (kg/acre)", "qty"), col("change_vs_previous_cycle_pct", "Change vs previous %", "pct")]
    return dataset("crop-performance", "Crop Performance Report", ctx["filters"], [
        section("Cycles", cols, data["cycles"], None, "Previous-cycle comparison is against the previous cycle of the same crop on the same block."),
        section("By crop", [col("crop_name", "Crop"), col("cycles", "Cycles", "int"), col("planted_acres", "Area (acres)", "qty"), col("harvest_kg", "Harvest (kg)", "qty"), col("avg_yield_kg_per_acre", "Avg yield (kg/acre)", "qty"),
                            col("yield_vs_expected_pct", "Yield vs expected %", "pct")], data["by_crop"]),
        section("Block comparison", [col("crop_name", "Crop"), col("block_name", "Block"), col("cycles", "Cycles", "int"), col("avg_yield_kg_per_acre", "Avg yield (kg/acre)", "qty")], data["block_comparison"])])


def farm_summary_report(ctx):
    farms, d_from, d_to, cycles, flags = ctx["farms"], ctx["d_from"], ctx["d_to"], ctx["cycles"], ctx["flags"]
    fm, fids = in_clause(farms)
    rows = fetch_all(f"SELECT f.farm_name, f.farm_code, co.county_name AS county, f.total_acreage, (SELECT COUNT(*) FROM farm_blocks b WHERE b.farm_id = f.farm_id AND b.deleted_at IS NULL) AS blocks, "
                     "(SELECT COALESCE(SUM(c.planted_area),0) FROM production_cycles c WHERE c.farm_id = f.farm_id AND c.deleted_at IS NULL AND c.cycle_status IN ('ACTIVE','HARVESTING')) AS acres_under_production, "
                     "(SELECT COUNT(*) FROM production_cycles c WHERE c.farm_id = f.farm_id AND c.deleted_at IS NULL AND c.cycle_status IN ('ACTIVE','HARVESTING')) AS active_cycles, "
                     "(SELECT COUNT(*) FROM farm_users u WHERE u.farm_id = f.farm_id AND u.status = 'ACTIVE') AS users "
                     f"FROM farms f LEFT JOIN counties co ON co.county_id = f.county_id WHERE f.farm_id IN ({fm}) AND f.deleted_at IS NULL ORDER BY f.farm_name", fids)
    secs = [section("Farms", [col("farm_name", "Farm"), col("farm_code", "Code"), col("county", "County"), col("total_acreage", "Total acreage", "qty"), col("blocks", "Blocks", "int"),
                              col("acres_under_production", "Acres under production", "qty"), col("active_cycles", "Active cycles", "int"), col("users", "Users", "int")], rows,
                    {"farm_name": "Total", **sum_cols(rows, ["total_acreage", "acres_under_production", "active_cycles"])})]
    prod = ds.production(farms, d_from, d_to, cycles)
    a = prod["activities"]
    secs.append(section("Production activities in the period", [col("measure", "Measure"), col("value", "Value", "int")],
                        [{"measure": "Completed (approved)", "value": a["completed"]}, {"measure": "Pending (draft + submitted)", "value": a["pending"]}, {"measure": "Awaiting approval", "value": a["awaiting_approval"]}, {"measure": "Rejected", "value": a["rejected"]}]))
    hv = ds.harvest(farms, d_from, d_to, cycles, [])
    secs.append(section("Harvest by crop", [col("name", "Crop"), col("sessions", "Harvest sessions", "int"), col("value", "Weight (kg)", "qty")], hv["harvest_by_crop_kg"], {"name": "Total", "value": hv["totals"]["total_harvested_kg"]}))
    if flags.get("finance"):
        s = fin.summary(flags["finance"], d_from, d_to, cycles, False)
        secs.append(section("Financial summary (KES)", [col("line", "Line"), col("amount", "Amount (KES)", "money"), col("pct", "% of revenue", "pct")], _pl_rows(s)))
        secs.append(section("Profitability by crop (period)", [col("crop_name", "Crop"), col("revenue", "Revenue", "money"), col("direct_costs", "Direct costs", "money"), col("gross_profit", "Gross profit", "money"),
                                                               col("gross_margin_pct", "Gross margin %", "pct")], ds.profitability_by_crop(flags["finance"], d_from, d_to, cycles)))
    if flags.get("inventory"):
        inv = ds.inventory(flags["inventory"], d_from, d_to)
        t = inv["totals"]
        secs.append(section("Inventory", [col("measure", "Measure"), col("value", "Value", "money")], [{"measure": "Active items", "value": t["total_items"]}, {"measure": "Stock value (KES)", "value": t["inventory_value"]},
                                                                                                       {"measure": "Low-stock items", "value": t["low_stock_items"]}, {"measure": f"Expiring within {t['expiry_alert_days']} days", "value": t["expiring_items"]}]))
    ch = ds.crop_health(farms, d_from, d_to, cycles)
    s = ch["scouting"]
    secs.append(section("Crop health", [col("measure", "Measure"), col("value", "Value", "int")], [{"measure": "Scouting records", "value": s["records"]}, {"measure": "Clean rounds", "value": s["clean_rounds"]}, {"measure": "Findings", "value": s["findings"]},
                                                                                                  {"measure": "Confirmed findings", "value": s["confirmed"]}, {"measure": "Treatments recorded", "value": ch["treatments"]["total"]},
                                                                                                  {"measure": "Pre-harvest intervals still running", "value": ch["treatments"]["pre_harvest_intervals_running"]}]))
    return dataset("farm-summary", "Farm Summary Report", ctx["filters"], secs)


# ====================================================================== rendering
TYPE_FMT = {"money": "#,##0.00", "qty": "#,##0.###", "pct": "0.00", "int": "0", "date": "yyyy-mm-dd"}


def safe_text(v):
    """Neutralise spreadsheet formulas in user-supplied text."""
    if isinstance(v, str) and v.startswith(FORMULA_START):
        return "'" + v
    return v


def _plain(v, typ):
    """Value as a plain string for CSV / PDF."""
    if v is None:
        return ""
    if typ == "bool":
        return "Yes" if v else "No"
    if isinstance(v, (datetime,)):
        return v.strftime("%Y-%m-%d %H:%M")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, (Decimal, float, int)) and not isinstance(v, bool):
        d = Decimal(str(v))
        if typ == "money" or typ == "pct":
            return str(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        if typ == "qty":
            s = format(d.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP).normalize(), "f")
            return s
        return str(int(d)) if typ == "int" else str(d)
    return str(v)


def _cell(v, typ):
    if v is None or (typ == "text" and v == ""):
        return ""
    if typ == "bool":
        return "Yes" if v else "No"
    return v


def to_json(ds_):
    return {"report": ds_["name"], "title": ds_["title"], "filters": [{"label": a, "value": b} for a, b in ds_["filters"]], "generated_at": ds_["generated_at"], "generated_by": ds_["generated_by"], "notes": ds_["notes"],
            "sections": [{"title": s["title"], "note": s["note"], "columns": [{k: c[k] for k in ("key", "label", "type")} for c in s["columns"]], "rows": s["rows"], "totals": s["totals"]} for s in ds_["sections"]]}


def to_csv(ds_):
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow([safe_text(ds_["title"])])
    for a, b in ds_["filters"]:
        w.writerow([a, safe_text(b)])
    w.writerow(["Generated", f"{ds_['generated_at']:%Y-%m-%d %H:%M} (Africa/Nairobi)", safe_text(ds_["generated_by"] or "")])
    for s in ds_["sections"]:
        w.writerow([])
        if s["title"]:
            w.writerow([safe_text(s["title"])])
        w.writerow([safe_text(c["label"]) for c in s["columns"]])
        for r in s["rows"]:
            w.writerow([safe_text(_plain(r.get(c["key"]), c["type"])) for c in s["columns"]])
        if s["totals"]:
            w.writerow([safe_text(_plain(s["totals"].get(c["key"]), c["type"])) for c in s["columns"]])
        if s["note"]:
            w.writerow([safe_text(s["note"])])
    return ("\ufeff" + out.getvalue()).encode("utf-8")                        # BOM so Excel opens UTF-8 correctly


def to_xlsx(ds_):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    wb.remove(wb.active)
    wb.properties.creator = "Farm Management System"
    wb.properties.title = ds_["title"]
    head_fill, head_font = PatternFill("solid", fgColor="2E7D32"), Font(bold=True, color="FFFFFF")
    thin = Side(style="thin", color="CCCCCC")
    used = set()
    for s in ds_["sections"]:
        base = re.sub(r"[\[\]:*?/\\]", " ", (s["title"] or "Report"))[:28].strip() or "Report"
        name, n = base, 2
        while name.lower() in used:
            name = f"{base[:26]} {n}"; n += 1
        used.add(name.lower())
        ws = wb.create_sheet(name)
        ws["A1"] = safe_text(ds_["title"]); ws["A1"].font = Font(bold=True, size=14)
        ws["A2"] = safe_text("; ".join(f"{a}: {b}" for a, b in ds_["filters"]))
        ws["A3"] = f"Generated {ds_['generated_at']:%Y-%m-%d %H:%M} (Africa/Nairobi)" + (f" by {safe_text(ds_['generated_by'])}" if ds_["generated_by"] else "")
        if s["title"]:
            ws["A4"] = safe_text(s["title"]); ws["A4"].font = Font(bold=True, size=11)
        hr = 5
        for j, c in enumerate(s["columns"], 1):
            cell = ws.cell(hr, j, safe_text(c["label"]))
            cell.fill, cell.font, cell.alignment = head_fill, head_font, Alignment(wrap_text=True, vertical="center")
        for i, r in enumerate(s["rows"], hr + 1):
            for j, c in enumerate(s["columns"], 1):
                v = _cell(r.get(c["key"]), c["type"])
                if isinstance(v, Decimal):
                    v = float(v)
                cell = ws.cell(i, j, safe_text(v) if isinstance(v, str) else v)
                if isinstance(v, str):
                    cell.data_type = "s"                                              # never interpret user text as a formula
                if c["type"] in TYPE_FMT and not isinstance(v, str):
                    cell.number_format = TYPE_FMT[c["type"]]
        last = hr + len(s["rows"])
        if s["totals"]:
            last += 1
            for j, c in enumerate(s["columns"], 1):
                v = s["totals"].get(c["key"])
                if isinstance(v, Decimal):
                    v = float(v)
                cell = ws.cell(last, j, safe_text(v) if isinstance(v, str) else v)
                cell.font, cell.border = Font(bold=True), Border(top=Side(style="medium"))
                if isinstance(v, str):
                    cell.data_type = "s"
                elif c["type"] in TYPE_FMT:
                    cell.number_format = TYPE_FMT[c["type"]]
        if s["note"]:
            ws.cell(last + 2, 1, safe_text(s["note"])).font = Font(italic=True, color="555555")
        for j, c in enumerate(s["columns"], 1):
            longest = max([len(str(c["label"]))] + [len(str(_plain(r.get(c["key"]), c["type"]))) for r in s["rows"][:200]])
            ws.column_dimensions[get_column_letter(j)].width = min(max(10, longest + 2), 45 if c.get("width") != 3 else 60)
        ws.freeze_panes = ws.cell(hr + 1, 1)
        if s["rows"]:
            ws.auto_filter.ref = f"A{hr}:{get_column_letter(len(s['columns']))}{hr + len(s['rows'])}"
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def to_pdf(ds_):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape
    total_rows = sum(len(s["rows"]) for s in ds_["sections"])
    if total_rows > MAX_PDF_ROWS:
        raise ValidationError(f"A PDF can hold at most {MAX_PDF_ROWS} rows (this report has {total_rows}). Export CSV or Excel instead, or narrow the filters", [{"field": "format", "message": "Too many rows for PDF"}])
    bio = io.BytesIO()
    doc = SimpleDocTemplate(bio, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm, topMargin=14 * mm, bottomMargin=14 * mm, title=ds_["title"], author="Farm Management System")
    st = getSampleStyleSheet()
    small = ParagraphStyle("small", parent=st["BodyText"], fontSize=6.6, leading=8)
    cellr = ParagraphStyle("cellr", parent=small, alignment=2)
    head = ParagraphStyle("head", parent=small, textColor=colors.white, fontName="Helvetica-Bold")
    esc = lambda v: escape(str(v))
    story = [Paragraph(esc(ds_["title"]), st["Title"])]
    story.append(Paragraph(esc(" | ".join(f"{a}: {b}" for a, b in ds_["filters"])), st["BodyText"]))
    story.append(Paragraph(esc(f"Generated {ds_['generated_at']:%Y-%m-%d %H:%M} (Africa/Nairobi)" + (f" by {ds_['generated_by']}" if ds_["generated_by"] else "")), small))
    width = landscape(A4)[0] - 24 * mm
    for s in ds_["sections"]:
        story.append(Spacer(1, 8))
        if s["title"]:
            story.append(Paragraph(esc(s["title"]), st["Heading3"]))
        weights = [3.2 if c.get("width") == 3 else 2.0 if c["type"] == "text" else 1.15 if c["type"] in ("money", "qty", "pct", "int") else 1.2 for c in s["columns"]]
        widths = [width * w / sum(weights) for w in weights]
        data = [[Paragraph(esc(c["label"]), head) for c in s["columns"]]]
        for r in s["rows"]:
            data.append([Paragraph(esc(_plain(r.get(c["key"]), c["type"])[:240]), small if c["type"] in ("text", "date", "bool") else cellr) for c in s["columns"]])
        span_to = 0
        if s["totals"]:
            first_num = next((i for i, c in enumerate(s["columns"]) if c["type"] in ("money", "qty", "pct", "int")), len(s["columns"]))
            span_to = max(1, first_num) if isinstance(s["totals"].get(s["columns"][0]["key"]), str) else 0     # the label spans the leading text columns
            tot_cells = []
            for i, c in enumerate(s["columns"]):
                if span_to and 0 < i < span_to:
                    tot_cells.append("")
                else:
                    tot_cells.append(Paragraph("<b>" + esc(_plain(s["totals"].get(c["key"]), c["type"])) + "</b>", small if c["type"] in ("text", "date") else cellr))
            data.append(tot_cells)
        if len(data) == 1:
            story.append(Paragraph("No records match the selected filters.", st["BodyText"]))
            continue
        t = Table(data, colWidths=widths, repeatRows=1)
        style = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2E7D32")), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CCCCCC")),
                 ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F8F4")]), ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
        if s["totals"]:
            style += [("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#E8F5E9")), ("LINEABOVE", (0, -1), (-1, -1), 1, colors.black)]
            if span_to > 1:
                style.append(("SPAN", (0, -1), (span_to - 1, -1)))
        t.setStyle(TableStyle(style))
        story.append(t)
        if s["note"]:
            story.append(Spacer(1, 3)); story.append(Paragraph("<i>" + esc(s["note"]) + "</i>", small))

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.drawString(12 * mm, 8 * mm, f"Farm Management System - {ds_['title']}")
        canvas.drawRightString(landscape(A4)[0] - 12 * mm, 8 * mm, f"Page {d.page}")
        canvas.restoreState()
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return bio.getvalue()


RENDERERS = {"csv": (to_csv, "text/csv; charset=utf-8", "csv"), "xlsx": (to_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"), "pdf": (to_pdf, "application/pdf", "pdf")}
