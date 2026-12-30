"""Weather: current conditions, 7-day forecast, history, alerts, refresh, and the weather experienced by a production cycle.
Data comes from a weather provider (Open-Meteo by default) and is cached in MySQL. Observations and forecasts are always labelled and never mixed."""
from datetime import date, datetime, timedelta

from flask import Blueprint, request

from app.database.db_helpers import fetch_all, fetch_one, paginate
from app.middleware.authentication import jwt_required
from app.middleware.permissions import require_entity_permission, require_farm_permission
from app.services import weather_service as ws
from app.services.audit_service import log_audit
from app.utils.responses import BadRequest, NotFound, APIError, success
from app.utils.validators import parse_date_arg, parse_enum_arg, validate_uuid_arg
from app.utils.timeutil import today as nairobi_today

bp = Blueprint("weather", __name__, url_prefix="/api/v1")


def _location(farm_id):
    farm_id = validate_uuid_arg(farm_id, "farm_id")
    require_farm_permission(farm_id, "weather.view")
    loc_id = validate_uuid_arg(request.args["location_id"], "location_id") if request.args.get("location_id") else None
    return farm_id, ws.primary_location(farm_id, loc_id)


def _loc_info(loc):
    return {"location_id": loc["location_id"], "location_name": loc["location_name"], "latitude": loc["latitude"], "longitude": loc["longitude"], "altitude": loc["altitude"]}


def _cache_note(location, refreshed, error):
    last = fetch_one("SELECT MAX(fetched_at) AS f, TIMESTAMPDIFF(MINUTE, MAX(fetched_at), NOW()) AS m FROM weather_forecasts WHERE location_id = %s", (location["location_id"],))
    return {"fetched_at": last["f"], "cache_age_minutes": last["m"], "refreshed_now": refreshed, "stale": bool(error), "provider_error": error}


@bp.get("/weather/current/<farm_id>")
@jwt_required
def current(farm_id):
    """GET /api/v1/weather/current/{farm_id}[?location_id=]  (OWNER, ADMIN, AGRONOMIST of the farm)
    Latest OBSERVED conditions for the farm's GPS point, plus today's FORECAST. Served from the MySQL cache; refreshed automatically when older than
    `weather_cache_minutes` (default 60). If the provider is unreachable the cached data is returned with stale=true; with no cache the answer is 503 (nothing is invented)."""
    farm_id, loc = _location(farm_id)
    refreshed, err = ws.ensure_fresh(loc)
    obs = fetch_one("SELECT observation_datetime, temperature, rainfall, humidity, wind_speed, wind_direction, data_source, created_at FROM weather_observations "
                    "WHERE location_id = %s AND observation_period = 'CURRENT' ORDER BY observation_datetime DESC LIMIT 1", (loc["location_id"],))
    if not obs:
        raise APIError("No weather data is available yet" + (f" ({err})" if err else ". Use POST /weather/refresh/{farm_id}"), status_code=503)
    today = fetch_one("SELECT forecast_date, temperature_min, temperature_max, rainfall_probability, expected_rainfall, humidity, wind_speed, weather_description FROM weather_forecasts "
                      "WHERE location_id = %s AND forecast_date = CURDATE() ORDER BY fetched_at DESC LIMIT 1", (loc["location_id"],))
    alerts = fetch_all("SELECT alert_id, alert_type, alert_title, severity, basis, start_datetime, end_datetime FROM weather_alerts WHERE farm_id = %s AND status = 'ACTIVE' "
                       "AND (end_datetime IS NULL OR end_datetime >= NOW()) ORDER BY FIELD(severity,'CRITICAL','HIGH','MEDIUM','LOW','INFO'), start_datetime LIMIT 5", (farm_id,))
    return success({"type": "observation", "farm_id": farm_id, "location": _loc_info(loc),
                    "observed_at": obs["observation_datetime"], "temperature": obs["temperature"], "rainfall": obs["rainfall"], "humidity": obs["humidity"],
                    "wind_speed": obs["wind_speed"], "wind_direction": obs["wind_direction"], "data_source": obs["data_source"],
                    "units": {"temperature": "C", "rainfall": "mm", "humidity": "%", "wind_speed": "km/h", "wind_direction": "degrees"},
                    "today_forecast": ({"type": "forecast", **today} if today else None), "active_alerts": alerts, "cache": _cache_note(loc, refreshed, err)}, "Current weather retrieved")


