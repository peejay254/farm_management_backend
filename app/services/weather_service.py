"""Weather: provider abstraction (Open-Meteo by default), MySQL cache, and the rule engine that turns weather into farm alerts.

Observations and forecasts live in SEPARATE tables and are never mixed: an observation is what was measured / analysed for a past
time, a forecast is a prediction. Nothing is ever invented - if the provider is down the cached rows are returned (flagged stale),
and with no cache the API says so.
"""
import logging
from collections import defaultdict
from datetime import date, datetime, timedelta

import requests
from flask import current_app

from app.database.db_helpers import execute, fetch_all, fetch_one, new_uuid, transaction
from app.services.notification_service import notify_farm_roles
from app.utils.formatting import fq
from app.utils.responses import APIError, NotFound
from app.utils.timeutil import now as nairobi_now, today as nairobi_today

log = logging.getLogger("fms.weather")

WMO = {0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Depositing rime fog", 51: "Light drizzle", 53: "Moderate drizzle",
       55: "Dense drizzle", 56: "Light freezing drizzle", 57: "Dense freezing drizzle", 61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain", 66: "Light freezing rain",
       67: "Heavy freezing rain", 71: "Slight snow fall", 73: "Moderate snow fall", 75: "Heavy snow fall", 77: "Snow grains", 80: "Slight rain showers",
       81: "Moderate rain showers", 82: "Violent rain showers", 85: "Slight snow showers", 86: "Heavy snow showers", 95: "Thunderstorm", 96: "Thunderstorm with slight hail",
       99: "Thunderstorm with heavy hail"}
MIN_MANUAL_REFRESH_MINUTES = 5


class ProviderError(Exception):
    pass


