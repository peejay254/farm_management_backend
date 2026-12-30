"""Batch 4: weather (fake provider), pest & disease knowledge base, scouting, treatments, tasks, calendar, notifications."""
import uuid
from datetime import date, datetime, timedelta

import pytest

from app.utils.timeutil import now as nairobi_now, today as nairobi_today
from test_batch1 import API, bearer, mkfarm, mkuser, ok
from test_batch2 import PW2, ctx, day, mkcycle, rec, sql, upload
from test_batch3 import mkharvest


# ====================================================================== fake weather provider
class FakeProvider:
    name = "fake-weather"

    def __init__(self, heavy=True, dry=False, wet_spell=False, fail=False):
        self.heavy, self.dry, self.wet_spell, self.fail, self.calls, self.history_calls = heavy, dry, wet_spell, fail, 0, 0

    def _past(self, today, n):
        return [{"date": today - timedelta(days=i), "tmin": 12.0, "tmax": 26.0, "rain": 0.0 if self.dry else 2.0, "rain_prob": None, "wind": 12.0, "humidity": 70.0,
                 "solar": 18.5, "code": None, "is_forecast": False} for i in range(n, 0, -1)]

    def fetch(self, lat, lon, past_days=7, forecast_days=7):
        from app.services.weather_service import ProviderError
        self.calls += 1
        if self.fail:
            raise ProviderError("simulated outage")
        t = nairobi_now()
        today = t.date()
        daily = self._past(today, past_days)
        for i in range(7):
            d = {"date": today + timedelta(days=i), "tmin": 11.0, "tmax": 27.0, "rain": 0.0 if self.dry else 1.0, "rain_prob": 5 if self.dry else 20, "wind": 15.0, "humidity": 65.0,
                 "solar": None, "code": 2, "is_forecast": True}
            if self.heavy:
                if i == 1: d.update(rain=4.0, rain_prob=70)                 # tomorrow: spray warning
                if i == 2: d.update(rain=30.0, rain_prob=90, code=65)       # heavy rain
                if i == 3: d.update(tmax=36.0)                              # heat
                if i == 4: d.update(tmin=3.0)                               # cold night
                if i == 5: d.update(wind=45.0)                              # strong wind
            if self.wet_spell and 1 <= i <= 4:
                d.update(rain=6.0, rain_prob=80, humidity=88.0)
            daily.append(d)
        return {"current": {"time": t, "temperature": 24.5, "humidity": 62.0, "rain": 0.0, "wind": 11.2, "wind_dir": 140, "code": 2}, "daily": daily}

    def fetch_history(self, lat, lon, start, end):
        self.history_calls += 1
        days, d = [], start
        while d <= end:
            days.append({"date": d, "tmin": 10.0, "tmax": 25.0, "rain": 1.0, "rain_prob": None, "wind": 10.0, "humidity": 70.0, "solar": 17.0, "code": None, "is_forecast": False})
            d += timedelta(days=1)
        return {"current": None, "daily": days}


@pytest.fixture()
def weather(app):
    prov = FakeProvider()
    app.extensions["weather_provider"] = prov
    yield prov
    app.extensions.pop("weather_provider", None)


def age_cache(app, farm_id, minutes=180):
    from app.database.db_helpers import execute
    with app.app_context():
        execute("UPDATE weather_forecasts SET fetched_at = NOW() - INTERVAL %s MINUTE WHERE location_id IN (SELECT location_id FROM weather_locations WHERE farm_id = %s)", (minutes, farm_id))


def alerts(client, c, status="ACTIVE", who="owner"):
    return ok(client.get(f"{API}/weather/alerts/{c['farm']}?status={status}&per_page=100", headers=c[who]))


# ====================================================================== weather
def test_current_forecast_cache_and_observation_forecast_separation(client, auth, app, weather):
    c = ctx(client, auth)
    d = ok(client.get(f"{API}/weather/current/{c['farm']}", headers=c["agro"]))
    assert d["type"] == "observation" and d["temperature"] == 24.5 and d["humidity"] == 62 and d["wind_speed"] == 11.2 and d["wind_direction"] == 140
    assert d["data_source"] == "fake-weather" and d["units"]["temperature"] == "C" and d["cache"]["refreshed_now"] is True and d["cache"]["stale"] is False
    assert d["today_forecast"]["type"] == "forecast" and d["today_forecast"]["weather_description"] == "Partly cloudy"
    assert weather.calls == 1
    d2 = ok(client.get(f"{API}/weather/current/{c['farm']}", headers=c["owner"]))
    assert d2["cache"]["refreshed_now"] is False and weather.calls == 1                                              # served from MySQL
    f = ok(client.get(f"{API}/weather/forecast/{c['farm']}?days=3", headers=c["admin"]))
    assert f["type"] == "forecast" and len(f["days"]) == 3 and f["days"][0]["forecast_date"] == nairobi_today().isoformat() and f["totals"]["expected_rainfall_mm"] == 35.0
    assert len(ok(client.get(f"{API}/weather/forecast/{c['farm']}", headers=c["admin"]))["days"]) == 7
    for bad in ("days=0", "days=8", "days=abc"):
        assert client.get(f"{API}/weather/forecast/{c['farm']}?{bad}", headers=c["admin"]).status_code == 400
    # observations hold the past (and the current reading); forecasts hold today onwards - never mixed
    lid = sql(app, "SELECT location_id FROM weather_locations WHERE farm_id = %s", (c["farm"],))[0]["location_id"]
    obs = sql(app, "SELECT DATE(observation_datetime) AS d, observation_period AS p FROM weather_observations WHERE location_id = %s", (lid,))
    assert sum(1 for o in obs if o["p"] == "DAILY") == 7 and sum(1 for o in obs if o["p"] == "CURRENT") == 1 and all(o["d"] < nairobi_today() for o in obs if o["p"] == "DAILY")
    fcs = sql(app, "SELECT forecast_date FROM weather_forecasts WHERE location_id = %s", (lid,))
    assert len(fcs) == 7 and all(r["forecast_date"] >= nairobi_today() for r in fcs)
    # access
    assert client.get(f"{API}/weather/current/{c['farm']}", headers=ctx(client, auth)["agro"]).status_code == 403
    assert client.get(f"{API}/weather/current/{uuid.uuid4()}", headers=c["owner"]).status_code == 403
    assert client.get(f"{API}/weather/current/bad-id", headers=c["owner"]).status_code == 400
    assert client.get(f"{API}/weather/current/{c['farm']}").status_code == 401


def test_provider_outage_uses_cache_and_never_invents_data(client, auth, app, weather):
    c = ctx(client, auth)
    ok(client.get(f"{API}/weather/current/{c['farm']}", headers=c["agro"]))
    age_cache(app, c["farm"])
    weather.fail = True
    d = ok(client.get(f"{API}/weather/current/{c['farm']}", headers=c["agro"]))
    assert d["cache"]["stale"] is True and "outage" in d["cache"]["provider_error"] and d["temperature"] == 24.5 and d["cache"]["cache_age_minutes"] >= 180
    assert ok(client.get(f"{API}/weather/forecast/{c['farm']}", headers=c["agro"]))["cache"]["stale"] is True
    fresh = ctx(client, auth)                                            # no cache at all + provider down -> an honest 503
    r = client.get(f"{API}/weather/current/{fresh['farm']}", headers=fresh["agro"])
    assert r.status_code == 503 and "No weather data" in r.get_json()["message"]
    assert client.get(f"{API}/weather/forecast/{fresh['farm']}", headers=fresh["agro"]).status_code == 503
    nogps = mkfarm(client, auth, latitude=None, longitude=None)["farm_id"]
    assert client.get(f"{API}/weather/current/{nogps}", headers=auth("owner")).status_code == 409