@bp.get("/weather/forecast/<farm_id>")
@jwt_required
def forecast(farm_id):
    """GET /api/v1/weather/forecast/{farm_id}?days=7  -> daily FORECAST: min/max temperature, rain probability and expected rain (mm), humidity, wind, description."""
    farm_id, loc = _location(farm_id)
    try:
        days = int(request.args.get("days", 7))
    except ValueError:
        raise BadRequest("days must be an integer")
    if not 1 <= days <= 7:
        raise BadRequest("days must be between 1 and 7")
    refreshed, err = ws.ensure_fresh(loc)
    rows = fetch_all("SELECT forecast_date, temperature_min, temperature_max, rainfall_probability, expected_rainfall, humidity, wind_speed, weather_description, data_source, fetched_at "
                     "FROM weather_forecasts WHERE location_id = %s AND forecast_date >= CURDATE() ORDER BY forecast_date LIMIT %s", (loc["location_id"], days))
    if not rows:
        raise APIError("No forecast is available yet" + (f" ({err})" if err else ". Use POST /weather/refresh/{farm_id}"), status_code=503)
    return success({"type": "forecast", "farm_id": farm_id, "location": _loc_info(loc), "days": rows,
                    "units": {"temperature": "C", "rainfall": "mm", "rainfall_probability": "%", "humidity": "%", "wind_speed": "km/h"},
                    "totals": {"expected_rainfall_mm": round(sum((r["expected_rainfall"] or 0) for r in rows), 1)}, "cache": _cache_note(loc, refreshed, err)}, "Forecast retrieved")


@bp.get("/weather/history/<farm_id>")
@jwt_required
def history(farm_id):
    """GET /api/v1/weather/history/{farm_id}?date_from=&date_to=&cycle_id=&page=&per_page=
    Stored daily OBSERVATIONS (default: last 30 days; with cycle_id: that cycle's planting-to-harvest period) and their totals."""
    farm_id, loc = _location(farm_id)
    today = nairobi_today()
    d_from, d_to = parse_date_arg("date_from"), parse_date_arg("date_to")
    if request.args.get("cycle_id"):
        cid = validate_uuid_arg(request.args["cycle_id"], "cycle_id")
        if require_entity_permission("cycle", cid, "weather.view") != farm_id:
            raise BadRequest("The cycle does not belong to this farm")
        cyc = fetch_one("SELECT planting_date, actual_harvest_end_date FROM production_cycles WHERE cycle_id = %s", (cid,))
        d_from, d_to = d_from or cyc["planting_date"], d_to or cyc["actual_harvest_end_date"] or today
    d_to = d_to or today
    d_from = d_from or (d_to - timedelta(days=29))
    if d_to < d_from or (d_to - d_from).days > 730:
        raise BadRequest("Invalid date range (maximum 2 years)")
    sql = ("SELECT observation_datetime AS date, temperature_min, temperature_max, rainfall, humidity, wind_speed, solar_radiation, data_source FROM weather_observations "
           "WHERE location_id = %s AND observation_period = 'DAILY' AND observation_datetime >= %s AND observation_datetime < %s")
    items, meta = paginate(sql, [loc["location_id"], datetime.combine(d_from, datetime.min.time()), datetime.combine(d_to + timedelta(days=1), datetime.min.time())],
                           {"date": "observation_datetime", "rainfall": "rainfall"}, "date", "observation_id", default_dir="desc")
    for it in items:
        it["date"] = it["date"].date()
    s = fetch_one("SELECT COUNT(*) AS days, ROUND(SUM(rainfall),1) AS rain, ROUND(AVG(temperature_max),1) AS avg_max, ROUND(AVG(temperature_min),1) AS avg_min, MAX(temperature_max) AS hottest, "
                  "MIN(temperature_min) AS coldest, SUM(rainfall >= 1) AS rainy FROM weather_observations WHERE location_id = %s AND observation_period = 'DAILY' AND observation_datetime >= %s "
                  "AND observation_datetime < %s", (loc["location_id"], datetime.combine(d_from, datetime.min.time()), datetime.combine(d_to + timedelta(days=1), datetime.min.time())))
    meta["summary"] = {"type": "observation", "date_from": d_from, "date_to": d_to, "observed_days": s["days"], "rainfall_total_mm": s["rain"], "rainy_days": int(s["rainy"] or 0),
                       "avg_max_temperature": s["avg_max"], "avg_min_temperature": s["avg_min"], "hottest_day_c": s["hottest"], "coldest_night_c": s["coldest"]}
    meta["location"] = _loc_info(loc)
    return success(items, "Weather history retrieved", meta=meta)


