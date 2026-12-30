"""Reports with JSON, CSV, Excel (XLSX) and PDF output.

GET /api/v1/reports/{production|harvest|inventory|expenses|revenue|profitability|crop-performance|farm-summary}?format=json|csv|xlsx|pdf
Filters: farm_id, crop_id, cycle_id, block_id, season_id, date_from/date_to or financial_year (plus status / type / category on some reports).
OWNER and ADMIN only (permissions reports.view for JSON, reports.export for files); each report also needs the permission of the data it shows, and covers only the caller's farms.
File exports are written to the audit log."""
from flask import Blueprint, Response, g, request

from app.database.db_helpers import transaction
from app.middleware.authentication import jwt_required
from app.middleware.permissions import farm_permissions, farm_scope, permission_required
from app.services import finance_service as fin
from app.services import report_service as rs
from app.services.audit_service import log_audit
from app.utils.responses import BadRequest, Forbidden, success
from app.utils.timeutil import now as nairobi_now
from app.utils.validators import validate_uuid_arg

bp = Blueprint("reports", __name__, url_prefix="/api/v1/reports")

# name -> (builder, permission on the data, title, description, extra filters)
REPORTS = {
    "production": (rs.production_report, "production.view", "Production Activities Report", "Production records with labour, equipment, other and input costs; summary by activity.", ["status"]),
    "harvest": (rs.harvest_report, "harvest.view", "Harvest Report", "Harvest sessions with grades, rejects, sales position and labour; summary by crop.", []),
    "inventory": (rs.inventory_report, "inventory.view", "Inventory Report", "Stock on hand and value (type=stock, default) or stock movements in the period (type=movements).", ["type"]),
    "expenses": (rs.expenses_report, "expenses.view", "Farm Expenses Report", "Direct and overhead expenses with totals by category.", ["category", "type"]),
    "revenue": (rs.revenue_report, "revenue.view", "Farm Revenue Report", "Crop sales and other income with totals by source.", []),
    "profitability": (rs.profitability_report, "finance.view_summary", "Profitability Report", "Cycle and crop profitability (gross), cost breakdown, and the profit and loss for the period (net).", ["allocate_overheads"]),
    "crop-performance": (rs.crop_performance_report, "production.view", "Crop Performance Report", "Yield per acre, actual vs expected, change vs previous cycle, block comparison.", []),
    "farm-summary": (rs.farm_summary_report, "dashboard.view", "Farm Summary Report", "One-page summary: farms, production, harvest, finances, inventory, crop health.", []),
}
FORMATS = ("json", "csv", "xlsx", "pdf")
COMMON_FILTERS = ["farm_id", "crop_id", "cycle_id", "block_id", "season_id", "date_from", "date_to", "financial_year"]


@bp.get("")
@jwt_required
@permission_required("reports.view")
def catalogue():
    """GET /api/v1/reports -> the reports available to you, their formats and filters"""
    mine = []
    for name, (_, perm, title, desc, extra) in REPORTS.items():
        if any(perm in farm_permissions(f) and "reports.view" in farm_permissions(f) for f in farm_scope("reports.view")):
            mine.append({"name": name, "title": title, "description": desc, "url": f"/api/v1/reports/{name}", "formats": list(FORMATS), "filters": COMMON_FILTERS + extra})
    return success(mine, "Reports retrieved")


def _make(name):
    builder, perm, title, desc, extra = REPORTS[name]

    @bp.get(f"/{name}", endpoint=f"report_{name.replace('-', '_')}")
    @jwt_required
    @permission_required("reports.view")
    def _report():
        fmt = request.args.get("format", "json").lower()
        if fmt not in FORMATS:
            raise BadRequest("format must be one of: " + ", ".join(FORMATS))
        need = "reports.view" if fmt == "json" else "reports.export"
        farms = [f for f in farm_scope(need) if perm in farm_permissions(f)]
        if not farms:
            raise Forbidden("Your role cannot run this report" + ("" if fmt == "json" else " in this format"))
        if request.args.get("farm_id"):
            fid = validate_uuid_arg(request.args["farm_id"], "farm_id")
            if fid not in farms:
                raise Forbidden("You do not have access to this farm for this report")
            farms = [fid]
        d_from, d_to, fy = fin.resolve_period()
        cycles = fin.cycle_filter(farms)
        args = {k: v for k, v in request.args.items()}
        ctx = {"farms": farms, "d_from": d_from, "d_to": d_to, "cycles": cycles, "args": args,
               "filters": rs.describe_filters(farms, args, d_from, d_to, fy),
               "flags": {"sales": any("sales.view" in farm_permissions(f) for f in farms), "sales_farms": [f for f in farms if "sales.view" in farm_permissions(f)],
                         "finance": [f for f in farms if "finance.view_summary" in farm_permissions(f)], "inventory": [f for f in farms if "inventory.view" in farm_permissions(f)]}}
        data = builder(ctx)
        if fmt == "json":
            return success(rs.to_json(data), f"{title} generated")
        render, mime, ext = rs.RENDERERS[fmt]
        body = render(data)
        with transaction():
            log_audit("EXPORT", "reports", name, new={"format": fmt, "filters": {k: v for k, v in args.items() if k != "format"}, "rows": sum(len(s["rows"]) for s in data["sections"]), "bytes": len(body)})
        resp = Response(body, mimetype=mime)
        resp.headers["Content-Disposition"] = f'attachment; filename="{name}_{nairobi_now():%Y%m%d_%H%M}.{ext}"'
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        return resp
    _report.__doc__ = f"GET /api/v1/reports/{name}?format=json|csv|xlsx|pdf&farm_id=&crop_id=&cycle_id=&block_id=&season_id=&date_from=&date_to=&financial_year= - {desc}"


for _n in REPORTS:
    _make(_n)