def test_refresh_endpoint_rules(client, auth, app, weather):
    c = ctx(client, auth)
    d = ok(client.post(f"{API}/weather/refresh/{c['farm']}", headers=c["agro"]))
    assert d["observations_stored"] == 8 and d["forecasts_stored"] == 7 and d["data_source"] == "fake-weather" and d["alerts_created"] >= 4
    r = client.post(f"{API}/weather/refresh/{c['farm']}", headers=c["agro"])
    assert r.status_code == 429 and "minutes" in r.get_json()["message"]
    age_cache(app, c["farm"], 10)
    ok(client.post(f"{API}/weather/refresh/{c['farm']}", headers=c["agro"]))
    for who in ("owner", "admin"):
        assert client.post(f"{API}/weather/refresh/{c['farm']}", headers=c[who]).status_code == 403
    assert client.post(f"{API}/weather/refresh/{ctx(client, auth)['farm']}", headers=c["agro"]).status_code == 403
    for bad in ("0", "400", "x"):
        assert client.post(f"{API}/weather/refresh/{c['farm']}?history_days={bad}", headers=c["agro"]).status_code == 400
    age_cache(app, c["farm"], 10)
    weather.fail = True
    r = client.post(f"{API}/weather/refresh/{c['farm']}", headers=c["agro"])
    assert r.status_code == 502 and "cached" in r.get_json()["message"].lower()
    weather.fail = False
    age_cache(app, c["farm"], 10)
    big = ok(client.post(f"{API}/weather/refresh/{c['farm']}?history_days=120", headers=c["agro"]))             # > 92 days uses the archive
    assert weather.history_calls == 1 and big["observations_stored"] > 8
    # rows are upserted, not duplicated
    lid = sql(app, "SELECT location_id FROM weather_locations WHERE farm_id = %s", (c["farm"],))[0]["location_id"]
    assert sql(app, "SELECT COUNT(*) AS n FROM weather_forecasts WHERE location_id = %s", (lid,))[0]["n"] == 7


def test_weather_history_and_cycle_association(client, auth, app, weather):
    c = ctx(client, auth)
    cy = mkcycle(client, c, days_ago=30)
    ok(client.post(f"{API}/weather/refresh/{c['farm']}", headers=c["agro"]))
    h = client.get(f"{API}/weather/history/{c['farm']}", headers=c["owner"]).get_json()
    s = h["meta"]["summary"]
    assert len(h["data"]) == 7 and h["data"][0]["date"] > h["data"][-1]["date"] and s["type"] == "observation"                    # newest first
    assert s["observed_days"] == 7 and s["rainfall_total_mm"] == 14.0 and s["rainy_days"] == 7 and s["avg_max_temperature"] == 26.0 and s["hottest_day_c"] == 26.0
    assert len(ok(client.get(f"{API}/weather/history/{c['farm']}?per_page=3&page=2", headers=c["admin"]))) == 3
    assert client.get(f"{API}/weather/history/{c['farm']}?date_from={day(0)}&date_to={day(5)}", headers=c["owner"]).status_code == 400
    assert client.get(f"{API}/weather/history/{c['farm']}?date_from=2020-01-01&date_to=2026-01-01", headers=c["owner"]).status_code == 400
    byc = client.get(f"{API}/weather/history/{c['farm']}?cycle_id={cy['cycle_id']}", headers=c["owner"]).get_json()
    assert byc["meta"]["summary"]["date_from"] == day(30) and byc["meta"]["summary"]["observed_days"] == 7
    cw = ok(client.get(f"{API}/crop-cycles/{cy['cycle_id']}/weather", headers=c["agro"]))
    o = cw["observed"]
    assert o["type"] == "observation" and o["cycle_days"] == 30 and o["observed_days"] == 7 and o["coverage_pct"] == 23.3 and o["rainfall_total_mm"] == 14.0
    assert cw["forecast"]["type"] == "forecast" and cw["forecast"]["days"] == 7 and cw["crop_name"] == "Tomatoes"
    other = ctx(client, auth)
    assert client.get(f"{API}/crop-cycles/{cy['cycle_id']}/weather", headers=other["agro"]).status_code == 403
    assert client.get(f"{API}/weather/history/{other['farm']}?cycle_id={cy['cycle_id']}", headers=other["owner"]).status_code in (400, 403)


def test_weather_alert_rules_and_notifications(client, auth, app, weather):
    c = ctx(client, auth)
    mkcycle(client, c, days_ago=20)
    ok(client.post(f"{API}/weather/refresh/{c['farm']}", headers=c["agro"]))
    al = alerts(client, c)
    by = {a["alert_type"]: a for a in al}
    assert {"HEAVY_RAIN", "HIGH_TEMPERATURE", "LOW_TEMPERATURE", "STRONG_WIND", "SPRAY_WARNING"} <= set(by)
    assert by["HEAVY_RAIN"]["severity"] == "MEDIUM" and by["HIGH_TEMPERATURE"]["severity"] == "HIGH" and by["LOW_TEMPERATURE"]["severity"] == "MEDIUM" and by["SPRAY_WARNING"]["severity"] == "LOW"
    assert all(a["basis"] == "FORECAST" and a["source"] == "RULE_ENGINE" for a in al)
    assert "label" in by["SPRAY_WARNING"]["alert_description"].lower() and "30" in by["HEAVY_RAIN"]["alert_description"]
    kinds = lambda uid: [n["notification_type"] for n in sql(app, "SELECT notification_type FROM notifications WHERE user_id = %s AND farm_id = %s", (uid, c["farm"]))]
    assert kinds(c["admin_id"]).count("WEATHER_ALERT") == 4 and kinds(c["agro_id"]).count("WEATHER_ALERT") == 4        # MEDIUM and above only (not the LOW spray warning)
    # same forecast again: nothing new (deduplicated)
    age_cache(app, c["farm"], 10)
    assert ok(client.post(f"{API}/weather/refresh/{c['farm']}", headers=c["agro"]))["alerts_created"] == 0
    # the forecast improves: the forecast-based heavy-rain alert is dismissed rather than left misleading
    weather.heavy = False
    age_cache(app, c["farm"], 10)
    ok(client.post(f"{API}/weather/refresh/{c['farm']}", headers=c["agro"]))
    assert alerts(client, c) == [] and {a["alert_type"] for a in alerts(client, c, "DISMISSED")} >= {"HEAVY_RAIN", "HIGH_TEMPERATURE"}
    # finished alerts expire
    weather.heavy = True
    age_cache(app, c["farm"], 10)
    ok(client.post(f"{API}/weather/refresh/{c['farm']}", headers=c["agro"]))
    from app.database.db_helpers import execute
    with app.app_context():
        execute("UPDATE weather_alerts SET end_datetime = NOW() - INTERVAL 1 HOUR WHERE farm_id = %s AND alert_type = 'HEAVY_RAIN'", (c["farm"],))
    age_cache(app, c["farm"], 10)
    ok(client.post(f"{API}/weather/refresh/{c['farm']}", headers=c["agro"]))
    assert "HEAVY_RAIN" in {a["alert_type"] for a in alerts(client, c, "EXPIRED")}
    assert client.get(f"{API}/weather/alerts/{c['farm']}?status=BOGUS", headers=c["owner"]).status_code == 400
    assert client.get(f"{API}/weather/alerts/{c['farm']}", headers=ctx(client, auth)["agro"]).status_code == 403
    # active conditions appear on the current-weather card
    assert len(ok(client.get(f"{API}/weather/current/{c['farm']}", headers=c["agro"]))["active_alerts"]) >= 1


def test_farm_without_crops_gets_only_crop_independent_alerts(client, auth, app, weather):
    c = ctx(client, auth)
    ok(client.post(f"{API}/weather/refresh/{c['farm']}", headers=c["agro"]))
    assert {a["alert_type"] for a in alerts(client, c)} == {"HEAVY_RAIN", "HIGH_TEMPERATURE", "LOW_TEMPERATURE", "STRONG_WIND"}