# ====================================================================== providers
class OpenMeteoProvider:
    """https://open-meteo.com (no API key). Normalised output:
       {"current": {...} | None, "daily": [{"date", "tmin", "tmax", "rain", "rain_prob", "wind", "humidity", "solar", "code", "is_forecast"}]}"""
    name = "open-meteo"
    FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
    ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
    TIMEOUT = 12

    def _get(self, url, params):
        try:
            r = requests.get(url, params=params, timeout=self.TIMEOUT)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            raise ProviderError(f"Weather provider request failed: {type(e).__name__}") from e
        except ValueError as e:
            raise ProviderError("Weather provider returned an unreadable response") from e

    @staticmethod
    def _humidity_by_day(hourly):
        by = defaultdict(list)
        for t, v in zip(hourly.get("time", []), hourly.get("relative_humidity_2m", [])):
            if v is not None:
                by[t[:10]].append(v)
        return {d: round(sum(v) / len(v), 1) for d, v in by.items()}

    def _daily(self, payload, today):
        d, hum = payload.get("daily") or {}, self._humidity_by_day(payload.get("hourly") or {})
        out = []
        for i, day_s in enumerate(d.get("time", [])):
            def col(name):
                arr = d.get(name) or []
                return arr[i] if i < len(arr) else None
            day = date.fromisoformat(day_s)
            out.append({"date": day, "tmin": col("temperature_2m_min"), "tmax": col("temperature_2m_max"), "rain": col("precipitation_sum"),
                        "rain_prob": col("precipitation_probability_max"), "wind": col("wind_speed_10m_max"), "humidity": hum.get(day_s),
                        "solar": col("shortwave_radiation_sum"), "code": col("weather_code"), "is_forecast": day >= today})
        return out

    def fetch(self, lat, lon, past_days=7, forecast_days=7):
        p = self._get(self.FORECAST_URL, {
            "latitude": lat, "longitude": lon, "timezone": "Africa/Nairobi", "past_days": past_days, "forecast_days": forecast_days,
            "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,wind_direction_10m,weather_code",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,wind_speed_10m_max,weather_code,shortwave_radiation_sum",
            "hourly": "relative_humidity_2m"})
        cur = p.get("current")
        if not cur or "time" not in cur:
            raise ProviderError("Weather provider returned no current conditions")
        t = datetime.fromisoformat(cur["time"])
        return {"current": {"time": t, "temperature": cur.get("temperature_2m"), "humidity": cur.get("relative_humidity_2m"), "rain": cur.get("precipitation"),
                            "wind": cur.get("wind_speed_10m"), "wind_dir": cur.get("wind_direction_10m"), "code": cur.get("weather_code")},
                "daily": self._daily(p, t.date())}

    def fetch_history(self, lat, lon, start, end):
        p = self._get(self.ARCHIVE_URL, {
            "latitude": lat, "longitude": lon, "timezone": "Africa/Nairobi", "start_date": start.isoformat(), "end_date": end.isoformat(),
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max,shortwave_radiation_sum", "hourly": "relative_humidity_2m"})
        return {"current": None, "daily": self._daily(p, date.max)}


def get_provider():
    custom = current_app.extensions.get("weather_provider")
    if custom is not None:
        return custom
    name = current_app.config.get("WEATHER_PROVIDER", "open-meteo")
    if name == "open-meteo":
        return OpenMeteoProvider()
    raise APIError(f"Weather provider '{name}' is not supported", status_code=500)


# ====================================================================== locations
def primary_location(farm_id, location_id=None):
    if location_id:
        row = fetch_one("SELECT * FROM weather_locations WHERE location_id = %s AND farm_id = %s", (location_id, farm_id))
    else:
        row = fetch_one("SELECT * FROM weather_locations WHERE farm_id = %s ORDER BY is_primary DESC, created_at LIMIT 1", (farm_id,))
    if not row:
        raise APIError("This farm has no GPS coordinates yet. Set the farm's latitude and longitude first", status_code=409)
    return row


# ====================================================================== storing provider data
def _f(v, nd=2):
    return None if v is None else round(float(v), nd)


def store(location, data, source):
    """Upsert observations (past days + current conditions) and forecasts (today onwards)."""
    lid = location["location_id"]
    n_obs = n_fc = 0
    with transaction():
        for d in data["daily"]:
            if d["is_forecast"]:
                execute("INSERT INTO weather_forecasts (location_id, forecast_date, temperature_min, temperature_max, rainfall_probability, expected_rainfall, humidity, wind_speed, "
                        "weather_description, data_source, fetched_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW()) ON DUPLICATE KEY UPDATE temperature_min = VALUES(temperature_min), "
                        "temperature_max = VALUES(temperature_max), rainfall_probability = VALUES(rainfall_probability), expected_rainfall = VALUES(expected_rainfall), "
                        "humidity = VALUES(humidity), wind_speed = VALUES(wind_speed), weather_description = VALUES(weather_description), fetched_at = NOW()",
                        (lid, d["date"], _f(d["tmin"]), _f(d["tmax"]), _f(d["rain_prob"], 0), _f(d["rain"]), _f(d["humidity"], 1), _f(d["wind"]), WMO.get(d["code"]), source))
                n_fc += 1
            else:
                execute("INSERT INTO weather_observations (location_id, observation_datetime, observation_period, temperature_min, temperature_max, rainfall, humidity, wind_speed, "
                        "solar_radiation, data_source) VALUES (%s,%s,'DAILY',%s,%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE temperature_min = VALUES(temperature_min), "
                        "temperature_max = VALUES(temperature_max), rainfall = VALUES(rainfall), humidity = VALUES(humidity), wind_speed = VALUES(wind_speed), solar_radiation = VALUES(solar_radiation)",
                        (lid, datetime.combine(d["date"], datetime.min.time()), _f(d["tmin"]), _f(d["tmax"]), _f(d["rain"]), _f(d["humidity"], 1), _f(d["wind"]), _f(d["solar"]), source))
                n_obs += 1
        c = data.get("current")
        if c:
            t = c["time"].replace(second=0, microsecond=0)
            execute("INSERT INTO weather_observations (location_id, observation_datetime, observation_period, temperature, rainfall, humidity, wind_speed, wind_direction, data_source) "
                    "VALUES (%s,%s,'CURRENT',%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE temperature = VALUES(temperature), rainfall = VALUES(rainfall), humidity = VALUES(humidity), "
                    "wind_speed = VALUES(wind_speed), wind_direction = VALUES(wind_direction)",
                    (lid, t, _f(c["temperature"]), _f(c["rain"]), _f(c["humidity"], 1), _f(c["wind"]), None if c["wind_dir"] is None else int(c["wind_dir"]), source))
            n_obs += 1
    return {"observations_stored": n_obs, "forecasts_stored": n_fc}


def refresh_location(location, history_days=7, force=False):
    """Fetch from the provider and cache in MySQL. Returns counts. Raises ProviderError when the provider fails."""
    if not force:
        last = fetch_one("SELECT TIMESTAMPDIFF(MINUTE, MAX(fetched_at), NOW()) AS m FROM weather_forecasts WHERE location_id = %s", (location["location_id"],))
        if last and last["m"] is not None and last["m"] < MIN_MANUAL_REFRESH_MINUTES:
            raise APIError(f"Weather was refreshed {last['m']} minute(s) ago. Please wait at least {MIN_MANUAL_REFRESH_MINUTES} minutes", status_code=429)
    provider = get_provider()
    lat, lon = float(location["latitude"]), float(location["longitude"])
    data = provider.fetch(lat, lon, past_days=min(history_days, 92), forecast_days=7)
    result = store(location, data, provider.name)
    if history_days > 92:                                              # longer history comes from the archive endpoint
        today = (data["current"]["time"].date() if data.get("current") else nairobi_today())
        hist = provider.fetch_history(lat, lon, today - timedelta(days=history_days), today - timedelta(days=93))
        r2 = store(location, hist, provider.name)
        result["observations_stored"] += r2["observations_stored"]
    result["data_source"] = provider.name
    return result


def ensure_fresh(location):
    """Refresh if the cache is older than weather_cache_minutes. Returns (refreshed, error_message)."""
    row = fetch_one("SELECT setting_value FROM system_settings WHERE setting_key = 'weather_cache_minutes'")
    ttl = int(row["setting_value"]) if row else current_app.config.get("WEATHER_CACHE_MINUTES", 60)
    last = fetch_one("SELECT TIMESTAMPDIFF(MINUTE, MAX(fetched_at), NOW()) AS m FROM weather_forecasts WHERE location_id = %s", (location["location_id"],))
    if last and last["m"] is not None and last["m"] < ttl:
        return False, None
    try:
        refresh_location(location, force=True)
        return True, None
    except ProviderError as e:
        log.warning("Weather refresh failed for %s: %s", location["location_id"], e)
        return False, str(e)


# ====================================================================== alert rules (agricultural weather advisories)
def thresholds():
    defaults = {"weather_heavy_rain_mm": 25, "weather_high_temp_c": 32, "weather_low_temp_c": 5, "weather_strong_wind_kmh": 40, "weather_dry_spell_mm": 5, "weather_spray_rain_prob": 60}
    keys = list(defaults)
    for r in fetch_all("SELECT setting_key, setting_value FROM system_settings WHERE setting_key IN (" + ",".join(["%s"] * len(keys)) + ")", keys):
        try:
            defaults[r["setting_key"]] = float(r["setting_value"])
        except ValueError:
            pass
    return defaults


def _midnight(d):
    return datetime.combine(d, datetime.min.time())


def _end_of(d):
    return datetime.combine(d, datetime.max.time()).replace(microsecond=0)


def build_alerts(farm_id, location_id, today):
    """Pure rule evaluation over cached data. Returns a list of alert dicts; nothing is written here."""
    t = thresholds()
    fc = fetch_all("SELECT * FROM weather_forecasts WHERE location_id = %s AND forecast_date >= %s ORDER BY forecast_date LIMIT 7", (location_id, today))
    obs = fetch_all("SELECT rainfall FROM weather_observations WHERE location_id = %s AND observation_period = 'DAILY' AND observation_datetime >= %s AND observation_datetime < %s",
                    (location_id, _midnight(today - timedelta(days=14)), _midnight(today)))
    cycles = fetch_all("SELECT c.cycle_id, c.crop_id, cr.crop_name, b.block_name FROM production_cycles c JOIN crops cr ON cr.crop_id = c.crop_id JOIN farm_blocks b ON b.block_id = c.block_id "
                       "WHERE c.farm_id = %s AND c.deleted_at IS NULL AND c.cycle_status IN ('ACTIVE','HARVESTING')", (farm_id,))
    crops = ", ".join(sorted({c["crop_name"] for c in cycles})) or None
    alerts = []

    def add(key, atype, title, desc, sev, basis, start, end):
        alerts.append({"key": key, "type": atype, "title": title, "desc": desc, "severity": sev, "basis": basis, "start": start, "end": end})

    for r in fc:
        d, ds = r["forecast_date"], r["forecast_date"].isoformat()
        rain, tmax, tmin, wind, prob = r["expected_rainfall"], r["temperature_max"], r["temperature_min"], r["wind_speed"], r["rainfall_probability"]
        if rain is not None and rain >= t["weather_heavy_rain_mm"]:
            add(f"HEAVY_RAIN:{ds}", "HEAVY_RAIN", f"Heavy rain forecast on {ds}", f"About {fq(rain)} mm of rain is forecast. Consider delaying spraying, fertiliser application and harvesting, and check field drainage.",
                "HIGH" if rain >= 2 * t["weather_heavy_rain_mm"] else "MEDIUM", "FORECAST", _midnight(d), _end_of(d))
        if tmax is not None and tmax >= t["weather_high_temp_c"]:
            add(f"HIGH_TEMP:{ds}", "HIGH_TEMPERATURE", f"High temperature forecast on {ds}", f"A maximum of {fq(tmax)} C is forecast. Check crop water status, irrigate in the cooler part of the day and avoid midday field work.",
                "HIGH" if tmax >= t["weather_high_temp_c"] + 4 else "MEDIUM", "FORECAST", _midnight(d), _end_of(d))
        if tmin is not None and tmin <= t["weather_low_temp_c"]:
            add(f"LOW_TEMP:{ds}", "LOW_TEMPERATURE", f"{'Frost risk' if tmin <= 2 else 'Cold night'} forecast on {ds}", f"A minimum of {fq(tmin)} C is forecast. Protect frost-sensitive crops and nurseries.",
                "HIGH" if tmin <= 2 else "MEDIUM", "FORECAST", _midnight(d), _end_of(d))
        if wind is not None and wind >= t["weather_strong_wind_kmh"]:
            add(f"WIND:{ds}", "STRONG_WIND", f"Strong wind forecast on {ds}", f"Wind up to {fq(wind)} km/h is forecast. Avoid spraying (drift) and check stakes, trellises and tree supports.",
                "MEDIUM", "FORECAST", _midnight(d), _end_of(d))
        if cycles and (d - today).days <= 1 and ((prob is not None and prob >= t["weather_spray_rain_prob"]) or (rain is not None and rain >= 5)):
            add(f"SPRAY:{ds}", "SPRAY_WARNING", f"Rain expected on {ds} - avoid spraying", f"Rain is likely ({fq(prob) if prob is not None else '?'}% chance, about {fq(rain) if rain is not None else '?'} mm). Products applied shortly before rain can wash off; "
                "follow the label's rain-free period and re-entry/pre-harvest intervals when planning applications.", "LOW", "FORECAST", _midnight(d), _end_of(d))
    if cycles and len(fc) >= 5:
        total = sum((r["expected_rainfall"] or 0) for r in fc)
        if total < t["weather_dry_spell_mm"]:
            wk = today.isocalendar()
            add(f"DRY_FORECAST:{wk[0]}-W{wk[1]}", "IRRIGATION_ADVISORY", "Dry week ahead - plan irrigation", f"Only {fq(total)} mm of rain is forecast over the next {len(fc)} days for {crops}. "
                "Check soil moisture and schedule irrigation where crops are rain-fed.", "LOW", "FORECAST", _midnight(today), _end_of(today + timedelta(days=len(fc) - 1)))
    if cycles and len(obs) >= 10:
        total = sum((o["rainfall"] or 0) for o in obs)
        if total < 10:
            wk = today.isocalendar()
            add(f"DRY_OBS:{wk[0]}-W{wk[1]}", "IRRIGATION_ADVISORY", "Very little rain recently", f"Only {fq(total)} mm of rain was recorded over the last {len(obs)} days. Check soil moisture and crop water stress for {crops}.",
                "MEDIUM", "OBSERVATION", _midnight(today), _end_of(today + timedelta(days=2)))
    if cycles:                                                         # >= 3 consecutive wet, humid forecast days
        run = []
        for r in fc:
            wet = r["rainfall_probability"] is not None and r["rainfall_probability"] >= 60 and r["humidity"] is not None and r["humidity"] >= 80
            if wet:
                run.append(r)
            else:
                if len(run) >= 3:
                    break
                run = []
        if len(run) >= 3:
            d0 = run[0]["forecast_date"]
            add(f"WET_SPELL:{d0.isoformat()}", "DISEASE_PRESSURE", f"Wet, humid spell forecast from {d0.isoformat()}",
                f"{len(run)} consecutive wet, humid days are forecast. Such weather favours many fungal and bacterial diseases of {crops}. This is an indicative warning only: scout fields and read the crop advisories.",
                "LOW", "FORECAST", _midnight(d0), _end_of(run[-1]["forecast_date"]))
    return alerts


def generate_alerts(farm_id, location_id, today=None):
    """Create new alerts (deduplicated), dismiss forecast alerts that no longer hold, expire finished ones and notify on MEDIUM+."""
    today = today or fetch_one("SELECT CURDATE() AS d")["d"]
    alerts = build_alerts(farm_id, location_id, today)
    created = 0
    with transaction():
        execute("UPDATE weather_alerts SET status = 'EXPIRED' WHERE farm_id = %s AND status = 'ACTIVE' AND end_datetime IS NOT NULL AND end_datetime < NOW()", (farm_id,))
        keys = [a["key"] for a in alerts]
        if keys:
            marks = ",".join(["%s"] * len(keys))
            execute("UPDATE weather_alerts SET status = 'DISMISSED' WHERE farm_id = %s AND source = 'RULE_ENGINE' AND basis = 'FORECAST' AND status = 'ACTIVE' AND end_datetime >= NOW() "
                    f"AND dedup_key IS NOT NULL AND dedup_key NOT IN ({marks})", [farm_id] + keys)
        else:
            execute("UPDATE weather_alerts SET status = 'DISMISSED' WHERE farm_id = %s AND source = 'RULE_ENGINE' AND basis = 'FORECAST' AND status = 'ACTIVE' AND end_datetime >= NOW()", (farm_id,))
        for a in alerts:
            existing = fetch_one("SELECT alert_id, status FROM weather_alerts WHERE farm_id = %s AND dedup_key = %s", (farm_id, a["key"]))
            if existing and existing["status"] == "ACTIVE":              # same alert still holds: refresh its wording/severity, do not notify again
                execute("UPDATE weather_alerts SET alert_description = %s, severity = %s WHERE alert_id = %s", (a["desc"], a["severity"], existing["alert_id"]))
                continue
            if existing and existing["status"] == "DISMISSED" and a["end"] >= nairobi_now().replace(microsecond=0) - timedelta(days=1):
                execute("UPDATE weather_alerts SET status = 'ACTIVE', alert_description = %s, severity = %s, end_datetime = %s WHERE alert_id = %s", (a["desc"], a["severity"], a["end"], existing["alert_id"]))
                is_new = True                                              # the conditions came back: re-activate and tell people again
            elif existing:                                                 # EXPIRED: that day is over
                continue
            else:
                execute("INSERT INTO weather_alerts (alert_id, farm_id, alert_type, alert_title, alert_description, severity, basis, source, dedup_key, start_datetime, end_datetime) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,'RULE_ENGINE',%s,%s,%s)", (new_uuid(), farm_id, a["type"], a["title"], a["desc"], a["severity"], a["basis"], a["key"], a["start"], a["end"]))
                is_new = True
            if is_new:
                created += 1
                if a["severity"] in ("MEDIUM", "HIGH", "CRITICAL"):
                    notify_farm_roles(farm_id, ["OWNER", "ADMIN", "AGRONOMIST"], "WEATHER_ALERT", a["title"], a["desc"], "HIGH" if a["severity"] != "MEDIUM" else "NORMAL", "weather_alert", None)
    return created


def refresh_all_farms():
    """Scheduled job (flask --app run refresh-weather): refresh every active farm's primary location and regenerate alerts."""
    done = failed = alerts = 0
    for loc in fetch_all("SELECT l.* FROM weather_locations l JOIN farms f ON f.farm_id = l.farm_id WHERE l.is_primary = 1 AND f.deleted_at IS NULL AND f.status = 'ACTIVE'"):
        try:
            refresh_location(loc, force=True)
            alerts += generate_alerts(loc["farm_id"], loc["location_id"])
            done += 1
        except ProviderError as e:
            log.warning("Scheduled weather refresh failed for farm %s: %s", loc["farm_id"], e)
            failed += 1
    return {"refreshed": done, "failed": failed, "alerts_created": alerts}


# ====================================================================== reading the cache
def cycle_weather_summary(cycle, location_id, today):
    """Weather experienced by a production cycle (planting date to harvest end / today), from cached daily observations."""
    start = cycle["planting_date"]
    end = min(today - timedelta(days=1), cycle["actual_harvest_end_date"] or today)
    if end < start:
        return {"from": start, "to": end, "observed_days": 0, "cycle_days": 0, "coverage_pct": None, "rainfall_total_mm": None, "note": "The cycle has no completed days yet"}
    rows = fetch_all("SELECT observation_datetime, temperature_min, temperature_max, rainfall FROM weather_observations WHERE location_id = %s AND observation_period = 'DAILY' "
                     "AND observation_datetime >= %s AND observation_datetime < %s ORDER BY observation_datetime", (location_id, _midnight(start), _midnight(end + timedelta(days=1))))
    days = (end - start).days + 1
    rain = [r["rainfall"] for r in rows if r["rainfall"] is not None]
    tmax = [r["temperature_max"] for r in rows if r["temperature_max"] is not None]
    tmin = [r["temperature_min"] for r in rows if r["temperature_min"] is not None]
    avg = lambda v: round(sum(v) / len(v), 1) if v else None
    return {"from": start, "to": end, "cycle_days": days, "observed_days": len(rows), "coverage_pct": round(len(rows) * 100 / days, 1),
            "rainfall_total_mm": round(sum(rain), 1) if rain else None, "rainy_days": sum(1 for r in rain if r >= 1), "avg_max_temperature": avg(tmax), "avg_min_temperature": avg(tmin),
            "hottest_day_c": max(tmax) if tmax else None, "coldest_night_c": min(tmin) if tmin else None,
            "note": "Observed values come from the provider's analysis for the farm's GPS point; coverage shows how many cycle days are cached. Refresh with history_days to backfill."}
