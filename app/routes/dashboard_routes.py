"""Dashboard APIs: real aggregates for the React dashboard (chart-ready JSON). Default period = current financial year to date.
Filters on every endpoint: farm_id, date_from/date_to (or financial_year), and where meaningful cycle_id / crop_id / block_id / season_id.
Each user only ever sees data of farms they may access, and only the sections their role permits (financial and inventory figures are owner/admin only)."""
from flask import Blueprint, g, request

from app.database.db_helpers import fetch_one
from app.middleware.authentication import jwt_required
from app.middleware.permissions import farm_permissions, farm_scope, permission_required, requested_farm_scope
from app.services import dashboard_service as ds
from app.services import finance_service as fin
from app.utils.responses import BadRequest, Forbidden, success
from app.utils.timeutil import now as nairobi_now

bp = Blueprint("dashboard", __name__, url_prefix="/api/v1/dashboard")


def _period():
    d_from, d_to, label = fin.resolve_period()
    if not d_from and not d_to:
        d_from, d_to, label = ds.default_period()
        default = True
    else:
        default = False
        d_to = d_to or None
    return d_from, d_to, {"date_from": d_from, "date_to": d_to, "financial_year": label, "default_period": default}


def _farms(perm):
    """Farms the caller may see for `perm`, narrowed by ?farm_id= (403 if outside the scope)."""
    return requested_farm_scope(perm)


def _only(farm_ids, perm):
    return [f for f in farm_ids if perm in farm_permissions(f)]


def _envelope(data, period, farm_ids, cycle_ids=None, message="Dashboard data retrieved"):
    return success({**data, "period": period, "scope": {"farm_ids": farm_ids, "cycle_filter_applied": cycle_ids is not None, "currency": "KES"}, "generated_at": nairobi_now()}, message)


def _cycles(farm_ids):
    return fin.cycle_filter(farm_ids)


@bp.get("/overview")
@jwt_required
@permission_required("dashboard.view")
def overview():
    """GET /api/v1/dashboard/overview  - farm overview: active farms, acreage under production, active cycles, crops cultivated, harvest for the period, items needing attention
    (records awaiting approval - visible to everyone with production access so the owner sees the backlog, low/expiring stock, overdue tasks, weather alerts, confirmed pest/disease) and - for owner/admin - the financial headline. Sections a role may not see are omitted."""
    farms = _farms("dashboard.view")
    d_from, d_to, period = _period()
    cycles = _cycles(farms)
    caps = {"approve": _only(farms, "production.view"), "inventory": _only(farms, "inventory.view"), "weather": _only(farms, "weather.view"), "scouting": _only(farms, "scouting.view"),
            "finance": _only(farms, "finance.view_summary")}
    managers = _only(farms, "tasks.manage")
    caps["tasks_all"] = managers
    caps["tasks_mine"] = [f for f in _only(farms, "tasks.view") if f not in managers]
    data = ds.overview(farms, d_from, d_to, cycles, caps)
    data["sections_omitted_for_your_role"] = [k for k, v in (("financial", caps["finance"]), ("inventory", caps["inventory"])) if not v]
    return _envelope(data, period, farms, cycles)


@bp.get("/production")
@jwt_required
@permission_required("dashboard.view")
def production():
    """GET /api/v1/dashboard/production  - activities completed/pending, by type and month, harvest by crop and by block, growth-stage distribution of open cycles, yield per acre, actual vs expected yield."""
    farms = _farms("production.view")
    d_from, d_to, period = _period()
    cycles = _cycles(farms)
    return _envelope(ds.production(farms, d_from, d_to, cycles), period, farms, cycles)


@bp.get("/inventory")
@jwt_required
@permission_required("dashboard.view")
def inventory():
    """GET /api/v1/dashboard/inventory (OWNER, ADMIN) - item count, stock value, low-stock and expiring items, consumption and purchase trends, value by category, top consumed items."""
    farms = _farms("inventory.view")
    d_from, d_to, period = _period()
    return _envelope(ds.inventory(farms, d_from, d_to), period, farms)


@bp.get("/financial")
@jwt_required
@permission_required("dashboard.view")
def financial():
    """GET /api/v1/dashboard/financial (OWNER, ADMIN) - production costs, operational expenses, revenue, gross and net profit, cost breakdown by category, revenue by source, profitability by crop, monthly series.
    With a cycle/crop/block/season filter overheads are excluded unless allocate_overheads=true."""
    farms = _farms("finance.view_summary")
    d_from, d_to, period = _period()
    cycles = _cycles(farms)
    return _envelope(ds.financial(farms, d_from, d_to, cycles, request.args.get("allocate_overheads", "").lower() == "true"), period, farms, cycles)


@bp.get("/harvest")
@jwt_required
@permission_required("dashboard.view")
def harvest():
    """GET /api/v1/dashboard/harvest - total harvested kg, by crop, monthly trend (per crop), quality grades and - for owner/admin only - sales performance (revenue, receivables, price per kg, sell-through, top customers)."""
    farms = _farms("harvest.view")
    d_from, d_to, period = _period()
    cycles = _cycles(farms)
    return _envelope(ds.harvest(farms, d_from, d_to, cycles, _only(farms, "sales.view")), period, farms, cycles)


@bp.get("/crop-performance")
@jwt_required
@permission_required("dashboard.view")
def crop_performance():
    """GET /api/v1/dashboard/crop-performance - yield per acre per cycle, actual vs expected, change versus the previous cycle of the same crop on the same block, comparison across blocks and crops.
    Cost columns are included for owner/admin only. (The period filters on the planting date.)"""
    farms = _farms("production.view")
    d_from, d_to, period = _period()
    if period["default_period"]:
        d_from = d_to = None                                                    # performance is cycle-based: default to every cycle
        period = {**period, "default_period": True, "date_from": None, "date_to": None, "financial_year": None}
    cycles = _cycles(farms)
    costs = bool(_only(farms, "finance.view_summary"))
    return _envelope(ds.crop_performance(farms, d_from, d_to, cycles, costs), period, farms, cycles)


@bp.get("/weather")
@jwt_required
@permission_required("dashboard.view")
def weather():
    """GET /api/v1/dashboard/weather - per farm: latest observed conditions, today's forecast, rain expected over 7 days, active alerts by severity, last 30 days of rainfall. Cached data only (no provider call)."""
    farms = _farms("weather.view")
    return _envelope(ds.weather(farms), {"date_from": None, "date_to": None, "financial_year": None, "default_period": False}, farms)


@bp.get("/crop-health")
@jwt_required
@permission_required("dashboard.view")
def crop_health():
    """GET /api/v1/dashboard/crop-health - scouting activity, pest and disease incidences, most affected crops, severity distribution, treatments (incl. pre-harvest intervals still running)."""
    farms = _farms("scouting.view")
    d_from, d_to, period = _period()
    cycles = _cycles(farms)
    return _envelope(ds.crop_health(farms, d_from, d_to, cycles), period, farms, cycles)