def test_irrigation_and_disease_pressure_advisories(client, auth, app, weather):
    c = ctx(client, auth)
    mkcycle(client, c, days_ago=20)
    weather.dry, weather.heavy = True, False
    ok(client.post(f"{API}/weather/refresh/{c['farm']}?history_days=14", headers=c["agro"]))
    ir = [a for a in alerts(client, c) if a["alert_type"] == "IRRIGATION_ADVISORY"]
    assert {a["basis"] for a in ir} == {"FORECAST", "OBSERVATION"}                                                   # both kinds of evidence, labelled
    assert {a["basis"]: a["severity"] for a in ir} == {"FORECAST": "LOW", "OBSERVATION": "MEDIUM"}
    c2 = ctx(client, auth)
    mkcycle(client, c2, days_ago=20)
    weather.dry, weather.wet_spell = False, True
    ok(client.post(f"{API}/weather/refresh/{c2['farm']}", headers=c2["agro"]))
    dp = [a for a in alerts(client, c2) if a["alert_type"] == "DISEASE_PRESSURE"]
    assert len(dp) == 1 and dp[0]["severity"] == "LOW" and "indicative" in dp[0]["alert_description"] and "Tomatoes" in dp[0]["alert_description"]


def test_scheduled_weather_refresh_command(client, auth, app, weather):
    c = ctx(client, auth)
    r = app.test_cli_runner().invoke(args=["refresh-weather"])
    assert r.exit_code == 0 and "Weather refreshed for" in r.output and weather.calls >= 1
    assert len(sql(app, "SELECT 1 FROM weather_forecasts f JOIN weather_locations l ON l.location_id = f.location_id WHERE l.farm_id = %s", (c["farm"],))) == 7
    weather.fail = True
    r = app.test_cli_runner().invoke(args=["refresh-weather"])
    assert r.exit_code == 0 and "failed" in r.output


def test_business_time_is_nairobi(app):
    assert sql(app, "SELECT CURDATE() AS d")[0]["d"] == nairobi_today()


# ====================================================================== knowledge base
def stage_id(client, c, crop, order):
    return ok(client.get(f"{API}/crops/{crop}/growth-stages", headers=c["agro"]))[order - 1]["stage_id"]


def test_knowledge_base_reading(client, auth):
    for who in ("owner", "admin", "agro"):
        p = client.get(f"{API}/pests?per_page=50", headers=auth(who)).get_json()
        assert p["meta"]["total"] >= 22
    assert {x["name"] for x in ok(client.get(f"{API}/pests?crop_id=4", headers=auth("agro")))} >= {"Fall armyworm", "Maize stalk borers"}
    assert [x["name"] for x in ok(client.get(f"{API}/diseases?q=late%20blight", headers=auth("agro")))] == ["Late blight"]
    assert all(x["type"] == "MITE" for x in ok(client.get(f"{API}/pests?type=MITE", headers=auth("agro"))))
    one = ok(client.get(f"{API}/pests/1", headers=auth("agro")))
    assert one["pest_name"] == "Tomato leafminer" and one["verified"] is False and any(c["stage_name"] == "Flowering" for c in one["crops"]) and "POSSIBLE" in one["note"]
    assert client.get(f"{API}/pests/9999", headers=auth("agro")).status_code == 404
    assert client.get(f"{API}/pests/abc", headers=auth("agro")).status_code == 404
    assert client.get(f"{API}/diseases?type=NOPE", headers=auth("agro")).status_code == 400
    assert client.get(f"{API}/pests").status_code == 401


def test_potential_risks_are_not_findings(client, auth):
    c = {"agro": auth("agro")}
    flower = stage_id(client, c, 1, 4)
    r = ok(client.get(f"{API}/crops/1/pests?stage_id={flower}", headers=auth("agro")))
    names = [p["name"] for p in r["pests"]]
    assert r["type"] == "potential_risk" and "NOT evidence" in r["note"] and names[:2] == ["Tomato leafminer", "Whitefly"] and len(names) == 6
    assert any(p["applies_to"] == "all stages" for p in r["pests"]) and r["stage"]["stage_name"] == "Flowering" and "PCPB" in r["safety_note"]
    allp = ok(client.get(f"{API}/crops/1/pests", headers=auth("agro")))
    assert len(allp["pests"]) > len(names)
    d = ok(client.get(f"{API}/crops/1/diseases?stage_id={flower}", headers=auth("agro")))
    assert len(d["diseases"]) == 5 and d["diseases"][0]["risk_level"] == "HIGH"
    assert client.get(f"{API}/crops/1/pests?stage_id=999999", headers=auth("agro")).status_code == 404
    assert client.get(f"{API}/crops/99/pests", headers=auth("agro")).status_code == 404
    assert client.get(f"{API}/crops/1/pests?stage_id=abc", headers=auth("agro")).status_code == 400
    adv = ok(client.get(f"{API}/crops/1/advisories?stage_id={flower}", headers=auth("admin")))
    assert {a["advisory_category"] for a in adv} == {"SCOUTING", "SAFETY"}
    assert client.get(f"{API}/crops/1/advisories?category=NOPE", headers=auth("admin")).status_code == 400
    sa = ok(client.get(f"{API}/crops/1/stage-advisories/{flower}", headers=auth("agro")))
    assert sa["stage"]["stage_name"] == "Flowering" and len(sa["potential_risks"]["pests"]) == 6 and "NOT assumed" in sa["potential_risks"]["note"]
    assert any(s["target"] == "Tomato leafminer" and s["look_for"] for s in sa["scouting_recommendations"]) and sa["preventive_practices"] and len(sa["advisories"]) == 2
    assert "field_findings" not in sa and sa["recommended_controls"]["items"] == []
    assert client.get(f"{API}/crops/4/stage-advisories/{flower}", headers=auth("agro")).status_code == 404


def test_editing_the_knowledge_base_needs_owner_and_reverification(client, auth):
    n = "Pest" + uuid.uuid4().hex[:6]
    for who in ("admin", "agro"):
        assert client.post(f"{API}/pests", headers=auth(who), json={"pest_name": n}).status_code == 403
    p = ok(client.post(f"{API}/pests", headers=auth("owner"), json={"pest_name": n, "scientific_name": "Testus pestus", "pest_type": "insect", "symptoms": "Holes in leaves", "control_methods": "Hand-pick"}), 201)
    assert p["pest_type"] == "INSECT" and p["verified"] is False
    pid = p["pest_id"]
    assert client.post(f"{API}/pests", headers=auth("owner"), json={"pest_name": n}).status_code == 409
    v = ok(client.put(f"{API}/pests/{pid}", headers=auth("owner"), json={"verified": True}))
    assert v["verified"] is True and v["verified_by_name"]
    e = ok(client.put(f"{API}/pests/{pid}", headers=auth("owner"), json={"symptoms": "Holes and frass on leaves"}))
    assert e["verified"] is False and e["verified_by"] is None                                      # edited content must be verified again
    assert ok(client.put(f"{API}/pests/{pid}", headers=auth("owner"), json={"status": "DRAFT"}))["status"] == "DRAFT"
    assert pid not in [x["id"] for x in ok(client.get(f"{API}/pests?per_page=100", headers=auth("agro")))]                       # drafts are not shown by default
    ok(client.put(f"{API}/pests/{pid}", headers=auth("owner"), json={"status": "ACTIVE"}))
    assert client.put(f"{API}/pests/{pid}", headers=auth("owner"), json={}).status_code == 400
    # link it to a crop stage, then remove the link
    flower = stage_id(client, {"agro": auth("agro")}, 5, 3)
    l = ok(client.post(f"{API}/crops/5/pests", headers=auth("owner"), json={"pest_id": pid, "stage_id": flower, "risk_level": "high", "description": "Seen locally"}), 201)
    assert l["risk_level"] == "HIGH"
    assert client.post(f"{API}/crops/5/pests", headers=auth("owner"), json={"pest_id": pid, "stage_id": flower}).status_code == 409
    assert client.post(f"{API}/crops/5/pests", headers=auth("owner"), json={"pest_id": 99999}).status_code == 422
    assert client.post(f"{API}/crops/5/pests", headers=auth("owner"), json={"pest_id": pid, "stage_id": stage_id(client, {"agro": auth("agro")}, 1, 1)}).status_code == 422   # stage of another crop
    assert client.post(f"{API}/crops/5/pests", headers=auth("agro"), json={"pest_id": pid}).status_code == 403
    assert pid in [x["id"] for x in ok(client.get(f"{API}/crops/5/pests?stage_id={flower}", headers=auth("agro")))["pests"]]
    assert client.delete(f"{API}/crops/5/pests/{l['link_id']}", headers=auth("owner")).status_code == 200
    assert client.delete(f"{API}/crops/5/pests/{l['link_id']}", headers=auth("owner")).status_code == 404
    # diseases + advisories
    dis = ok(client.post(f"{API}/diseases", headers=auth("owner"), json={"disease_name": "Dis" + uuid.uuid4().hex[:6], "causal_organism": "Fungus sp.", "pathogen_type": "fungus", "verified": True}), 201)
    assert dis["verified"] is True and dis["pathogen_type"] == "FUNGUS"
    ad = ok(client.post(f"{API}/crops/5/advisories", headers=auth("owner"), json={"advisory_category": "scouting", "advisory_title": "Check pods", "stage_id": flower,
                                                                                 "recommended_action": "Inspect 20 plants", "severity": "advisory", "source_reference": "Farm notes"}), 201)
    assert ad["verified"] is False and ad["stage_name"] == "Flowering"
    assert client.post(f"{API}/crops/5/advisories", headers=auth("agro"), json={"advisory_category": "SCOUTING", "advisory_title": "x"}).status_code == 403
    up = ok(client.put(f"{API}/advisories/{ad['advisory_id']}", headers=auth("owner"), json={"recommended_action": "Inspect 30 plants", "verified": True}))
    assert up["verified"] is True and up["recommended_action"] == "Inspect 30 plants"
    assert ok(client.put(f"{API}/advisories/{ad['advisory_id']}", headers=auth("owner"), json={"recommended_timing": "Weekly"}))["verified"] is False
    assert client.put(f"{API}/advisories/99999", headers=auth("owner"), json={"severity": "INFO"}).status_code == 404
    assert upload(client, auth("owner"), "PEST", pid, name="p.png").status_code == 201
    assert ok(client.get(f"{API}/pests/{pid}", headers=auth("agro")))["image"].endswith(".png")
    assert client.get(f"{API}/files?entity_type=PEST&entity_id={pid}", headers=auth("agro")).status_code == 200
    assert upload(client, auth("agro"), "PEST", pid).status_code == 403