@bp.get("/weather/alerts/<farm_id>")
@jwt_required
def alerts(farm_id):
    """GET /api/v1/weather/alerts/{farm_id}?status=ACTIVE|EXPIRED|DISMISSED  - rule-based agricultural alerts. `basis` says whether an alert rests on an OBSERVATION or a FORECAST."""
    farm_id = validate_uuid_arg(farm_id, "farm_id")
    require_farm_permission(farm_id, "weather.view")
    status = parse_enum_arg("status", ["ACTIVE", "EXPIRED", "DISMISSED"]) if request.args.get("status") else "ACTIVE"
    sql = ("SELECT alert_id, alert_type, alert_title, alert_description, severity, basis, source, start_datetime, end_datetime, status, created_at FROM weather_alerts "
           "WHERE farm_id = %s AND status = %s")
    items, meta = paginate(sql, [farm_id, status], {"start_datetime": "start_datetime", "severity": "FIELD(severity,'CRITICAL','HIGH','MEDIUM','LOW','INFO')", "created_at": "created_at"},
                           "start_datetime", "alert_id", default_dir="asc")
    return success(items, "Weather alerts retrieved", meta=meta)


@bp.post("/weather/refresh/<farm_id>")
@jwt_required
def refresh(farm_id):
    """POST /api/v1/weather/refresh/{farm_id}[?history_days=7]  (AGRONOMIST)
    Fetches observations + 7-day forecast from the provider, caches them in MySQL and regenerates the farm's alerts. history_days (1-366) back-fills past observations
    (beyond 92 days from the provider's archive). At most one manual refresh per location every 5 minutes. Provider outage -> 502, cached data stays available."""
    farm_id = validate_uuid_arg(farm_id, "farm_id")
    require_farm_permission(farm_id, "weather.refresh")
    loc = ws.primary_location(farm_id, validate_uuid_arg(request.args["location_id"], "location_id") if request.args.get("location_id") else None)
    try:
        days = int(request.args.get("history_days", 7))
    except ValueError:
        raise BadRequest("history_days must be an integer")
    if not 1 <= days <= 366:
        raise BadRequest("history_days must be between 1 and 366")
    try:
        result = ws.refresh_location(loc, history_days=days)
    except ws.ProviderError as e:
        raise APIError(f"The weather provider could not be reached: {e}. Cached data (if any) remains available", status_code=502)
    created = ws.generate_alerts(farm_id, loc["location_id"])
    log_audit("CREATE", "weather", loc["location_id"], new={**result, "alerts_created": created}, farm_id=farm_id)
    return success({**result, "alerts_created": created, "location": _loc_info(loc)}, "Weather refreshed")


@bp.get("/crop-cycles/<cycle_id>/weather")
@jwt_required
def cycle_weather(cycle_id):
    """GET /api/v1/crop-cycles/{cycle_id}/weather -> the weather this production cycle has experienced (observed, from planting to harvest end/today) plus the coming forecast total."""
    cid = validate_uuid_arg(cycle_id, "cycle_id")
    farm_id = require_entity_permission("cycle", cid, "weather.view")
    cyc = fetch_one("SELECT c.*, cr.crop_name FROM production_cycles c JOIN crops cr ON cr.crop_id = c.crop_id WHERE c.cycle_id = %s", (cid,))
    loc = ws.primary_location(farm_id, cyc["weather_location_id"])
    summary = ws.cycle_weather_summary(cyc, loc["location_id"], nairobi_today())
    nxt = fetch_one("SELECT COUNT(*) AS days, ROUND(SUM(expected_rainfall),1) AS rain FROM weather_forecasts WHERE location_id = %s AND forecast_date >= CURDATE()", (loc["location_id"],))
    return success({"cycle_id": cid, "crop_name": cyc["crop_name"], "location": _loc_info(loc), "observed": {"type": "observation", **summary},
                    "forecast": {"type": "forecast", "days": nxt["days"], "expected_rainfall_mm": nxt["rain"]}}, "Cycle weather retrieved")