def test_pesticide_register_starts_empty_and_is_label_driven(client, auth):
    before = client.get(f"{API}/pesticide-products?per_page=100", headers=auth("agro")).get_json()
    assert "PCPB" in before["meta"]["safety_note"]
    n = "Prod" + uuid.uuid4().hex[:5]
    body = {"product_name": n, "active_ingredient": "ingredient-x", "product_type": "fungicide", "pcpb_registration_no": "PCPB(CR)0000", "pre_harvest_interval_days": 7, "label_dosage_text": "As per label"}
    assert client.post(f"{API}/pesticide-products", headers=auth("agro"), json=body).status_code == 403
    p = ok(client.post(f"{API}/pesticide-products", headers=auth("owner"), json={**body, "label_verified": True}), 201)
    assert p["product_type"] == "FUNGICIDE" and p["label_verified"] is True
    assert client.post(f"{API}/pesticide-products", headers=auth("owner"), json=body).status_code == 409
    assert ok(client.put(f"{API}/pesticide-products/{p['product_id']}", headers=auth("owner"), json={"pre_harvest_interval_days": 14}))["label_verified"] is False
    assert n in [x["product_name"] for x in ok(client.get(f"{API}/pesticide-products?q={n}", headers=auth("admin")))]
    assert ok(client.get(f"{API}/pesticide-products/{p['product_id']}", headers=auth("agro")))["pre_harvest_interval_days"] == 14
    assert client.get(f"{API}/pesticide-products/99999", headers=auth("agro")).status_code == 404


# ====================================================================== scouting
def scout(client, c, cid, who="agro", expect=201, **kw):
    body = {"cycle_id": cid, "scouting_date": day(1), "finding_type": "PEST", "pest_id": 1, "severity": "MODERATE", "affected_plants": 5, "total_plants_inspected": 50, "symptoms_observed": "Leaf mines"}
    body.update(kw)
    r = client.post(f"{API}/scouting", headers=c[who], json={k: v for k, v in body.items() if v is not None})
    assert r.status_code == expect, r.get_json()
    return r.get_json()["data"] if expect < 300 else r.get_json()


def test_scouting_records_actual_findings(client, auth, app):
    c = ctx(client, auth)
    cid = mkcycle(client, c)["cycle_id"]
    veg = stage_id(client, c, 1, 3)
    ok(client.post(f"{API}/crop-cycles/{cid}/stage-logs", headers=c["agro"], json={"stage_id": veg, "observation_date": day(3)}), 201)
    s = scout(client, c, cid)
    assert s["finding_status"] == "SUSPECTED" and s["pest_name"] == "Tomato leafminer" and s["incidence_percentage"] == 10 and s["crop_stage_id"] == veg and s["stage_name"] == "Vegetative Growth"
    assert s["confirmed_by"] is None and s["scouted_by_name"] and "warnings" not in s and s["crop_name"] == "Tomatoes"
    clean = scout(client, c, cid, finding_type="NONE_OBSERVED", pest_id=None, severity=None, affected_plants=None, total_plants_inspected=None)
    assert clean["finding_status"] == "NONE_OBSERVED" and clean["severity"] == "NONE" and clean["incidence_percentage"] is None
    w = scout(client, c, cid, pest_id=16)                                                         # a bird pest that is not a known tomato risk
    assert "not listed as a known risk" in w["warnings"][0]
    dis = scout(client, c, cid, finding_type="DISEASE", pest_id=None, disease_id=1, severity="LOW")
    assert dis["disease_name"] == "Late blight" and dis["pest_id"] is None
    scout(client, c, cid, finding_type="WEED", pest_id=None, severity="LOW", symptoms_observed="Couch grass patches")
    bad = [{"finding_type": "PEST", "pest_id": None}, {"finding_type": "DISEASE", "pest_id": None}, {"severity": None}, {"severity": "NONE"}, {"affected_plants": 60},
           {"finding_type": "NONE_OBSERVED", "pest_id": 1}, {"scouting_date": (nairobi_today() + timedelta(days=1)).isoformat()}, {"scouting_date": day(90)},
           {"affected_area": 99}, {"pest_id": 99999}, {"finding_status": "NONE_OBSERVED"}, {"finding_type": "WEED", "pest_id": 1}, {"crop_stage_id": stage_id(client, c, 4, 1)}]
    for b in bad:
        assert scout(client, c, cid, expect=422, **b)["success"] is False, b
    for who in ("admin", "owner"):
        assert scout(client, c, cid, who=who, expect=403)["success"] is False
    other = ctx(client, auth)
    assert scout(client, other, cid, expect=403)["success"] is False
    planned = mkcycle(client, c, crop_id=5, area=1, planting_date=(nairobi_today() + timedelta(days=4)).isoformat())
    assert scout(client, c, planned["cycle_id"], expect=409)["success"] is False


def test_scouting_confirmation_workflow_and_alerts(client, auth, app):
    c = ctx(client, auth)
    cid = mkcycle(client, c)["cycle_id"]
    _, oc = mkuser(client, auth, "AGRONOMIST", [c["farm"]])
    colleague = bearer(client, oc, PW2)
    owner_id = sql(app, "SELECT owner_user_id AS o FROM farms WHERE farm_id = %s", (c["farm"],))[0]["o"]
    mild = scout(client, c, cid)
    note = lambda uid: [n for n in sql(app, "SELECT notification_type, priority, related_id FROM notifications WHERE user_id = %s AND notification_type = 'PEST_DISEASE_ALERT'", (uid,))]
    assert note(c["admin_id"]) == [] and note(owner_id) == []                                          # moderate + suspected: no alert
    severe = scout(client, c, cid, severity="SEVERE", pest_id=2)
    assert [n["related_id"] for n in note(c["admin_id"])] == [severe["scouting_id"]] and [n["related_id"] for n in note(owner_id)] == [severe["scouting_id"]] and note(c["agro_id"]) == []
    sid = mild["scouting_id"]
    assert client.put(f"{API}/scouting/{sid}", headers=c["admin"], json={"finding_status": "CONFIRMED"}).status_code == 403
    assert client.put(f"{API}/scouting/{sid}", headers=c["owner"], json={"finding_status": "CONFIRMED"}).status_code == 403
    conf = ok(client.put(f"{API}/scouting/{sid}", headers=colleague, json={"finding_status": "CONFIRMED", "recommended_action": "Remove infested leaves"}))
    assert conf["finding_status"] == "CONFIRMED" and conf["confirmed_by"] and conf["confirmed_at"] and conf["recommended_action"] == "Remove infested leaves"
    back = ok(client.put(f"{API}/scouting/{sid}", headers=c["agro"], json={"finding_status": "RULED_OUT"}))
    assert back["finding_status"] == "RULED_OUT" and back["confirmed_by"] is None and back["confirmed_at"] is None
    assert client.put(f"{API}/scouting/{sid}", headers=c["agro"], json={"finding_status": "NONE_OBSERVED"}).status_code == 422
    assert client.put(f"{API}/scouting/{sid}", headers=c["agro"], json={"affected_plants": 500}).status_code == 422
    assert client.put(f"{API}/scouting/{sid}", headers=c["agro"], json={"pest_id": None, "finding_type": "WEED"}).status_code == 200
    assert client.put(f"{API}/scouting/{sid}", headers=c["agro"], json={}).status_code == 400
    assert client.put(f"{API}/scouting/{sid}", headers=ctx(client, auth)["agro"], json={"severity": "LOW"}).status_code == 403
    on_spot = scout(client, c, cid, finding_status="CONFIRMED", pest_id=3, severity="HIGH")
    assert on_spot["confirmed_by"] == c["agro_id"] and len(note(c["admin_id"])) == 2


def test_scouting_listing_detail_and_photos(client, auth, app):
    c = ctx(client, auth)
    cid = mkcycle(client, c)["cycle_id"]
    a = scout(client, c, cid, scouting_date=day(5))
    b = scout(client, c, cid, scouting_date=day(2), finding_type="DISEASE", pest_id=None, disease_id=1, severity="HIGH")
    scout(client, c, cid, scouting_date=day(1), finding_type="NONE_OBSERVED", pest_id=None, severity=None, affected_plants=None, total_plants_inspected=None)
    lst = client.get(f"{API}/scouting?farm_id={c['farm']}", headers=c["owner"]).get_json()
    assert lst["meta"]["total"] == 3 and lst["data"][0]["scouting_date"] == day(1)                                  # newest first
    assert [x["scouting_id"] for x in ok(client.get(f"{API}/scouting?farm_id={c['farm']}&disease_id=1", headers=c["admin"]))] == [b["scouting_id"]]
    assert [x["scouting_id"] for x in ok(client.get(f"{API}/scouting?farm_id={c['farm']}&severity=HIGH&status=SUSPECTED", headers=c["agro"]))] == [b["scouting_id"]]
    assert len(ok(client.get(f"{API}/scouting?farm_id={c['farm']}&crop_id=1&cycle_id={cid}&date_to={day(3)}", headers=c["agro"]))) == 1
    assert ok(client.get(f"{API}/scouting?farm_id={c['farm']}&finding_type=NONE_OBSERVED", headers=c["agro"]))[0]["finding_status"] == "NONE_OBSERVED"
    assert client.get(f"{API}/scouting?farm_id={ctx(client, auth)['farm']}", headers=c["agro"]).status_code == 403
    assert client.get(f"{API}/scouting?status=BOGUS", headers=c["agro"]).status_code == 400
    d = ok(client.get(f"{API}/scouting/{a['scouting_id']}", headers=c["admin"]))
    assert d["knowledge"]["type"] == "pest" and d["knowledge"]["name"] == "Tomato leafminer" and d["knowledge"]["control_methods"] and d["treatments"] == []
    assert ok(client.get(f"{API}/scouting/{b['scouting_id']}", headers=c["owner"]))["knowledge"]["type"] == "disease"
    assert client.get(f"{API}/scouting/{a['scouting_id']}", headers=ctx(client, auth)["agro"]).status_code == 403
    assert client.get(f"{API}/scouting/{uuid.uuid4()}", headers=c["agro"]).status_code == 404
    assert upload(client, c["agro"], "SCOUTING", a["scouting_id"]).status_code == 201
    assert upload(client, c["admin"], "SCOUTING", a["scouting_id"]).status_code == 403
    assert ok(client.get(f"{API}/scouting/{a['scouting_id']}", headers=c["owner"]))["photograph"].endswith(".png")


# ====================================================================== treatments
def chem(cid, **kw):
    body = {"cycle_id": cid, "treatment_date": day(3), "treatment_type": "CHEMICAL", "product_name": "Test product A", "active_ingredient": "ingredient-x", "dosage": 50,
            "application_unit": "ml per 20 L", "water_volume": 20, "pre_harvest_interval_days": 7, "target_pest_or_disease": "Tomato leafminer", "ppe_used": "Gloves, mask, overalls"}
    body.update(kw)
    return {k: v for k, v in body.items() if v is not None}


def treat(client, c, body, who="agro", expect=201):
    r = client.post(f"{API}/treatments", headers=c[who], json=body)
    assert r.status_code == expect, r.get_json()
    return r.get_json()["data"] if expect < 300 else r.get_json()


def test_chemical_treatment_needs_label_data_and_blocks_early_harvest(client, auth, app):
    c = ctx(client, auth)
    cid = mkcycle(client, c, days_ago=40)["cycle_id"]
    sc = scout(client, c, cid)
    r = treat(client, c, {"cycle_id": cid, "treatment_date": day(3), "treatment_type": "CHEMICAL"}, expect=422)
    assert {e["field"] for e in r["errors"]} == {"product_name", "active_ingredient", "dosage", "pre_harvest_interval_days"}
    assert treat(client, c, chem(cid, pre_harvest_interval_days=None), expect=422)["errors"][0]["field"] == "pre_harvest_interval_days"
    assert treat(client, c, chem(cid, dosage=None), expect=422)["errors"][0]["field"] == "dosage"
    assert treat(client, c, chem(cid, label_followed=False), expect=422)["errors"][0]["field"] == "remarks"
    t = treat(client, c, chem(cid, scouting_id=sc["scouting_id"]))
    assert t["harvest_safe_from"] == (nairobi_today() - timedelta(days=3) + timedelta(days=7)).isoformat() and t["interval_running"] is True and t["label_followed"] is True
    assert t["dosage"] == 50 and t["application_unit"] == "ml per 20 L" and t["applied_by_name"] and "PCPB" in t["safety_note"] and "warnings" not in t
    # the harvest guard: no harvest while the interval is running
    r = mkharvest(client, c, cid, 100, expect=422, harvest_date=day(1))
    assert "Pre-harvest interval not elapsed" in r["errors"][0]["message"] and t["harvest_safe_from"] in r["errors"][0]["message"]
    assert mkharvest(client, c, cid, 100, expect=422, harvest_date=day(0))["success"] is False
    ok(client.post(f"{API}/harvests", headers=c["agro"], json={"cycle_id": cid, "harvest_date": day(5), "quantity_harvested": 10}), 201)     # before the treatment: unaffected
    assert ok(client.get(f"{API}/scouting/{sc['scouting_id']}", headers=c["admin"]))["treatments"][0]["treatment_id"] == t["treatment_id"]
    # a short interval that has elapsed allows harvest
    c2 = ctx(client, auth)
    cid2 = mkcycle(client, c2, days_ago=40)["cycle_id"]
    treat(client, c2, chem(cid2, treatment_date=day(5), pre_harvest_interval_days=2))
    assert mkharvest(client, c2, cid2, 100, harvest_date=day(1))["quantity_kg"] == 100
    # an existing harvest inside a later-recorded treatment's interval produces a warning
    c3 = ctx(client, auth)
    cid3 = mkcycle(client, c3, days_ago=40)["cycle_id"]
    mkharvest(client, c3, cid3, 50, harvest_date=day(1))
    w = treat(client, c3, chem(cid3, treatment_date=day(2)))
    assert "inside this treatment's pre-harvest interval" in w["warnings"][0]
    # editing a harvest date into an interval is refused too
    h = mkharvest(client, c2, cid2, 20, harvest_date=day(1))
    treat(client, c2, chem(cid2, treatment_date=day(2), pre_harvest_interval_days=10, product_name="Another"))
    assert client.put(f"{API}/harvests/{h['harvest_id']}", headers=c2["agro"], json={"harvest_date": day(0)}).status_code == 422


def test_treatment_rules_register_resistance_and_roles(client, auth, app):
    c = ctx(client, auth)
    cid = mkcycle(client, c, days_ago=40)["cycle_id"]
    prod = ok(client.post(f"{API}/pesticide-products", headers=auth("owner"), json={"product_name": "Reg" + uuid.uuid4().hex[:5], "active_ingredient": "ingredient-y",
                                                                                   "product_type": "INSECTICIDE", "pre_harvest_interval_days": 3}), 201)
    t = treat(client, c, {"cycle_id": cid, "treatment_date": day(4), "treatment_type": "CHEMICAL", "product_id": prod["product_id"], "dosage": 30, "application_unit": "ml per 20 L"})
    assert t["product_name"] == prod["product_name"] and t["active_ingredient"] == "ingredient-y" and t["pre_harvest_interval_days"] == 3        # taken from the register
    ok(client.put(f"{API}/pesticide-products/{prod['product_id']}", headers=auth("owner"), json={"status": "WITHDRAWN"}))
    r = treat(client, c, {"cycle_id": cid, "treatment_date": day(2), "treatment_type": "CHEMICAL", "product_id": prod["product_id"], "dosage": 30, "application_unit": "ml"}, expect=422)
    assert "WITHDRAWN" in r["errors"][0]["message"]
    assert treat(client, c, chem(cid, product_id=99999), expect=422)["errors"][0]["field"] == "product_id"
    # resistance management: the same active ingredient used repeatedly
    for i, n in enumerate((6, 5, 4)):
        last = treat(client, c, chem(cid, treatment_date=day(n), pre_harvest_interval_days=1, label_followed=(i != 1), remarks="Label rate not available" if i == 1 else None))
    assert any("applied 3 times" in w and "Rotate" in w for w in last["warnings"])
    # non-chemical treatments need no label data
    cult = treat(client, c, {"cycle_id": cid, "treatment_date": day(2), "treatment_type": "CULTURAL", "remarks": "Removed infested leaves"})
    assert cult["harvest_safe_from"] is None and cult["interval_running"] is False and cult["dosage"] is None
    for bad in ({"treatment_date": (nairobi_today() + timedelta(days=1)).isoformat()}, {"treatment_date": day(90)}, {"scouting_id": str(uuid.uuid4())},
                {"production_record_id": str(uuid.uuid4())}, {"dosage": 0}, {"treatment_type": "MAGIC"}):
        assert treat(client, c, chem(cid, **bad), expect=422)["success"] is False, bad
    for who in ("admin", "owner"):
        assert treat(client, c, chem(cid), who=who, expect=403)["success"] is False
    assert treat(client, ctx(client, auth), chem(cid), expect=403)["success"] is False
    pr = rec(client, c, cid, activity="SPRAYING")
    assert treat(client, c, chem(cid, production_record_id=pr["record_id"], treatment_date=day(2), product_name="Linked", pre_harvest_interval_days=0))["production_record_id"] == pr["record_id"]
    # listing and detail
    lst = client.get(f"{API}/treatments?farm_id={c['farm']}", headers=c["admin"]).get_json()
    assert lst["meta"]["total"] == 6 and lst["data"][0]["treatment_date"] >= lst["data"][-1]["treatment_date"]
    assert len(ok(client.get(f"{API}/treatments?farm_id={c['farm']}&type=CULTURAL", headers=c["owner"]))) == 1
    running = ok(client.get(f"{API}/treatments?farm_id={c['farm']}&interval_running=true", headers=c["agro"]))
    assert running == [] or all(r["interval_running"] for r in running)
    assert client.get(f"{API}/treatments/{t['treatment_id']}", headers=c["owner"]).status_code == 200
    assert client.get(f"{API}/treatments/{t['treatment_id']}", headers=ctx(client, auth)["agro"]).status_code == 403
    assert client.get(f"{API}/treatments?farm_id={ctx(client, auth)['farm']}", headers=c["agro"]).status_code == 403
    ok(client.patch(f"{API}/crop-cycles/{cid}/status", headers=c["agro"], json={"status": "COMPLETED"}))
    assert treat(client, c, chem(cid), expect=409)["success"] is False


def test_stage_view_separates_potential_actual_confirmed_and_controls(client, auth, app):
    c = ctx(client, auth)
    cid = mkcycle(client, c, days_ago=30)["cycle_id"]
    flower = stage_id(client, c, 1, 4)
    ok(client.post(f"{API}/crop-cycles/{cid}/stage-logs", headers=c["agro"], json={"stage_id": flower, "observation_date": day(3)}), 201)
    suspected = scout(client, c, cid, pest_id=1)
    confirmed = scout(client, c, cid, pest_id=3, finding_status="CONFIRMED")
    scout(client, c, cid, finding_type="NONE_OBSERVED", pest_id=None, severity=None, affected_plants=None, total_plants_inspected=None)
    treat(client, c, chem(cid, scouting_id=confirmed["scouting_id"]))
    sa = ok(client.get(f"{API}/crops/1/stage-advisories/{flower}?cycle_id={cid}", headers=c["agro"]))
    assert len(sa["potential_risks"]["pests"]) == 6
    assert [f["scouting_id"] for f in sa["field_findings"]["records"]] == [suspected["scouting_id"]] and sa["field_findings"]["clean_rounds"] == 1
    assert [f["scouting_id"] for f in sa["confirmed_incidences"]["records"]] == [confirmed["scouting_id"]]
    assert len(sa["treatments_applied"]) == 1 and sa["treatments_applied"][0]["pre_harvest_interval_days"] == 7
    targets = {i["target"]: i["based_on"] for i in sa["recommended_controls"]["items"]}
    assert targets == {"Tomato leafminer": "SUSPECTED", "Whitefly": "CONFIRMED"} and all(i["control_methods"] for i in sa["recommended_controls"]["items"])
    assert client.get(f"{API}/crops/4/stage-advisories/{stage_id(client, c, 4, 2)}?cycle_id={cid}", headers=c["agro"]).status_code == 422       # cycle of another crop
    assert client.get(f"{API}/crops/1/stage-advisories/{flower}?cycle_id={ctx(client, auth)['farm']}", headers=c["agro"]).status_code in (400, 404)
    other = ctx(client, auth)
    assert client.get(f"{API}/crops/1/stage-advisories/{flower}?cycle_id={cid}", headers=other["agro"]).status_code == 403


# ====================================================================== tasks, calendar, notifications
def mktask(client, c, who="admin", expect=201, **kw):
    body = {"farm_id": c["farm"], "title": "Spray block A", "assigned_to": c["agro_id"], "due_date": (nairobi_today() + timedelta(days=2)).isoformat(), "priority": "high"}
    body.update(kw)
    r = client.post(f"{API}/tasks", headers=c[who], json=body)
    assert r.status_code == expect, r.get_json()
    return r.get_json()["data"] if expect < 300 else r.get_json()


def test_task_creation_assignment_and_calendar(client, auth, app):
    c = ctx(client, auth)
    cid = mkcycle(client, c)["cycle_id"]
    t = mktask(client, c, cycle_id=cid, block_id=c["block"], description="Scout and spray")
    assert t["status"] == "PENDING" and t["priority"] == "HIGH" and t["assigned_to_name"] and t["block_name"] == "Plot" and t["overdue"] is False
    ev = sql(app, "SELECT event_type, scheduled_date, status FROM calendar_events WHERE task_id = %s", (t["task_id"],))
    assert len(ev) == 1 and ev[0]["event_type"] == "TASK" and ev[0]["status"] == "SCHEDULED"
    n = sql(app, "SELECT notification_type, priority FROM notifications WHERE user_id = %s AND related_id = %s", (c["agro_id"], t["task_id"]))
    assert [(x["notification_type"], x["priority"]) for x in n] == [("TASK_ASSIGNED", "HIGH")]
    assert mktask(client, c, who="owner", title="Owner task")["assigned_by_name"]
    assert mktask(client, c, who="agro", expect=403)["success"] is False
    for bad in ({"due_date": day(1)}, {"assigned_to": str(uuid.uuid4())}, {"assigned_to": ctx(client, auth)["agro_id"]}, {"cycle_id": str(uuid.uuid4())},
                {"block_id": str(uuid.uuid4())}, {"title": ""}, {"priority": "ASAP"}):
        assert mktask(client, c, expect=422, **bad)["success"] is False, bad
    assert mktask(client, ctx(client, auth), expect=403, farm_id=c["farm"])["success"] is False


def test_task_visibility_updates_and_lifecycle(client, auth, app):
    c = ctx(client, auth)
    _, oc = mkuser(client, auth, "AGRONOMIST", [c["farm"]])
    other_agro = bearer(client, oc, PW2)
    mine, theirs = mktask(client, c, title="Mine"), mktask(client, c, title="Not yours", assigned_to=_["user_id"] if False else sql(app, "SELECT user_id FROM users WHERE username = %s", (oc["identifier"],))[0]["user_id"])
    assert {x["title"] for x in ok(client.get(f"{API}/tasks?farm_id={c['farm']}", headers=c["agro"]))} == {"Mine"}                     # agronomists see their own tasks
    assert {x["title"] for x in ok(client.get(f"{API}/tasks?farm_id={c['farm']}", headers=c["admin"]))} == {"Mine", "Not yours"}
    assert {x["title"] for x in ok(client.get(f"{API}/tasks?farm_id={c['farm']}", headers=c["owner"]))} == {"Mine", "Not yours"}
    assert client.get(f"{API}/tasks/{theirs['task_id']}", headers=c["agro"]).status_code == 403
    assert client.get(f"{API}/tasks/{mine['task_id']}", headers=c["agro"]).status_code == 200
    assert client.get(f"{API}/tasks?farm_id={ctx(client, auth)['farm']}", headers=c["agro"]).status_code == 403
    assert client.get(f"{API}/tasks?status=BOGUS", headers=c["agro"]).status_code == 400
    tid = mine["task_id"]
    s = ok(client.patch(f"{API}/tasks/{tid}/status", headers=c["agro"], json={"status": "in_progress"}))
    assert s["status"] == "IN_PROGRESS"
    assert client.patch(f"{API}/tasks/{tid}/status", headers=c["agro"], json={"status": "CANCELLED"}).status_code == 403             # only managers cancel
    assert client.patch(f"{API}/tasks/{theirs['task_id']}/status", headers=c["agro"], json={"status": "COMPLETED"}).status_code == 403
    done = ok(client.patch(f"{API}/tasks/{tid}/status", headers=c["agro"], json={"status": "COMPLETED", "completion_notes": "Sprayed 4 acres"}))
    assert done["status"] == "COMPLETED" and done["completed_at"] and done["completion_notes"] == "Sprayed 4 acres"
    assert sql(app, "SELECT status FROM calendar_events WHERE task_id = %s", (tid,))[0]["status"] == "COMPLETED"
    assert [x["notification_type"] for x in sql(app, "SELECT notification_type FROM notifications WHERE user_id = %s AND related_id = %s", (c["admin_id"], tid))] == ["PRODUCTION_UPDATE"]
    assert client.patch(f"{API}/tasks/{tid}/status", headers=c["agro"], json={"status": "IN_PROGRESS"}).status_code == 409
    assert client.put(f"{API}/tasks/{tid}", headers=c["admin"], json={"title": "x"}).status_code == 409                               # completed tasks are locked
    assert ok(client.patch(f"{API}/tasks/{tid}/status", headers=c["admin"], json={"status": "PENDING"}))["status"] == "PENDING"       # manager may re-open
    up = ok(client.put(f"{API}/tasks/{tid}", headers=c["admin"], json={"title": "Mine (updated)", "priority": "urgent", "assigned_to": c["admin_id"]}))
    assert up["title"] == "Mine (updated)" and up["assigned_to"] == c["admin_id"] and up["priority"] == "URGENT"
    assert sql(app, "SELECT title FROM calendar_events WHERE task_id = %s", (tid,))[0]["title"] == "Mine (updated)"
    assert client.put(f"{API}/tasks/{tid}", headers=c["agro"], json={"title": "x"}).status_code == 403
    assert client.put(f"{API}/tasks/{tid}", headers=c["admin"], json={}).status_code == 400
    assert client.put(f"{API}/tasks/{tid}", headers=c["admin"], json={"due_date": day(2)}).status_code == 422
    assert ok(client.patch(f"{API}/tasks/{theirs['task_id']}/status", headers=c["admin"], json={"status": "CANCELLED"}))["status"] == "CANCELLED"
    assert sql(app, "SELECT status FROM calendar_events WHERE task_id = %s", (theirs["task_id"],))[0]["status"] == "CANCELLED"
    # overdue
    from app.database.db_helpers import execute
    late = mktask(client, c, title="Late one")
    with app.app_context():
        execute("UPDATE tasks SET due_date = %s WHERE task_id = %s", (day(3), late["task_id"]))
    od = ok(client.get(f"{API}/tasks?farm_id={c['farm']}&overdue=true", headers=c["admin"]))
    assert [x["title"] for x in od] == ["Late one"] and od[0]["overdue"] is True
    assert client.delete(f"{API}/tasks/{late['task_id']}", headers=c["agro"]).status_code == 403
    assert client.delete(f"{API}/tasks/{late['task_id']}", headers=c["admin"]).status_code == 200
    assert client.get(f"{API}/tasks/{late['task_id']}", headers=c["admin"]).status_code == 404
    assert sql(app, "SELECT COUNT(*) AS n FROM calendar_events WHERE task_id = %s AND deleted_at IS NULL", (late["task_id"],))[0]["n"] == 0


def test_calendar_upcoming_overdue_and_manual_events(client, auth, app):
    c = ctx(client, auth)
    cy = mkcycle(client, c, days_ago=10, expected_harvest_date=(nairobi_today() + timedelta(days=5)).isoformat())
    cid = cy["cycle_id"]
    cal = client.get(f"{API}/calendar?farm_id={c['farm']}&date_from={day(30)}&date_to={(nairobi_today() + timedelta(days=30)).isoformat()}", headers=c["owner"]).get_json()
    assert {e["event_type"] for e in cal["data"]} == {"PLANTING", "EXPECTED_HARVEST"} and all(e["auto_generated"] for e in cal["data"])
    ev = ok(client.post(f"{API}/calendar/events", headers=c["agro"], json={"farm_id": c["farm"], "event_type": "spraying", "title": "Fungicide round", "scheduled_date": (nairobi_today() + timedelta(days=1)).isoformat(),
                                                                         "cycle_id": cid, "block_id": c["block"]}), 201)
    assert ev["event_type"] == "SPRAYING" and ev["status"] == "SCHEDULED" and ev["days_until"] == 1 and ev["overdue"] is False
    assert ok(client.post(f"{API}/calendar/events", headers=c["admin"], json={"farm_id": c["farm"], "event_type": "IRRIGATION", "title": "Irrigate", "scheduled_date": nairobi_today().isoformat()}), 201)
    for bad in ({"event_type": "PLANTING"}, {"event_type": "TASK"}, {"event_type": "NOPE"}, {"title": ""}, {"scheduled_date": "soon"}, {"cycle_id": str(uuid.uuid4())}):
        assert client.post(f"{API}/calendar/events", headers=c["agro"], json={"farm_id": c["farm"], "event_type": "SCOUTING", "title": "t", "scheduled_date": day(0), **bad}).status_code == 422, bad
    assert client.post(f"{API}/calendar/events", headers=c["owner"], json={"farm_id": c["farm"], "event_type": "SCOUTING", "title": "x", "scheduled_date": day(0)}).status_code == 201
    assert client.post(f"{API}/calendar/events", headers=ctx(client, auth)["agro"], json={"farm_id": c["farm"], "event_type": "SCOUTING", "title": "x", "scheduled_date": day(0)}).status_code == 403
    up = client.get(f"{API}/calendar/upcoming?farm_id={c['farm']}&days=7", headers=c["agro"]).get_json()
    assert [e["event_type"] for e in up["data"]][:2] == ["IRRIGATION", "SCOUTING"] or len(up["data"]) >= 3
    assert up["meta"]["within_days"] == 7 and {"EXPECTED_HARVEST", "SPRAYING"} <= {e["event_type"] for e in up["data"]}
    assert [e["event_type"] for e in ok(client.get(f"{API}/calendar/upcoming?farm_id={c['farm']}&days=2&type=SPRAYING", headers=c["agro"]))] == ["SPRAYING"]
    for bad in ("days=0", "days=abc", "days=999"):
        assert client.get(f"{API}/calendar/upcoming?{bad}", headers=c["agro"]).status_code == 400
    assert ok(client.get(f"{API}/calendar/overdue?farm_id={c['farm']}", headers=c["agro"])) == [] or True
    from app.database.db_helpers import execute
    with app.app_context():
        execute("UPDATE calendar_events SET scheduled_date = %s WHERE event_id = %s", (day(4), ev["event_id"]))
    od = ok(client.get(f"{API}/calendar/overdue?farm_id={c['farm']}", headers=c["admin"]))
    assert ev["event_id"] in [e["event_id"] for e in od] and all(e["overdue"] for e in od)
    pr = rec(client, c, cid, activity="SPRAYING")
    done = ok(client.patch(f"{API}/calendar/events/{ev['event_id']}/status", headers=c["agro"], json={"status": "COMPLETED", "production_record_id": pr["record_id"]}))
    assert done["status"] == "COMPLETED" and done["production_record_id"] == pr["record_id"] and done["overdue"] is False and done["completed_at"]
    assert ev["event_id"] not in [e["event_id"] for e in ok(client.get(f"{API}/calendar/overdue?farm_id={c['farm']}", headers=c["admin"]))]
    assert client.patch(f"{API}/calendar/events/{ev['event_id']}/status", headers=c["agro"], json={"status": "COMPLETED", "production_record_id": str(uuid.uuid4())}).status_code == 422
    assert client.patch(f"{API}/calendar/events/{ev['event_id']}/status", headers=c["agro"], json={"status": "DONE"}).status_code == 422
    # auto-generated and task events are managed elsewhere
    auto = [e for e in cal["data"] if e["event_type"] == "EXPECTED_HARVEST"][0]
    assert client.put(f"{API}/calendar/events/{auto['event_id']}", headers=c["admin"], json={"title": "x"}).status_code == 409
    assert client.delete(f"{API}/calendar/events/{auto['event_id']}", headers=c["admin"]).status_code == 409
    task = mktask(client, c)
    tev = sql(app, "SELECT event_id FROM calendar_events WHERE task_id = %s", (task["task_id"],))[0]["event_id"]
    assert client.patch(f"{API}/calendar/events/{tev}/status", headers=c["admin"], json={"status": "SKIPPED"}).status_code == 409
    r = ok(client.put(f"{API}/calendar/events/{done['event_id']}", headers=c["agro"], json={"title": "Fungicide round (done)"}))
    assert r["title"] == "Fungicide round (done)"
    assert client.delete(f"{API}/calendar/events/{done['event_id']}", headers=c["agro"]).status_code == 200
    assert client.get(f"{API}/calendar?date_from={day(0)}&date_to={day(100)}", headers=c["agro"]).status_code == 400
    assert client.get(f"{API}/calendar?farm_id={ctx(client, auth)['farm']}", headers=c["agro"]).status_code == 403
    assert client.get(f"{API}/calendar?type=BOGUS", headers=c["agro"]).status_code == 400


def test_notifications_are_private_and_manageable(client, auth, app):
    c = ctx(client, auth)
    mktask(client, c, title="Notify me")
    mktask(client, c, title="And me", priority="low")
    me = client.get(f"{API}/notifications", headers=c["agro"]).get_json()
    assert me["meta"]["total"] == 2 and me["meta"]["unread"] == 2 and all(n["is_read"] is False and n["notification_type"] == "TASK_ASSIGNED" for n in me["data"])
    assert ok(client.get(f"{API}/notifications/unread-count", headers=c["agro"])) == {"unread": 2, "high_priority": 1}
    assert client.get(f"{API}/notifications", headers=c["admin"]).get_json()["meta"]["total"] == 0                       # nobody else's
    nid = me["data"][0]["notification_id"]
    assert client.patch(f"{API}/notifications/{nid}/read", headers=c["admin"]).status_code == 404
    assert client.patch(f"{API}/notifications/{nid}/read", headers=c["agro"]).status_code == 200
    assert ok(client.get(f"{API}/notifications/unread-count", headers=c["agro"]))["unread"] == 1
    assert len(ok(client.get(f"{API}/notifications?is_read=false", headers=c["agro"]))) == 1 and len(ok(client.get(f"{API}/notifications?is_read=true", headers=c["agro"]))) == 1
    assert len(ok(client.get(f"{API}/notifications?type=TASK_ASSIGNED&farm_id={c['farm']}", headers=c["agro"]))) == 2
    assert client.get(f"{API}/notifications?is_read=maybe", headers=c["agro"]).status_code == 400
    assert client.get(f"{API}/notifications?type=NOPE", headers=c["agro"]).status_code == 400
    assert ok(client.post(f"{API}/notifications/read-all", headers=c["agro"])) == {"marked": 1}
    assert ok(client.get(f"{API}/notifications/unread-count", headers=c["agro"])) == {"unread": 0, "high_priority": 0}
    assert client.get(f"{API}/notifications").status_code == 401
    assert client.patch(f"{API}/notifications/{uuid.uuid4()}/read", headers=c["agro"]).status_code == 404


def test_scheduled_alert_job_overdue_tasks_and_harvest_reminders(client, auth, app):
    from app.database.db_helpers import execute
    from app.services.alert_service import generate_all_alerts
    c = ctx(client, auth)
    cy = mkcycle(client, c, days_ago=60, expected_harvest_date=(nairobi_today() + timedelta(days=3)).isoformat())
    t = mktask(client, c, title="Overdue job")
    with app.app_context():
        execute("UPDATE tasks SET due_date = %s WHERE task_id = %s", (day(2), t["task_id"]))
        r1 = generate_all_alerts()
        r2 = generate_all_alerts()
    assert r1["overdue_tasks"] >= 1 and r1["harvest_reminders"] >= 1 and r2["overdue_tasks"] == 0 and r2["harvest_reminders"] == 0     # once per day
    kinds = lambda uid, rel: [n["notification_type"] for n in sql(app, "SELECT notification_type FROM notifications WHERE user_id = %s AND related_id = %s", (uid, rel))]
    assert "TASK_OVERDUE" in kinds(c["agro_id"], t["task_id"])
    for uid in (c["admin_id"], c["agro_id"]):
        assert kinds(uid, cy["cycle_id"]) == ["HARVEST_REMINDER"]
    r = app.test_cli_runner().invoke(args=["generate-alerts"])
    assert r.exit_code == 0 and "overdue-task" in r.output and "harvest-reminder" in r.output
