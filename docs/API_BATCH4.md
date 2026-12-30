# API reference - Batch 4 (weather, pest and disease, scouting, treatments, tasks, calendar, notifications)

Weather monitoring, the crop-health knowledge base, scouting and treatments, tasks, the activity calendar and notifications.

Base URL: `/api/v1`. Send `Authorization: Bearer <access_token>` on every endpoint except those marked Public. Every response uses the envelope `{"success", "message", "data"[, "meta"]}` or, on failure, `{"success": false, "message", "errors": []}`.

Status codes: 200 OK - 201 created - 400 invalid request - 401 not authenticated - 403 not permitted - 404 not found - 409 conflict (duplicate, wrong state) - 422 validation / business rule - 429 rate limited - 500 server error.

All examples below are **real responses** captured from the running API.

List endpoints accept `page`, `per_page` (max 100), `sort_by`, `sort_dir` and return `meta: {page, per_page, total, total_pages}`.

## Endpoint summary

| Method | URL | Who | Purpose |
|---|---|---|---|
| POST | `/api/v1/weather/refresh/{farm_id}` | AGRONOMIST | Fetches observations and the 7-day forecast for the farm's GPS point from the weather provider (Open-Meteo), caches them in MySQL and regenerates the farm's alerts |
| GET | `/api/v1/weather/current/{farm_id}` | OWNER, ADMIN, AGRONOMIST of the farm | Latest OBSERVED conditions plus today's FORECAST (labelled `type`), the active alerts and cache information |
| GET | `/api/v1/weather/forecast/{farm_id}` | OWNER, ADMIN, AGRONOMIST of the farm | FORECAST only: min/max temperature, rain probability and expected rain (mm), humidity, wind speed, description |
| GET | `/api/v1/weather/history/{farm_id}` | OWNER, ADMIN, AGRONOMIST of the farm | Stored daily OBSERVATIONS (default last 30 days) with a summary |
| GET | `/api/v1/weather/alerts/{farm_id}` | OWNER, ADMIN, AGRONOMIST of the farm | Rule-based agricultural alerts (heavy rain, heat, cold/frost, strong wind, spray warnings, irrigation advisories, disease-pressure spells) |
| GET | `/api/v1/crop-cycles/{cycle_id}/weather` | OWNER, ADMIN, AGRONOMIST of the farm | Rainfall and temperature the cycle has experienced since planting (with coverage of cached days) plus the coming forecast total |
| GET | `/api/v1/pests` | OWNER, ADMIN, AGRONOMIST | Filters: crop_id, q, type, status (default ACTIVE) |
| GET | `/api/v1/pests/1` | OWNER, ADMIN, AGRONOMIST | Full entry with the crops/stages it is a possible risk for |
| GET | `/api/v1/diseases` | OWNER, ADMIN, AGRONOMIST | Same filters (type = FUNGUS, OOMYCETE, BACTERIUM, VIRUS, ...) |
| GET | `/api/v1/crops/1/pests` | OWNER, ADMIN, AGRONOMIST | POTENTIAL risks for the crop at this stage (plus risks that apply at all stages): symptoms to look for, favourable conditions, prevention and control |
| GET | `/api/v1/crops/1/advisories` | OWNER, ADMIN, AGRONOMIST | Agronomic advisories for the stage (and crop-wide ones) |
| GET | `/api/v1/crops/1/stage-advisories/{stage_flower}` | OWNER, ADMIN, AGRONOMIST | For tomatoes at flowering: potential pests and diseases, what to look for, conditions that favour them, preventive practices and advisories |
| POST | `/api/v1/pests` | OWNER (advisory.manage) | The knowledge base is editable |
| PUT | `/api/v1/pests/{new_pest_id}` | OWNER | Records who verified it and when |
| POST | `/api/v1/crops/1/pests` | OWNER | Creates a potential-risk link |
| POST | `/api/v1/crops/1/advisories` | OWNER | PUT /advisories/{id} edits one |
| POST | `/api/v1/pesticide-products` | OWNER | The register starts EMPTY and the system never supplies doses or intervals |
| GET | `/api/v1/pesticide-products` | OWNER, ADMIN, AGRONOMIST | Filters: q, type, status (ACTIVE, INACTIVE, WITHDRAWN) |
| POST | `/api/v1/scouting` | AGRONOMIST | New findings are SUSPECTED |
| PUT | `/api/v1/scouting/{scouting_id}` | AGRONOMIST | SUSPECTED -> CONFIRMED (or RULED_OUT) |
| GET | `/api/v1/scouting` | OWNER, ADMIN, AGRONOMIST (scoped) | Filters: farm_id, cycle_id, block_id, crop_id, pest_id, disease_id, finding_type, status, severity, date_from, date_to |
| GET | `/api/v1/scouting/{scouting_id}` | OWNER, ADMIN, AGRONOMIST | The record, the knowledge-base entry for the pest/disease, treatments applied in response and attached files |
| POST | `/api/v1/treatments` | AGRONOMIST | Records what was ACTUALLY applied |
| GET | `/api/v1/treatments` | OWNER, ADMIN, AGRONOMIST (scoped) | Filters: farm_id, cycle_id, scouting_id, type, interval_running, date_from, date_to |
| POST | `/api/v1/harvests` | AGRONOMIST (422) | Food-safety guard: a harvest dated before the earliest safe harvest date of a chemical treatment cannot be recorded |
| POST | `/api/v1/tasks` | OWNER, ADMIN | The assignee is notified and the task appears on the farm calendar |
| GET | `/api/v1/tasks` | Everyone (managers see all tasks of their farms, others only their own) | Filters: farm_id, status, priority, assigned_to, cycle_id, due_from, due_to, overdue=true, q |
| PATCH | `/api/v1/tasks/{task_id}/status` | Assignee or manager | Assignees may start or complete their own tasks; only managers cancel or re-open |
| GET | `/api/v1/tasks/{task_id}` | Manager or assignee | PUT updates (OWNER, ADMIN), DELETE soft-deletes |
| POST | `/api/v1/calendar/events` | OWNER, ADMIN, AGRONOMIST | Manual activities: FERTILIZER_APPLICATION, SPRAYING, IRRIGATION, SCOUTING, WEEDING, PRUNING, OTHER |
| GET | `/api/v1/calendar/upcoming` | OWNER, ADMIN, AGRONOMIST (scoped) | SCHEDULED activities from today to today+days |
| GET | `/api/v1/calendar` | OWNER, ADMIN, AGRONOMIST (scoped) | Filters: date_from, date_to (max 366 days), type, status, cycle_id, block_id |
| GET | `/api/v1/calendar/overdue` | OWNER, ADMIN, AGRONOMIST (scoped) | SCHEDULED activities whose date has passed |
| PATCH | `/api/v1/calendar/events/{event_id}/status` | OWNER, ADMIN, AGRONOMIST | Optionally link the production record that fulfilled it (`production_record_id`) |
| GET | `/api/v1/notifications` | Everyone (own notifications only) | Low stock, expiring inputs, weather alerts, production updates, pending approvals, harvest reminders, pest/disease alerts, tasks |
| GET | `/api/v1/notifications/unread-count` | Everyone | For the header badge |
| PATCH | `/api/v1/notifications/{notification_id}/read` | Everyone | POST /notifications/read-all marks all of them |

## 1. Weather (OWNER, ADMIN, AGRONOMIST view; AGRONOMIST refreshes)

### Refresh weather

`POST /api/v1/weather/refresh/{farm_id}`

**Who:** AGRONOMIST  
**Purpose:** Fetches observations and the 7-day forecast for the farm's GPS point from the weather provider (Open-Meteo), caches them in MySQL and regenerates the farm's alerts. `history_days` (1-366) back-fills past days. One manual refresh per location every 5 minutes; a provider outage returns 502 and the cache stays usable. A scheduled job (`flask --app run refresh-weather`) does this every few hours.

**Response 200**
```json
{
  "success": true,
  "message": "Weather refreshed",
  "data": {
    "observations_stored": 8,
    "forecasts_stored": 7,
    "data_source": "open-meteo",
    "alerts_created": 3,
    "location": {
      "location_id": "eac42113-1d62-4538-a69c-97f179a2a312",
      "location_name": "Kinangop Highlands Farm (farm)",
      "latitude": -0.6667,
      "longitude": 36.6,
      "altitude": 2400
    }
  }
}
```

### Current weather

`GET /api/v1/weather/current/{farm_id}`

**Who:** OWNER, ADMIN, AGRONOMIST of the farm  
**Purpose:** Latest OBSERVED conditions plus today's FORECAST (labelled `type`), the active alerts and cache information. Served from MySQL; refreshed automatically when older than `weather_cache_minutes`. If the provider is down the cached data is returned with `stale: true`; with no cache the answer is 503: nothing is ever invented.

**Response 200**
```json
{
  "success": true,
  "message": "Current weather retrieved",
  "data": {
    "type": "observation",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "location": {
      "location_id": "eac42113-1d62-4538-a69c-97f179a2a312",
      "location_name": "Kinangop Highlands Farm (farm)",
      "latitude": -0.6667,
      "longitude": 36.6,
      "altitude": 2400
    },
    "observed_at": "2026-12-23T00:19:00",
    "temperature": 19.4,
    "rainfall": 0.2,
    "humidity": 81.0,
    "wind_speed": 13.0,
    "wind_direction": 220,
    "data_source": "open-meteo",
    "units": {
      "temperature": "C",
      "rainfall": "mm",
      "humidity": "%",
      "wind_speed": "km/h",
      "wind_direction": "degrees"
    },
    "today_forecast": {
      "type": "forecast",
      "forecast_date": "2026-12-23",
      "temperature_min": 9.0,
      "temperature_max": 22.5,
      "rainfall_probability": 40.0,
      "expected_rainfall": 2.0,
      "humidity": 75.0,
      "wind_speed": 18.0,
      "weather_description": "Overcast"
    },
    "active_alerts": [
      {
        "alert_id": "3e83a85a-143e-4afc-81a5-649bb99b4204",
        "alert_type": "HEAVY_RAIN",
        "alert_title": "Heavy rain forecast on 2026-12-25",
        "severity": "MEDIUM",
        "basis": "FORECAST",
        "start_datetime": "2026-12-25T00:00:00",
        "end_datetime": "2026-12-25T23:59:59"
      },
      {
        "alert_id": "d5eea167-8343-4354-bf35-16c387b76dc9",
        "alert_type": "SPRAY_WARNING",
        "alert_title": "Rain expected on 2026-12-24 - avoid spraying",
        "severity": "LOW",
        "basis": "FORECAST",
        "start_datetime": "2026-12-24T00:00:00",
        "end_datetime": "2026-12-24T23:59:59"
      },
      "..."
    ],
    "cache": {
      "fetched_at": "2026-12-23T00:19:25",
      "cache_age_minutes": 0,
      "refreshed_now": false,
      "stale": false,
      "provider_error": null
    }
  }
}
```

### 7-day forecast

`GET /api/v1/weather/forecast/{farm_id}?days=7`

**Who:** OWNER, ADMIN, AGRONOMIST of the farm  
**Purpose:** FORECAST only: min/max temperature, rain probability and expected rain (mm), humidity, wind speed, description. `days` 1-7.

**Response 200**
```json
{
  "success": true,
  "message": "Forecast retrieved",
  "data": {
    "type": "forecast",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "location": {
      "location_id": "eac42113-1d62-4538-a69c-97f179a2a312",
      "location_name": "Kinangop Highlands Farm (farm)",
      "latitude": -0.6667,
      "longitude": 36.6,
      "altitude": 2400
    },
    "days": [
      {
        "forecast_date": "2026-12-23",
        "temperature_min": 9.0,
        "temperature_max": 22.5,
        "rainfall_probability": 40.0,
        "expected_rainfall": 2.0,
        "humidity": 75.0,
        "wind_speed": 18.0,
        "weather_description": "Overcast",
        "data_source": "open-meteo",
        "fetched_at": "2026-12-23T00:19:25"
      },
      {
        "forecast_date": "2026-12-24",
        "temperature_min": 9.5,
        "temperature_max": 21.0,
        "rainfall_probability": 75.0,
        "expected_rainfall": 6.5,
        "humidity": 82.0,
        "wind_speed": 18.0,
        "weather_description": "Slight rain",
        "data_source": "open-meteo",
        "fetched_at": "2026-12-23T00:19:25"
      },
      "..."
    ],
    "units": {
      "temperature": "C",
      "rainfall": "mm",
      "rainfall_probability": "%",
      "humidity": "%",
      "wind_speed": "km/h"
    },
    "totals": {
      "expected_rainfall_mm": 52.9
    },
    "cache": {
      "fetched_at": "2026-12-23T00:19:25",
      "cache_age_minutes": 0,
      "refreshed_now": false,
      "stale": false,
      "provider_error": null
    }
  }
}
```

### Weather history

`GET /api/v1/weather/history/{farm_id}?per_page=5`

**Who:** OWNER, ADMIN, AGRONOMIST of the farm  
**Purpose:** Stored daily OBSERVATIONS (default last 30 days) with a summary. `date_from`/`date_to` or `cycle_id` (the cycle's planting-to-harvest period).

**Response 200**
```json
{
  "success": true,
  "message": "Weather history retrieved",
  "data": [
    {
      "date": "2026-12-22",
      "temperature_min": 9.5,
      "temperature_max": 22.0,
      "rainfall": 3.2,
      "humidity": 78.0,
      "wind_speed": 14.0,
      "solar_radiation": 16.8,
      "data_source": "open-meteo"
    },
    {
      "date": "2026-12-21",
      "temperature_min": 9.5,
      "temperature_max": 22.0,
      "rainfall": 0.0,
      "humidity": 78.0,
      "wind_speed": 14.0,
      "solar_radiation": 16.8,
      "data_source": "open-meteo"
    },
    "..."
  ],
  "meta": {
    "page": 1,
    "per_page": 5,
    "total": 7,
    "total_pages": 2,
    "summary": {
      "type": "observation",
      "date_from": "2026-11-24",
      "date_to": "2026-12-23",
      "observed_days": 7,
      "rainfall_total_mm": 12.8,
      "rainy_days": 4,
      "avg_max_temperature": 22.0,
      "avg_min_temperature": 9.5,
      "hottest_day_c": 22.0,
      "coldest_night_c": 9.5
    },
    "location": {
      "location_id": "eac42113-1d62-4538-a69c-97f179a2a312",
      "location_name": "Kinangop Highlands Farm (farm)",
      "latitude": -0.6667,
      "longitude": 36.6,
      "altitude": 2400
    }
  }
}
```

### Weather alerts

`GET /api/v1/weather/alerts/{farm_id}`

**Who:** OWNER, ADMIN, AGRONOMIST of the farm  
**Purpose:** Rule-based agricultural alerts (heavy rain, heat, cold/frost, strong wind, spray warnings, irrigation advisories, disease-pressure spells). `basis` says whether an alert rests on an OBSERVATION or a FORECAST. Filter `status`: ACTIVE (default), EXPIRED, DISMISSED.

**Response 200**
```json
{
  "success": true,
  "message": "Weather alerts retrieved",
  "data": [
    {
      "alert_id": "89188028-aad8-4cc6-bc16-8800fea6f5e8",
      "alert_type": "DISEASE_PRESSURE",
      "alert_title": "Wet, humid spell forecast from 2026-12-24",
      "alert_description": "3 consecutive wet, humid days are forecast. Such weather favours many fungal and bacterial diseases of Tomatoes. This is an indicative warning only: scout fields and read the crop advisories.",
      "severity": "LOW",
      "basis": "FORECAST",
      "source": "RULE_ENGINE",
      "start_datetime": "2026-12-24T00:00:00",
      "end_datetime": "2026-12-26T23:59:59",
      "status": "ACTIVE",
      "created_at": "2026-12-23T00:19:25"
    },
    {
      "alert_id": "d5eea167-8343-4354-bf35-16c387b76dc9",
      "alert_type": "SPRAY_WARNING",
      "alert_title": "Rain expected on 2026-12-24 - avoid spraying",
      "alert_description": "Rain is likely (75% chance, about 6.5 mm). Products applied shortly before rain can wash off; follow the label's rain-free period and re-entry/pre-harvest intervals when planning applications.",
      "severity": "LOW",
      "basis": "FORECAST",
      "source": "RULE_ENGINE",
      "start_datetime": "2026-12-24T00:00:00",
      "end_datetime": "2026-12-24T23:59:59",
      "status": "ACTIVE",
      "created_at": "2026-12-23T00:19:25"
    },
    "..."
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 3,
    "total_pages": 1
  }
}
```

### Weather experienced by a cycle

`GET /api/v1/crop-cycles/{cycle_id}/weather`

**Who:** OWNER, ADMIN, AGRONOMIST of the farm  
**Purpose:** Rainfall and temperature the cycle has experienced since planting (with coverage of cached days) plus the coming forecast total.

**Response 200**
```json
{
  "success": true,
  "message": "Cycle weather retrieved",
  "data": {
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "crop_name": "Tomatoes",
    "location": {
      "location_id": "eac42113-1d62-4538-a69c-97f179a2a312",
      "location_name": "Kinangop Highlands Farm (farm)",
      "latitude": -0.6667,
      "longitude": 36.6,
      "altitude": 2400
    },
    "observed": {
      "type": "observation",
      "from": "2026-11-22",
      "to": "2026-12-22",
      "cycle_days": 31,
      "observed_days": 7,
      "coverage_pct": 22.6,
      "rainfall_total_mm": 12.8,
      "rainy_days": 4,
      "avg_max_temperature": 22.0,
      "avg_min_temperature": 9.5,
      "hottest_day_c": 22.0,
      "coldest_night_c": 9.5,
      "note": "Observed values come from the provider's analysis for the farm's GPS point; coverage shows how many cycle days are cached. Refresh with history_days to backfill."
    },
    "forecast": {
      "type": "forecast",
      "days": 7,
      "expected_rainfall_mm": 52.9
    }
  }
}
```

### Refresh too soon

`POST /api/v1/weather/refresh/{farm_id}`

**Who:** AGRONOMIST (429)  
**Purpose:** Protects the provider and your quota.

**Response 429**
```json
{
  "success": false,
  "message": "Weather was refreshed 0 minute(s) ago. Please wait at least 5 minutes",
  "errors": []
}
```

### Admin tries to refresh

`POST /api/v1/weather/refresh/{farm_id}`

**Who:** ADMIN (403)  
**Purpose:** Refreshing is an agronomist permission (weather.refresh).

**Response 403**
```json
{
  "success": false,
  "message": "Your role on this farm is not permitted to perform this action",
  "errors": []
}
```

## 2. Pest and disease knowledge base

### List pests

`GET /api/v1/pests?crop_id=1&per_page=4`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** Filters: crop_id, q, type, status (default ACTIVE). `verified` tells whether an agronomist has validated the entry; the seeded starter content is unverified until reviewed.

**Response 200**
```json
{
  "success": true,
  "message": "Pests retrieved",
  "data": [
    {
      "id": 2,
      "name": "African bollworm",
      "scientific_name": "Helicoverpa armigera",
      "type": "INSECT",
      "description": "Polyphagous moth; larvae feed on flowers, fruits and pods of tomato, beans, maize cobs and others.",
      "status": "ACTIVE",
      "verified": false,
      "crops": "Beans, Tomatoes"
    },
    {
      "id": 4,
      "name": "Aphids",
      "scientific_name": "Aphididae (e.g. Myzus persicae, Aphis fabae)",
      "type": "INSECT",
      "description": "Soft-bodied sap-sucking insects that weaken plants and transmit plant viruses.",
      "status": "ACTIVE",
      "verified": false,
      "crops": "Beans, Potatoes, Tomatoes"
    },
    "..."
  ],
  "meta": {
    "page": 1,
    "per_page": 4,
    "total": 8,
    "total_pages": 2
  }
}
```

### Get a pest

`GET /api/v1/pests/1`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** Full entry with the crops/stages it is a possible risk for. Being listed means POSSIBLE, not present.

**Response 200**
```json
{
  "success": true,
  "message": "Pest retrieved",
  "data": {
    "pest_id": 1,
    "pest_name": "Tomato leafminer",
    "scientific_name": "Tuta absoluta",
    "pest_type": "INSECT",
    "description": "Moth whose larvae mine leaves, stems and fruits of tomato and other solanaceous crops; can cause very high losses if unmanaged.",
    "symptoms": "Irregular blotch mines in leaves; tunnels in stems; small holes with frass on fruits and calyx.",
    "favourable_conditions": "Warm, dry conditions; continuous tomato cropping; volunteer solanaceous hosts.",
    "prevention_methods": "Clean seedlings; remove and destroy infested plant debris; crop rotation away from solanaceous crops; pheromone traps for monitoring; screened nurseries.",
    "control_methods": "Integrated approach: pheromone trapping, removal of infested leaves, biological agents where available. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.",
    "image": null,
    "status": "ACTIVE",
    "verified_by": null,
    "verified_at": null,
    "updated_by": null,
    "updated_at": "2026-12-22T21:19:20",
    "verified_by_name": null,
    "verified": false,
    "crops": [
      {
        "link_id": 1,
        "crop_id": 1,
        "crop_name": "Tomatoes",
        "stage_id": 3,
        "stage_name": "Vegetative Growth",
        "risk_level": "HIGH",
        "risk_note": "Potential risk - confirm by scouting"
      },
      {
        "link_id": 2,
        "crop_id": 1,
        "crop_name": "Tomatoes",
        "stage_id": 4,
        "stage_name": "Flowering",
        "risk_level": "HIGH",
        "risk_note": "Potential risk - confirm by scouting"
      },
      "..."
    ],
    "note": "Knowledge-base entry. Listing a crop here means the problem is POSSIBLE on it, not that it is present."
  }
}
```

### Search diseases

`GET /api/v1/diseases?q=blight`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** Same filters (type = FUNGUS, OOMYCETE, BACTERIUM, VIRUS, ...).

**Response 200**
```json
{
  "success": true,
  "message": "Diseases retrieved",
  "data": [
    {
      "id": 2,
      "name": "Early blight",
      "causal_organism": "Alternaria solani",
      "type": "FUNGUS",
      "description": "Common leaf spot disease of tomato and potato, worse on stressed plants.",
      "status": "ACTIVE",
      "verified": false,
      "crops": "Potatoes, Tomatoes"
    },
    {
      "id": 1,
      "name": "Late blight",
      "causal_organism": "Phytophthora infestans",
      "type": "OOMYCETE",
      "description": "Destructive foliar and tuber disease of potato and tomato.",
      "status": "ACTIVE",
      "verified": false,
      "crops": "Potatoes, Tomatoes"
    },
    "..."
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 4,
    "total_pages": 1
  }
}
```

### Potential pests at a growth stage

`GET /api/v1/crops/1/pests?stage_id={stage_flower}`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** POTENTIAL risks for the crop at this stage (plus risks that apply at all stages): symptoms to look for, favourable conditions, prevention and control. Explicitly labelled as not evidence of presence. `/crops/{id}/diseases` works the same way.

**Response 200**
```json
{
  "success": true,
  "message": "Potential pests retrieved",
  "data": {
    "crop": {
      "crop_id": 1,
      "crop_name": "Tomatoes"
    },
    "stage": {
      "stage_id": 4,
      "stage_name": "Flowering",
      "stage_order": 4
    },
    "type": "potential_risk",
    "note": "These are POSSIBLE problems for the crop (and stage). They are NOT evidence that any is present: confirm by scouting.",
    "pests": [
      {
        "link_id": 2,
        "id": 1,
        "name": "Tomato leafminer",
        "scientific_name": "Tuta absoluta",
        "type": "INSECT",
        "stage_id": 4,
        "stage_name": "Flowering",
        "risk_level": "HIGH",
        "risk_note": "Potential risk - confirm by scouting",
        "symptoms": "Irregular blotch mines in leaves; tunnels in stems; small holes with frass on fruits and calyx.",
        "favourable_conditions": "Warm, dry conditions; continuous tomato cropping; volunteer solanaceous hosts.",
        "prevention_methods": "Clean seedlings; remove and destroy infested plant debris; crop rotation away from solanaceous crops; pheromone traps for monitoring; screened nurseries.",
        "control_methods": "Integrated approach: pheromone trapping, removal of infested leaves, biological agents where available. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.",
        "verified": false,
        "applies_to": "Flowering"
      },
      {
        "link_id": 8,
        "id": 3,
        "name": "Whitefly",
        "scientific_name": "Bemisia tabaci",
        "type": "INSECT",
        "stage_id": 4,
        "stage_name": "Flowering",
        "risk_level": "HIGH",
        "risk_note": "Potential risk - confirm by scouting",
        "symptoms": "Tiny white insects on underside of leaves that fly up when disturbed; yellowing; honeydew and sooty mould.",
        "favourable_conditions": "Warm, dry weather; dense, weedy crops; neighbouring infected crops.",
        "prevention_methods": "Use clean seedlings; yellow sticky traps for monitoring; weed control; remove infected plants early; reflective mulches.",
        "control_methods": "Integrated approach combining traps, sanitation and biological control. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.",
        "verified": false,
        "applies_to": "Flowering"
      },
      "..."
    ],
    "safety_note": "Only use pesticides registered by PCPB (Kenya) for the crop; follow the product label for dose, water volume, protective equipment, re-entry and pre-harvest intervals, and rotate modes of action to delay resistance. These notes are general guidance, not a prescription."
  }
}
```

### Crop advisories

`GET /api/v1/crops/1/advisories?stage_id={stage_flower}`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** Agronomic advisories for the stage (and crop-wide ones). Filters: stage_id, category, status.

**Response 200**
```json
{
  "success": true,
  "message": "Advisories retrieved",
  "data": [
    {
      "advisory_id": 2,
      "crop_id": 1,
      "stage_id": null,
      "stage_name": null,
      "advisory_category": "SAFETY",
      "advisory_title": "Pesticide safety and pre-harvest intervals for tomatoes",
      "advisory_description": "Tomatoes are harvested repeatedly, so pre-harvest intervals (PHI) strongly affect picking schedules.",
      "recommended_action": "Read the label before every application; wear required PPE; record the PHI and earliest harvest date; do not harvest before PHI has elapsed; rotate modes of action.",
      "application_method": "Follow label dose and water volume exactly; calibrate sprayers.",
      "recommended_timing": "Before every spray.",
      "severity": "WARNING",
      "source_reference": "Starter content built on general IPM principles - must be reviewed against current KALRO / KEPHIS / PCPB guidance before operational use.",
      "status": "ACTIVE",
      "verified": false,
      "updated_at": "2026-12-22T21:19:20"
    },
    {
      "advisory_id": 1,
      "crop_id": 1,
      "stage_id": 4,
      "stage_name": "Flowering",
      "advisory_category": "SCOUTING",
      "advisory_title": "Scout flowering tomatoes for pests and blights",
      "advisory_description": "Flowering is a stage where leafminer, bollworm, whiteflies, thrips and foliar blights can build up. Their presence is NOT assumed - confirm by scouting.",
      "recommended_action": "Inspect a representative sample of plants across the block; record any findings in a scouting record; use traps for monitoring; remove and destroy heavily infested leaves.",
      "application_method": "Walk a zig-zag or W pattern; inspect upper, middle and lower leaves, flowers and young fruit.",
      "recommended_timing": "At least weekly; more often in warm dry or cool wet spells.",
      "severity": "ADVISORY",
      "source_reference": "Starter content built on general IPM principles - must be reviewed against current KALRO / KEPHIS / PCPB guidance before operational use.",
      "status": "ACTIVE",
      "verified": false,
      "updated_at": "2026-12-22T21:19:20"
    }
  ],
  "meta": {
    "total": 2,
    "safety_note": "Only use pesticides registered by PCPB (Kenya) for the crop; follow the product label for dose, water volume, protective equipment, re-entry and pre-harvest intervals, and rotate modes of action to delay resistance. These notes are general guidance, not a prescription."
  }
}
```

### Stage advisories (the combined view)

`GET /api/v1/crops/1/stage-advisories/{stage_flower}`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** For tomatoes at flowering: potential pests and diseases, what to look for, conditions that favour them, preventive practices and advisories. Add `?cycle_id=` to also get that cycle's actual findings, confirmed incidences, treatments applied and controls recommended for what was found - kept in separate sections.

**Response 200**
```json
{
  "success": true,
  "message": "Stage advisories retrieved",
  "data": {
    "crop": {
      "crop_id": 1,
      "crop_name": "Tomatoes"
    },
    "stage": {
      "stage_id": 4,
      "stage_name": "Flowering",
      "stage_order": 4
    },
    "potential_risks": {
      "note": "Possible problems at this stage. Their presence is NOT assumed - confirm by scouting.",
      "pests": [
        {
          "link_id": 2,
          "id": 1,
          "name": "Tomato leafminer",
          "scientific_name": "Tuta absoluta",
          "type": "INSECT",
          "stage_id": 4,
          "stage_name": "Flowering",
          "risk_level": "HIGH",
          "risk_note": "Potential risk - confirm by scouting",
          "symptoms": "Irregular blotch mines in leaves; tunnels in stems; small holes with frass on fruits and calyx.",
          "favourable_conditions": "Warm, dry conditions; continuous tomato cropping; volunteer solanaceous hosts.",
          "prevention_methods": "Clean seedlings; remove and destroy infested plant debris; crop rotation away from solanaceous crops; pheromone traps for monitoring; screened nurseries.",
          "control_methods": "Integrated approach: pheromone trapping, removal of infested leaves, biological agents where available. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.",
          "verified": false,
          "applies_to": "Flowering"
        },
        {
          "link_id": 8,
          "id": 3,
          "name": "Whitefly",
          "scientific_name": "Bemisia tabaci",
          "type": "INSECT",
          "stage_id": 4,
          "stage_name": "Flowering",
          "risk_level": "HIGH",
          "risk_note": "Potential risk - confirm by scouting",
          "symptoms": "Tiny white insects on underside of leaves that fly up when disturbed; yellowing; honeydew and sooty mould.",
          "favourable_conditions": "Warm, dry weather; dense, weedy crops; neighbouring infected crops.",
          "prevention_methods": "Use clean seedlings; yellow sticky traps for monitoring; weed control; remove infected plants early; reflective mulches.",
          "control_methods": "Integrated approach combining traps, sanitation and biological control. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.",
          "verified": false,
          "applies_to": "Flowering"
        },
        "..."
      ],
      "diseases": [
        {
          "link_id": 7,
          "id": 3,
          "name": "Bacterial wilt",
          "causal_organism": "Ralstonia solanacearum",
          "type": "BACTERIUM",
          "stage_id": null,
          "stage_name": null,
          "risk_level": "HIGH",
          "risk_note": "Potential risk - confirm by scouting",
          "symptoms": "Sudden wilting of green plants; brown vascular tissue; milky bacterial ooze from cut stems in water; brown ring in tubers with ooze.",
          "favourable_conditions": "Warm, wet soils; infested land; contaminated water, tools and seed tubers.",
          "prevention_methods": "Rotate with non-host crops (e.g. cereals) for several seasons; certified seed; clean tools; avoid water from infested fields; resistant rootstocks/varieties where available; uproot and destroy wilted plants.",
          "control_methods": "No effective curative treatment; prevention and sanitation are key.",
          "verified": false,
          "applies_to": "all stages"
        },
        {
          "link_id": 2,
          "id": 1,
          "name": "Late blight",
          "causal_organism": "Phytophthora infestans",
          "type": "OOMYCETE",
          "stage_id": 4,
          "stage_name": "Flowering",
          "risk_level": "HIGH",
          "risk_note": "Potential risk - confirm by scouting",
          "symptoms": "Water-soaked dark lesions on leaves, stems and fruits; white fluffy growth on leaf undersides in humid conditions; rapid plant collapse; tuber rot with brown firm decay.",
          "favourable_conditions": "Cool (about 10-25 C), wet, humid weather; prolonged leaf wetness; fog, drizzle.",
          "prevention_methods": "Certified clean seed; resistant varieties; avoid overhead irrigation late in day; adequate spacing; destroy volunteer plants and cull piles.",
          "control_methods": "Preventive protectant programme during favourable weather and rotation of modes of action. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.",
          "verified": false,
          "applies_to": "Flowering"
        },
        "..."
      ]
    },
    "scouting_recommendations": [
      {
        "target": "Tomato leafminer",
        "kind": "pest",
        "risk_level": "HIGH",
        "look_for": "Irregular blotch mines in leaves; tunnels in stems; small holes with frass on fruits and calyx.",
        "conditions_that_favour_it": "Warm, dry conditions; continuous tomato cropping; volunteer solanaceous hosts."
      },
      {
        "target": "Whitefly",
        "kind": "pest",
        "risk_level": "HIGH",
        "look_for": "Tiny white insects on underside of leaves that fly up when disturbed; yellowing; honeydew and sooty mould.",
        "conditions_that_favour_it": "Warm, dry weather; dense, weedy crops; neighbouring infected crops."
      },
      "..."
    ],
    "preventive_practices": [
      {
        "target": "Tomato leafminer",
        "kind": "pest",
        "practices": "Clean seedlings; remove and destroy infested plant debris; crop rotation away from solanaceous crops; pheromone traps for monitoring; screened nurseries."
      },
      {
        "target": "Whitefly",
        "kind": "pest",
        "practices": "Use clean seedlings; yellow sticky traps for monitoring; weed control; remove infected plants early; reflective mulches."
      },
      "..."
    ],
    "advisories": [
      {
        "advisory_id": 1,
        "stage_id": 4,
        "advisory_category": "SCOUTING",
        "advisory_title": "Scout flowering tomatoes for pests and blights",
        "advisory_description": "Flowering is a stage where leafminer, bollworm, whiteflies, thrips and foliar blights can build up. Their presence is NOT assumed - confirm by scouting.",
        "recommended_action": "Inspect a representative sample of plants across the block; record any findings in a scouting record; use traps for monitoring; remove and destroy heavily infested leaves.",
        "application_method": "Walk a zig-zag or W pattern; inspect upper, middle and lower leaves, flowers and young fruit.",
        "recommended_timing": "At least weekly; more often in warm dry or cool wet spells.",
        "severity": "ADVISORY",
        "source_reference": "Starter content built on general IPM principles - must be reviewed against current KALRO / KEPHIS / PCPB guidance before operational use.",
        "verified": false
      },
      {
        "advisory_id": 2,
        "stage_id": null,
        "advisory_category": "SAFETY",
        "advisory_title": "Pesticide safety and pre-harvest intervals for tomatoes",
        "advisory_description": "Tomatoes are harvested repeatedly, so pre-harvest intervals (PHI) strongly affect picking schedules.",
        "recommended_action": "Read the label before every application; wear required PPE; record the PHI and earliest harvest date; do not harvest before PHI has elapsed; rotate modes of action.",
        "application_method": "Follow label dose and water volume exactly; calibrate sprayers.",
        "recommended_timing": "Before every spray.",
        "severity": "WARNING",
        "source_reference": "Starter content built on general IPM principles - must be reviewed against current KALRO / KEPHIS / PCPB guidance before operational use.",
        "verified": false
      }
    ],
    "safety_note": "Only use pesticides registered by PCPB (Kenya) for the crop; follow the product label for dose, water volume, protective equipment, re-entry and pre-harvest intervals, and rotate modes of action to delay resistance. These notes are general guidance, not a prescription.",
    "recommended_controls": {
      "note": "Control measures for what was actually FOUND in the cycle (needs ?cycle_id=). Chemical use must follow the registered label.",
      "items": []
    }
  }
}
```

### Add a pest to the knowledge base

`POST /api/v1/pests`

**Who:** OWNER (advisory.manage)  
**Purpose:** The knowledge base is editable. New entries start unverified.

**Request body**
```json
{
  "pest_name": "Tomato russet mite",
  "scientific_name": "Aculops lycopersici",
  "pest_type": "MITE",
  "description": "Microscopic mite that feeds on tomato stems and leaves.",
  "symptoms": "Bronzing of stems and lower leaves, leaf curling and drying from the bottom up.",
  "favourable_conditions": "Hot, dry weather.",
  "prevention_methods": "Scout from the lower canopy; remove and destroy heavily affected plants; avoid moving workers from infested to clean fields.",
  "control_methods": "Seek agronomist advice on options registered for tomatoes; follow the product label."
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Pest created successfully",
  "data": {
    "pest_id": 23,
    "pest_name": "Tomato russet mite",
    "scientific_name": "Aculops lycopersici",
    "pest_type": "MITE",
    "description": "Microscopic mite that feeds on tomato stems and leaves.",
    "symptoms": "Bronzing of stems and lower leaves, leaf curling and drying from the bottom up.",
    "favourable_conditions": "Hot, dry weather.",
    "prevention_methods": "Scout from the lower canopy; remove and destroy heavily affected plants; avoid moving workers from infested to clean fields.",
    "control_methods": "Seek agronomist advice on options registered for tomatoes; follow the product label.",
    "image": null,
    "status": "ACTIVE",
    "verified_by": null,
    "verified_at": null,
    "updated_by": "a38b2300-ff1d-4393-a290-1755402082ea",
    "updated_at": "2026-12-23T00:19:26",
    "verified_by_name": null,
    "verified": false,
    "crops": [],
    "note": "Knowledge-base entry. Listing a crop here means the problem is POSSIBLE on it, not that it is present."
  }
}
```

### Verify an entry

`PUT /api/v1/pests/{new_pest_id}`

**Who:** OWNER  
**Purpose:** Records who verified it and when. Editing the content later clears the verification until it is verified again.

**Request body**
```json
{
  "verified": true
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Pest updated",
  "data": {
    "pest_id": 23,
    "pest_name": "Tomato russet mite",
    "scientific_name": "Aculops lycopersici",
    "pest_type": "MITE",
    "description": "Microscopic mite that feeds on tomato stems and leaves.",
    "symptoms": "Bronzing of stems and lower leaves, leaf curling and drying from the bottom up.",
    "favourable_conditions": "Hot, dry weather.",
    "prevention_methods": "Scout from the lower canopy; remove and destroy heavily affected plants; avoid moving workers from infested to clean fields.",
    "control_methods": "Seek agronomist advice on options registered for tomatoes; follow the product label.",
    "image": null,
    "status": "ACTIVE",
    "verified_by": "a38b2300-ff1d-4393-a290-1755402082ea",
    "verified_at": "2026-12-23T00:19:26",
    "updated_by": "a38b2300-ff1d-4393-a290-1755402082ea",
    "updated_at": "2026-12-23T00:19:26",
    "verified_by_name": "Jane Farmer",
    "verified": true,
    "crops": [],
    "note": "Knowledge-base entry. Listing a crop here means the problem is POSSIBLE on it, not that it is present."
  }
}
```

### Link the pest to a crop stage

`POST /api/v1/crops/1/pests`

**Who:** OWNER  
**Purpose:** Creates a potential-risk link. DELETE /crops/{id}/pests/{link_id} removes it; diseases use /crops/{id}/diseases.

**Request body**
```json
{
  "pest_id": "{{new_pest_id}}",
  "stage_id": "{{stage_flower}}",
  "risk_level": "MEDIUM",
  "description": "Reported in warm, dry spells"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Link created",
  "data": {
    "link_id": 61,
    "crop_id": 1,
    "pest_id": 23,
    "stage_id": 4,
    "risk_level": "MEDIUM",
    "description": "Reported in warm, dry spells"
  }
}
```

### Add an advisory

`POST /api/v1/crops/1/advisories`

**Who:** OWNER  
**Purpose:** PUT /advisories/{id} edits one.

**Request body**
```json
{
  "advisory_category": "SCOUTING",
  "advisory_title": "Check lower leaves for bronzing",
  "stage_id": "{{stage_flower}}",
  "advisory_description": "Russet mite damage starts on lower leaves and stems.",
  "recommended_action": "Inspect lower canopy of 20 plants per block weekly.",
  "recommended_timing": "Weekly during flowering",
  "severity": "ADVISORY",
  "source_reference": "Farm scouting notes"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Advisory created successfully",
  "data": {
    "advisory_id": 13,
    "crop_id": 1,
    "stage_id": 4,
    "advisory_category": "SCOUTING",
    "advisory_title": "Check lower leaves for bronzing",
    "advisory_description": "Russet mite damage starts on lower leaves and stems.",
    "recommended_action": "Inspect lower canopy of 20 plants per block weekly.",
    "application_method": null,
    "recommended_timing": "Weekly during flowering",
    "severity": "ADVISORY",
    "source_reference": "Farm scouting notes",
    "status": "ACTIVE",
    "verified_by": null,
    "verified_at": null,
    "created_by": "a38b2300-ff1d-4393-a290-1755402082ea",
    "created_at": "2026-12-23T00:19:26",
    "updated_at": "2026-12-23T00:19:26",
    "stage_name": "Flowering",
    "verified": false
  }
}
```

### Register a product (from the label)

`POST /api/v1/pesticide-products`

**Who:** OWNER  
**Purpose:** The register starts EMPTY and the system never supplies doses or intervals. Enter products only by transcribing the registered label. The intervals here are illustrative placeholders.

**Request body**
```json
{
  "product_name": "Example fungicide (replace with a PCPB-registered product)",
  "active_ingredient": "example-active",
  "product_type": "FUNGICIDE",
  "pcpb_registration_no": "PCPB(CR)0000",
  "pre_harvest_interval_days": 7,
  "re_entry_interval_hours": 24,
  "ppe_required": "Gloves, mask, overalls, boots",
  "label_dosage_text": "Copy the dose and water volume exactly from the product label",
  "label_verified": true
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Product registered",
  "data": {
    "product_id": 1,
    "product_name": "Example fungicide (replace with a PCPB-registered product)",
    "active_ingredient": "example-active",
    "product_type": "FUNGICIDE",
    "pcpb_registration_no": "PCPB(CR)0000",
    "resistance_group": null,
    "label_dosage_text": "Copy the dose and water volume exactly from the product label",
    "pre_harvest_interval_days": 7,
    "re_entry_interval_hours": 24,
    "safety_precautions": null,
    "ppe_required": "Gloves, mask, overalls, boots",
    "label_verified_by": "a38b2300-ff1d-4393-a290-1755402082ea",
    "label_verified_at": "2026-12-23T00:19:26",
    "status": "ACTIVE",
    "created_at": "2026-12-23T00:19:26",
    "updated_at": "2026-12-23T00:19:26",
    "label_verified": true,
    "label_verified_by_name": "Jane Farmer"
  }
}
```

### List products

`GET /api/v1/pesticide-products`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** Filters: q, type, status (ACTIVE, INACTIVE, WITHDRAWN).

**Response 200**
```json
{
  "success": true,
  "message": "Products retrieved",
  "data": [
    {
      "product_id": 1,
      "product_name": "Example fungicide (replace with a PCPB-registered product)",
      "active_ingredient": "example-active",
      "product_type": "FUNGICIDE",
      "pcpb_registration_no": "PCPB(CR)0000",
      "resistance_group": null,
      "pre_harvest_interval_days": 7,
      "re_entry_interval_hours": 24,
      "status": "ACTIVE",
      "label_verified": true
    }
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 1,
    "total_pages": 1,
    "safety_note": "Only use pesticides registered by PCPB (Kenya) for the crop; follow the product label for dose, water volume, protective equipment, re-entry and pre-harvest intervals, and rotate modes of action to delay resistance. These notes are general guidance, not a prescription."
  }
}
```

## 3. Scouting (actual field findings)

### Record a suspected pest finding

`POST /api/v1/scouting`

**Who:** AGRONOMIST  
**Purpose:** New findings are SUSPECTED. Incidence % is calculated; the growth stage defaults to the latest one logged. HIGH/SEVERE or confirmed findings notify the farm's admins and owner. Attach photos with POST /files (SCOUTING).

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "scouting_date": "2026-12-21",
  "finding_type": "PEST",
  "pest_id": 1,
  "severity": "MODERATE",
  "affected_plants": 6,
  "total_plants_inspected": 60,
  "affected_area": 1.5,
  "symptoms_observed": "Leaf mines on lower and middle leaves",
  "recommended_action": "Remove affected leaves; re-scout in 3 days"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Scouting recorded",
  "data": {
    "scouting_id": "80e30925-88df-4a9e-b417-08cf115a2081",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "scouting_date": "2026-12-21",
    "crop_stage_id": 4,
    "stage_name": "Flowering",
    "finding_type": "PEST",
    "pest_id": 1,
    "pest_name": "Tomato leafminer",
    "disease_id": null,
    "disease_name": null,
    "finding_status": "SUSPECTED",
    "confirmed_by": null,
    "confirmed_by_name": null,
    "confirmed_at": null,
    "affected_plants": 6,
    "total_plants_inspected": 60,
    "incidence_percentage": 10.0,
    "severity": "MODERATE",
    "affected_area": 1.5,
    "symptoms_observed": "Leaf mines on lower and middle leaves",
    "photograph": null,
    "recommended_action": "Remove affected leaves; re-scout in 3 days",
    "scouted_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "scouted_by_name": "Agnes Agronomist",
    "created_at": "2026-12-23T00:19:26",
    "updated_at": "2026-12-23T00:19:26"
  }
}
```

### Record a clean scouting round

`POST /api/v1/scouting`

**Who:** AGRONOMIST  
**Purpose:** Nothing found is also a record.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "scouting_date": "2026-12-21",
  "finding_type": "NONE_OBSERVED",
  "symptoms_observed": "No pests or diseases found on 60 plants"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Scouting recorded",
  "data": {
    "scouting_id": "961d0b05-b510-4a67-a6f4-4e285d065502",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "scouting_date": "2026-12-21",
    "crop_stage_id": 4,
    "stage_name": "Flowering",
    "finding_type": "NONE_OBSERVED",
    "pest_id": null,
    "pest_name": null,
    "disease_id": null,
    "disease_name": null,
    "finding_status": "NONE_OBSERVED",
    "confirmed_by": null,
    "confirmed_by_name": null,
    "confirmed_at": null,
    "affected_plants": null,
    "total_plants_inspected": null,
    "incidence_percentage": null,
    "severity": "NONE",
    "affected_area": null,
    "symptoms_observed": "No pests or diseases found on 60 plants",
    "photograph": null,
    "recommended_action": null,
    "scouted_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "scouted_by_name": "Agnes Agronomist",
    "created_at": "2026-12-23T00:19:26",
    "updated_at": "2026-12-23T00:19:26"
  }
}
```

### Record a disease finding

`POST /api/v1/scouting`

**Who:** AGRONOMIST  
**Purpose:** Alerts admins and the owner (severity HIGH).

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "scouting_date": "2026-12-22",
  "finding_type": "DISEASE",
  "disease_id": 1,
  "severity": "HIGH",
  "affected_plants": 9,
  "total_plants_inspected": 60,
  "symptoms_observed": "Water-soaked lesions on leaves after rain"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Scouting recorded",
  "data": {
    "scouting_id": "472e7f0c-e5f3-42de-ab0b-f3104f2fe89f",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "scouting_date": "2026-12-22",
    "crop_stage_id": 4,
    "stage_name": "Flowering",
    "finding_type": "DISEASE",
    "pest_id": null,
    "pest_name": null,
    "disease_id": 1,
    "disease_name": "Late blight",
    "finding_status": "SUSPECTED",
    "confirmed_by": null,
    "confirmed_by_name": null,
    "confirmed_at": null,
    "affected_plants": 9,
    "total_plants_inspected": 60,
    "incidence_percentage": 15.0,
    "severity": "HIGH",
    "affected_area": null,
    "symptoms_observed": "Water-soaked lesions on leaves after rain",
    "photograph": null,
    "recommended_action": null,
    "scouted_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "scouted_by_name": "Agnes Agronomist",
    "created_at": "2026-12-23T00:19:26",
    "updated_at": "2026-12-23T00:19:26"
  }
}
```

### Confirm a finding

`PUT /api/v1/scouting/{scouting_id}`

**Who:** AGRONOMIST  
**Purpose:** SUSPECTED -> CONFIRMED (or RULED_OUT). Records who confirmed and when.

**Request body**
```json
{
  "finding_status": "CONFIRMED"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Scouting record updated",
  "data": {
    "scouting_id": "80e30925-88df-4a9e-b417-08cf115a2081",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "scouting_date": "2026-12-21",
    "crop_stage_id": 4,
    "stage_name": "Flowering",
    "finding_type": "PEST",
    "pest_id": 1,
    "pest_name": "Tomato leafminer",
    "disease_id": null,
    "disease_name": null,
    "finding_status": "CONFIRMED",
    "confirmed_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "confirmed_by_name": "Agnes Agronomist",
    "confirmed_at": "2026-12-23T00:19:26",
    "affected_plants": 6,
    "total_plants_inspected": 60,
    "incidence_percentage": 10.0,
    "severity": "MODERATE",
    "affected_area": 1.5,
    "symptoms_observed": "Leaf mines on lower and middle leaves",
    "photograph": null,
    "recommended_action": "Remove affected leaves; re-scout in 3 days",
    "scouted_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "scouted_by_name": "Agnes Agronomist",
    "created_at": "2026-12-23T00:19:26",
    "updated_at": "2026-12-23T00:19:26"
  }
}
```

### List scouting records

`GET /api/v1/scouting?farm_id={farm_id}&status=CONFIRMED`

**Who:** OWNER, ADMIN, AGRONOMIST (scoped)  
**Purpose:** Filters: farm_id, cycle_id, block_id, crop_id, pest_id, disease_id, finding_type, status, severity, date_from, date_to.

**Response 200**
```json
{
  "success": true,
  "message": "Scouting records retrieved",
  "data": [
    {
      "scouting_id": "80e30925-88df-4a9e-b417-08cf115a2081",
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "cycle_name": "Tomatoes - North Field - Long rains",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
      "block_name": "North Field",
      "crop_id": 1,
      "crop_name": "Tomatoes",
      "scouting_date": "2026-12-21",
      "crop_stage_id": 4,
      "stage_name": "Flowering",
      "finding_type": "PEST",
      "pest_id": 1,
      "pest_name": "Tomato leafminer",
      "disease_id": null,
      "disease_name": null,
      "finding_status": "CONFIRMED",
      "confirmed_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
      "confirmed_by_name": "Agnes Agronomist",
      "confirmed_at": "2026-12-23T00:19:26",
      "affected_plants": 6,
      "total_plants_inspected": 60,
      "incidence_percentage": 10.0,
      "severity": "MODERATE",
      "affected_area": 1.5,
      "symptoms_observed": "Leaf mines on lower and middle leaves",
      "photograph": null,
      "recommended_action": "Remove affected leaves; re-scout in 3 days",
      "scouted_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
      "scouted_by_name": "Agnes Agronomist",
      "created_at": "2026-12-23T00:19:26",
      "updated_at": "2026-12-23T00:19:26"
    }
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 1,
    "total_pages": 1
  }
}
```

### Get a scouting record

`GET /api/v1/scouting/{scouting_id}`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** The record, the knowledge-base entry for the pest/disease, treatments applied in response and attached files.

**Response 200**
```json
{
  "success": true,
  "message": "Scouting record retrieved",
  "data": {
    "scouting_id": "80e30925-88df-4a9e-b417-08cf115a2081",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "scouting_date": "2026-12-21",
    "crop_stage_id": 4,
    "stage_name": "Flowering",
    "finding_type": "PEST",
    "pest_id": 1,
    "pest_name": "Tomato leafminer",
    "disease_id": null,
    "disease_name": null,
    "finding_status": "CONFIRMED",
    "confirmed_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "confirmed_by_name": "Agnes Agronomist",
    "confirmed_at": "2026-12-23T00:19:26",
    "affected_plants": 6,
    "total_plants_inspected": 60,
    "incidence_percentage": 10.0,
    "severity": "MODERATE",
    "affected_area": 1.5,
    "symptoms_observed": "Leaf mines on lower and middle leaves",
    "photograph": null,
    "recommended_action": "Remove affected leaves; re-scout in 3 days",
    "scouted_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "scouted_by_name": "Agnes Agronomist",
    "created_at": "2026-12-23T00:19:26",
    "updated_at": "2026-12-23T00:19:26",
    "knowledge": {
      "type": "pest",
      "name": "Tomato leafminer",
      "symptoms": "Irregular blotch mines in leaves; tunnels in stems; small holes with frass on fruits and calyx.",
      "favourable_conditions": "Warm, dry conditions; continuous tomato cropping; volunteer solanaceous hosts.",
      "prevention_methods": "Clean seedlings; remove and destroy infested plant debris; crop rotation away from solanaceous crops; pheromone traps for monitoring; screened nurseries.",
      "control_methods": "Integrated approach: pheromone trapping, removal of infested leaves, biological agents where available. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance."
    },
    "treatments": [],
    "files": []
  }
}
```

### Pest finding without a pest

`POST /api/v1/scouting`

**Who:** AGRONOMIST (422)  
**Purpose:** A PEST finding must say which pest.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "scouting_date": "2026-12-21",
  "finding_type": "PEST",
  "severity": "LOW"
}
```

**Response 422**
```json
{
  "success": false,
  "message": "Validation failed",
  "errors": [
    {
      "field": "pest_id",
      "message": "Choose the pest (see GET /pests)"
    }
  ]
}
```

### Owner tries to record scouting

`POST /api/v1/scouting`

**Who:** OWNER (403)  
**Purpose:** Owners and admins can view scouting; agronomists record it.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "scouting_date": "2026-12-21",
  "finding_type": "NONE_OBSERVED"
}
```

**Response 403**
```json
{
  "success": false,
  "message": "Your role on this farm is not permitted to perform this action",
  "errors": []
}
```

## 4. Treatments and the pre-harvest-interval guard

### Record a chemical treatment

`POST /api/v1/treatments`

**Who:** AGRONOMIST  
**Purpose:** Records what was ACTUALLY applied. Chemical treatments must give the product (register id or name), active ingredient, dosage and unit as on the label, and the pre-harvest interval (taken from the register when product_id is used). `label_followed: false` needs an explanation. Withdrawn products are refused. The earliest safe harvest date is calculated; repeated use of one active ingredient produces a resistance warning.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "scouting_id": "{{scouting_id}}",
  "treatment_date": "2026-12-22",
  "treatment_type": "CHEMICAL",
  "product_id": "{{product_id}}",
  "dosage": 50,
  "application_unit": "ml per 20 L",
  "water_volume": 20,
  "water_volume_unit": "L",
  "target_pest_or_disease": "Late blight",
  "ppe_used": "Gloves, mask, overalls, boots"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Treatment recorded",
  "data": {
    "treatment_id": "e3d98c98-e9dd-4cbf-a548-76f814271ae8",
    "scouting_id": "80e30925-88df-4a9e-b417-08cf115a2081",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "crop_name": "Tomatoes",
    "production_record_id": null,
    "treatment_date": "2026-12-22",
    "treatment_type": "CHEMICAL",
    "product_id": 1,
    "product_name": "Example fungicide (replace with a PCPB-registered product)",
    "active_ingredient": "example-active",
    "dosage": 50.0,
    "application_unit": "ml per 20 L",
    "water_volume": 20.0,
    "water_volume_unit": "L",
    "target_pest_or_disease": "Late blight",
    "pre_harvest_interval_days": 7,
    "harvest_safe_from": "2026-12-29",
    "interval_running": true,
    "label_followed": true,
    "ppe_used": "Gloves, mask, overalls, boots",
    "applied_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "applied_by_name": "Agnes Agronomist",
    "remarks": null,
    "created_at": "2026-12-23T00:19:26",
    "safety_note": "Only use pesticides registered by PCPB (Kenya) for the crop; follow the product label for dose, water volume, protective equipment, re-entry and pre-harvest intervals, and rotate modes of action to delay resistance. These notes are general guidance, not a prescription."
  }
}
```

### Record a non-chemical treatment

`POST /api/v1/treatments`

**Who:** AGRONOMIST  
**Purpose:** Cultural, mechanical and biological treatments need no label data.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "scouting_id": "{{scouting_id}}",
  "treatment_date": "2026-12-21",
  "treatment_type": "CULTURAL",
  "remarks": "Removed and destroyed leaves with leaf mines"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Treatment recorded",
  "data": {
    "treatment_id": "2bceb834-54a5-4a1c-852c-6120254d3cae",
    "scouting_id": "80e30925-88df-4a9e-b417-08cf115a2081",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "crop_name": "Tomatoes",
    "production_record_id": null,
    "treatment_date": "2026-12-21",
    "treatment_type": "CULTURAL",
    "product_id": null,
    "product_name": null,
    "active_ingredient": null,
    "dosage": null,
    "application_unit": null,
    "water_volume": null,
    "water_volume_unit": "L",
    "target_pest_or_disease": null,
    "pre_harvest_interval_days": null,
    "harvest_safe_from": null,
    "interval_running": false,
    "label_followed": true,
    "ppe_used": null,
    "applied_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "applied_by_name": "Agnes Agronomist",
    "remarks": "Removed and destroyed leaves with leaf mines",
    "created_at": "2026-12-23T00:19:26",
    "safety_note": "Only use pesticides registered by PCPB (Kenya) for the crop; follow the product label for dose, water volume, protective equipment, re-entry and pre-harvest intervals, and rotate modes of action to delay resistance. These notes are general guidance, not a prescription."
  }
}
```

### Treatment without label data

`POST /api/v1/treatments`

**Who:** AGRONOMIST (422)  
**Purpose:** Refused: the dose, active ingredient and interval must come from the label.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "treatment_date": "2026-12-22",
  "treatment_type": "CHEMICAL"
}
```

**Response 422**
```json
{
  "success": false,
  "message": "Validation failed",
  "errors": [
    {
      "field": "product_name",
      "message": "Name the product (or choose it from the register)"
    },
    {
      "field": "active_ingredient",
      "message": "Required for chemical treatments"
    },
    "..."
  ]
}
```

### List treatments still in their interval

`GET /api/v1/treatments?farm_id={farm_id}&interval_running=true`

**Who:** OWNER, ADMIN, AGRONOMIST (scoped)  
**Purpose:** Filters: farm_id, cycle_id, scouting_id, type, interval_running, date_from, date_to.

**Response 200**
```json
{
  "success": true,
  "message": "Treatments retrieved",
  "data": [
    {
      "treatment_id": "e3d98c98-e9dd-4cbf-a548-76f814271ae8",
      "scouting_id": "80e30925-88df-4a9e-b417-08cf115a2081",
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "cycle_name": "Tomatoes - North Field - Long rains",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "crop_name": "Tomatoes",
      "production_record_id": null,
      "treatment_date": "2026-12-22",
      "treatment_type": "CHEMICAL",
      "product_id": 1,
      "product_name": "Example fungicide (replace with a PCPB-registered product)",
      "active_ingredient": "example-active",
      "dosage": 50.0,
      "application_unit": "ml per 20 L",
      "water_volume": 20.0,
      "water_volume_unit": "L",
      "target_pest_or_disease": "Late blight",
      "pre_harvest_interval_days": 7,
      "harvest_safe_from": "2026-12-29",
      "interval_running": true,
      "label_followed": true,
      "ppe_used": "Gloves, mask, overalls, boots",
      "applied_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
      "applied_by_name": "Agnes Agronomist",
      "remarks": null,
      "created_at": "2026-12-23T00:19:26"
    }
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 1,
    "total_pages": 1
  }
}
```

### Harvest inside the interval is refused

`POST /api/v1/harvests`

**Who:** AGRONOMIST (422)  
**Purpose:** Food-safety guard: a harvest dated before the earliest safe harvest date of a chemical treatment cannot be recorded.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "harvest_date": "2026-12-22",
  "quantity_harvested": 300
}
```

**Response 422**
```json
{
  "success": false,
  "message": "Validation failed",
  "errors": [
    {
      "field": "harvest_date",
      "message": "Pre-harvest interval not elapsed: Example fungicide (replace with a PCPB-registered product) was applied on 2026-12-22 (interval 7 days). The earliest safe harvest date is 2026-12-29"
    }
  ]
}
```

### Stage view with the cycle's own findings

`GET /api/v1/crops/1/stage-advisories/{stage_flower}?cycle_id={cycle_id}`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** The four concepts side by side: `potential_risks` (knowledge base), `field_findings` (suspected, from scouting), `confirmed_incidences`, `treatments_applied`, and `recommended_controls` for what was actually found.

**Response 200**
```json
{
  "success": true,
  "message": "Stage advisories retrieved",
  "data": {
    "crop": {
      "crop_id": 1,
      "crop_name": "Tomatoes"
    },
    "stage": {
      "stage_id": 4,
      "stage_name": "Flowering",
      "stage_order": 4
    },
    "potential_risks": {
      "note": "Possible problems at this stage. Their presence is NOT assumed - confirm by scouting.",
      "pests": [
        {
          "link_id": 2,
          "id": 1,
          "name": "Tomato leafminer",
          "scientific_name": "Tuta absoluta",
          "type": "INSECT",
          "stage_id": 4,
          "stage_name": "Flowering",
          "risk_level": "HIGH",
          "risk_note": "Potential risk - confirm by scouting",
          "symptoms": "Irregular blotch mines in leaves; tunnels in stems; small holes with frass on fruits and calyx.",
          "favourable_conditions": "Warm, dry conditions; continuous tomato cropping; volunteer solanaceous hosts.",
          "prevention_methods": "Clean seedlings; remove and destroy infested plant debris; crop rotation away from solanaceous crops; pheromone traps for monitoring; screened nurseries.",
          "control_methods": "Integrated approach: pheromone trapping, removal of infested leaves, biological agents where available. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.",
          "verified": false,
          "applies_to": "Flowering"
        },
        {
          "link_id": 8,
          "id": 3,
          "name": "Whitefly",
          "scientific_name": "Bemisia tabaci",
          "type": "INSECT",
          "stage_id": 4,
          "stage_name": "Flowering",
          "risk_level": "HIGH",
          "risk_note": "Potential risk - confirm by scouting",
          "symptoms": "Tiny white insects on underside of leaves that fly up when disturbed; yellowing; honeydew and sooty mould.",
          "favourable_conditions": "Warm, dry weather; dense, weedy crops; neighbouring infected crops.",
          "prevention_methods": "Use clean seedlings; yellow sticky traps for monitoring; weed control; remove infected plants early; reflective mulches.",
          "control_methods": "Integrated approach combining traps, sanitation and biological control. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.",
          "verified": false,
          "applies_to": "Flowering"
        },
        "..."
      ],
      "diseases": [
        {
          "link_id": 7,
          "id": 3,
          "name": "Bacterial wilt",
          "causal_organism": "Ralstonia solanacearum",
          "type": "BACTERIUM",
          "stage_id": null,
          "stage_name": null,
          "risk_level": "HIGH",
          "risk_note": "Potential risk - confirm by scouting",
          "symptoms": "Sudden wilting of green plants; brown vascular tissue; milky bacterial ooze from cut stems in water; brown ring in tubers with ooze.",
          "favourable_conditions": "Warm, wet soils; infested land; contaminated water, tools and seed tubers.",
          "prevention_methods": "Rotate with non-host crops (e.g. cereals) for several seasons; certified seed; clean tools; avoid water from infested fields; resistant rootstocks/varieties where available; uproot and destroy wilted plants.",
          "control_methods": "No effective curative treatment; prevention and sanitation are key.",
          "verified": false,
          "applies_to": "all stages"
        },
        {
          "link_id": 2,
          "id": 1,
          "name": "Late blight",
          "causal_organism": "Phytophthora infestans",
          "type": "OOMYCETE",
          "stage_id": 4,
          "stage_name": "Flowering",
          "risk_level": "HIGH",
          "risk_note": "Potential risk - confirm by scouting",
          "symptoms": "Water-soaked dark lesions on leaves, stems and fruits; white fluffy growth on leaf undersides in humid conditions; rapid plant collapse; tuber rot with brown firm decay.",
          "favourable_conditions": "Cool (about 10-25 C), wet, humid weather; prolonged leaf wetness; fog, drizzle.",
          "prevention_methods": "Certified clean seed; resistant varieties; avoid overhead irrigation late in day; adequate spacing; destroy volunteer plants and cull piles.",
          "control_methods": "Preventive protectant programme during favourable weather and rotation of modes of action. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.",
          "verified": false,
          "applies_to": "Flowering"
        },
        "..."
      ]
    },
    "scouting_recommendations": [
      {
        "target": "Tomato leafminer",
        "kind": "pest",
        "risk_level": "HIGH",
        "look_for": "Irregular blotch mines in leaves; tunnels in stems; small holes with frass on fruits and calyx.",
        "conditions_that_favour_it": "Warm, dry conditions; continuous tomato cropping; volunteer solanaceous hosts."
      },
      {
        "target": "Whitefly",
        "kind": "pest",
        "risk_level": "HIGH",
        "look_for": "Tiny white insects on underside of leaves that fly up when disturbed; yellowing; honeydew and sooty mould.",
        "conditions_that_favour_it": "Warm, dry weather; dense, weedy crops; neighbouring infected crops."
      },
      "..."
    ],
    "preventive_practices": [
      {
        "target": "Tomato leafminer",
        "kind": "pest",
        "practices": "Clean seedlings; remove and destroy infested plant debris; crop rotation away from solanaceous crops; pheromone traps for monitoring; screened nurseries."
      },
      {
        "target": "Whitefly",
        "kind": "pest",
        "practices": "Use clean seedlings; yellow sticky traps for monitoring; weed control; remove infected plants early; reflective mulches."
      },
      "..."
    ],
    "advisories": [
      {
        "advisory_id": 1,
        "stage_id": 4,
        "advisory_category": "SCOUTING",
        "advisory_title": "Scout flowering tomatoes for pests and blights",
        "advisory_description": "Flowering is a stage where leafminer, bollworm, whiteflies, thrips and foliar blights can build up. Their presence is NOT assumed - confirm by scouting.",
        "recommended_action": "Inspect a representative sample of plants across the block; record any findings in a scouting record; use traps for monitoring; remove and destroy heavily infested leaves.",
        "application_method": "Walk a zig-zag or W pattern; inspect upper, middle and lower leaves, flowers and young fruit.",
        "recommended_timing": "At least weekly; more often in warm dry or cool wet spells.",
        "severity": "ADVISORY",
        "source_reference": "Starter content built on general IPM principles - must be reviewed against current KALRO / KEPHIS / PCPB guidance before operational use.",
        "verified": false
      },
      {
        "advisory_id": 13,
        "stage_id": 4,
        "advisory_category": "SCOUTING",
        "advisory_title": "Check lower leaves for bronzing",
        "advisory_description": "Russet mite damage starts on lower leaves and stems.",
        "recommended_action": "Inspect lower canopy of 20 plants per block weekly.",
        "application_method": null,
        "recommended_timing": "Weekly during flowering",
        "severity": "ADVISORY",
        "source_reference": "Farm scouting notes",
        "verified": false
      },
      "..."
    ],
    "safety_note": "Only use pesticides registered by PCPB (Kenya) for the crop; follow the product label for dose, water volume, protective equipment, re-entry and pre-harvest intervals, and rotate modes of action to delay resistance. These notes are general guidance, not a prescription.",
    "field_findings": {
      "note": "ACTUAL field observations, not yet confirmed.",
      "records": [
        {
          "scouting_id": "472e7f0c-e5f3-42de-ab0b-f3104f2fe89f",
          "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
          "cycle_name": "Tomatoes - North Field - Long rains",
          "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
          "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
          "block_name": "North Field",
          "crop_id": 1,
          "crop_name": "Tomatoes",
          "scouting_date": "2026-12-22",
          "crop_stage_id": 4,
          "stage_name": "Flowering",
          "finding_type": "DISEASE",
          "pest_id": null,
          "pest_name": null,
          "disease_id": 1,
          "disease_name": "Late blight",
          "finding_status": "SUSPECTED",
          "confirmed_by": null,
          "confirmed_by_name": null,
          "confirmed_at": null,
          "affected_plants": 9,
          "total_plants_inspected": 60,
          "incidence_percentage": 15.0,
          "severity": "HIGH",
          "affected_area": null,
          "symptoms_observed": "Water-soaked lesions on leaves after rain",
          "photograph": null,
          "recommended_action": null,
          "scouted_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
          "scouted_by_name": "Agnes Agronomist",
          "created_at": "2026-12-23T00:19:26",
          "updated_at": "2026-12-23T00:19:26"
        }
      ],
      "clean_rounds": 1
    },
    "confirmed_incidences": {
      "note": "Findings confirmed by an agronomist.",
      "records": [
        {
          "scouting_id": "80e30925-88df-4a9e-b417-08cf115a2081",
          "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
          "cycle_name": "Tomatoes - North Field - Long rains",
          "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
          "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
          "block_name": "North Field",
          "crop_id": 1,
          "crop_name": "Tomatoes",
          "scouting_date": "2026-12-21",
          "crop_stage_id": 4,
          "stage_name": "Flowering",
          "finding_type": "PEST",
          "pest_id": 1,
          "pest_name": "Tomato leafminer",
          "disease_id": null,
          "disease_name": null,
          "finding_status": "CONFIRMED",
          "confirmed_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
          "confirmed_by_name": "Agnes Agronomist",
          "confirmed_at": "2026-12-23T00:19:26",
          "affected_plants": 6,
          "total_plants_inspected": 60,
          "incidence_percentage": 10.0,
          "severity": "MODERATE",
          "affected_area": 1.5,
          "symptoms_observed": "Leaf mines on lower and middle leaves",
          "photograph": null,
          "recommended_action": "Remove affected leaves; re-scout in 3 days",
          "scouted_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
          "scouted_by_name": "Agnes Agronomist",
          "created_at": "2026-12-23T00:19:26",
          "updated_at": "2026-12-23T00:19:26"
        }
      ]
    },
    "treatments_applied": [
      {
        "treatment_id": "e3d98c98-e9dd-4cbf-a548-76f814271ae8",
        "treatment_date": "2026-12-22",
        "treatment_type": "CHEMICAL",
        "product_name": "Example fungicide (replace with a PCPB-registered product)",
        "active_ingredient": "example-active",
        "dosage": 50.0,
        "application_unit": "ml per 20 L",
        "target_pest_or_disease": "Late blight",
        "pre_harvest_interval_days": 7,
        "earliest_harvest_date": "2026-12-29"
      },
      {
        "treatment_id": "2bceb834-54a5-4a1c-852c-6120254d3cae",
        "treatment_date": "2026-12-21",
        "treatment_type": "CULTURAL",
        "product_name": null,
        "active_ingredient": null,
        "dosage": null,
        "application_unit": null,
        "target_pest_or_disease": null,
        "pre_harvest_interval_days": null,
        "earliest_harvest_date": null
      }
    ],
    "recommended_controls": {
      "note": "Control measures for what was actually FOUND in the cycle (needs ?cycle_id=). Chemical use must follow the registered label.",
      "items": [
        {
          "target": "Late blight",
          "based_on": "SUSPECTED",
          "control_methods": "Preventive protectant programme during favourable weather and rotation of modes of action. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.",
          "scouting_id": "472e7f0c-e5f3-42de-ab0b-f3104f2fe89f"
        },
        {
          "target": "Tomato leafminer",
          "based_on": "CONFIRMED",
          "control_methods": "Integrated approach: pheromone trapping, removal of infested leaves, biological agents where available. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.",
          "scouting_id": "80e30925-88df-4a9e-b417-08cf115a2081"
        }
      ]
    }
  }
}
```

## 5. Tasks, calendar and notifications

### Create a task

`POST /api/v1/tasks`

**Who:** OWNER, ADMIN  
**Purpose:** The assignee is notified and the task appears on the farm calendar.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "title": "Re-scout North Field for leaf miner",
  "description": "Inspect 20 plants per row block and record findings",
  "assigned_to": "{{agro_id}}",
  "block_id": "{{block_id}}",
  "cycle_id": "{{cycle_id}}",
  "due_date": "2026-12-24",
  "priority": "HIGH"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Task created successfully",
  "data": {
    "task_id": "951b7108-2b9b-4f69-9d02-3d62d6c8ed24",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "farm_name": "Kinangop Highlands Farm",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "title": "Re-scout North Field for leaf miner",
    "description": "Inspect 20 plants per row block and record findings",
    "assigned_to": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "assigned_to_name": "Agnes Agronomist",
    "assigned_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "assigned_by_name": "Adam K. Admin",
    "due_date": "2026-12-24",
    "priority": "HIGH",
    "status": "PENDING",
    "overdue": false,
    "completed_at": null,
    "completion_notes": null,
    "created_at": "2026-12-23T00:19:26",
    "updated_at": "2026-12-23T00:19:26"
  }
}
```

### My tasks

`GET /api/v1/tasks?status=PENDING`

**Who:** Everyone (managers see all tasks of their farms, others only their own)  
**Purpose:** Filters: farm_id, status, priority, assigned_to, cycle_id, due_from, due_to, overdue=true, q.

**Response 200**
```json
{
  "success": true,
  "message": "Tasks retrieved",
  "data": [
    {
      "task_id": "951b7108-2b9b-4f69-9d02-3d62d6c8ed24",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "farm_name": "Kinangop Highlands Farm",
      "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
      "block_name": "North Field",
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "cycle_name": "Tomatoes - North Field - Long rains",
      "title": "Re-scout North Field for leaf miner",
      "description": "Inspect 20 plants per row block and record findings",
      "assigned_to": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
      "assigned_to_name": "Agnes Agronomist",
      "assigned_by": "a680db8b-2864-40d1-b076-daed4295d515",
      "assigned_by_name": "Adam K. Admin",
      "due_date": "2026-12-24",
      "priority": "HIGH",
      "status": "PENDING",
      "overdue": false,
      "completed_at": null,
      "completion_notes": null,
      "created_at": "2026-12-23T00:19:26",
      "updated_at": "2026-12-23T00:19:26"
    }
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 1,
    "total_pages": 1
  }
}
```

### Start a task

`PATCH /api/v1/tasks/{task_id}/status`

**Who:** Assignee or manager  
**Purpose:** Assignees may start or complete their own tasks; only managers cancel or re-open.

**Request body**
```json
{
  "status": "IN_PROGRESS"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Task marked IN_PROGRESS",
  "data": {
    "task_id": "951b7108-2b9b-4f69-9d02-3d62d6c8ed24",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "farm_name": "Kinangop Highlands Farm",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "title": "Re-scout North Field for leaf miner",
    "description": "Inspect 20 plants per row block and record findings",
    "assigned_to": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "assigned_to_name": "Agnes Agronomist",
    "assigned_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "assigned_by_name": "Adam K. Admin",
    "due_date": "2026-12-24",
    "priority": "HIGH",
    "status": "IN_PROGRESS",
    "overdue": false,
    "completed_at": null,
    "completion_notes": null,
    "created_at": "2026-12-23T00:19:26",
    "updated_at": "2026-12-23T00:19:26"
  }
}
```

### Complete a task

`PATCH /api/v1/tasks/{task_id}/status`

**Who:** Assignee or manager  
**Purpose:** The creator is notified and the calendar entry is marked done.

**Request body**
```json
{
  "status": "COMPLETED",
  "completion_notes": "Re-scouted 20 plants: 2 with mines, leaves removed"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Task marked COMPLETED",
  "data": {
    "task_id": "951b7108-2b9b-4f69-9d02-3d62d6c8ed24",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "farm_name": "Kinangop Highlands Farm",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "title": "Re-scout North Field for leaf miner",
    "description": "Inspect 20 plants per row block and record findings",
    "assigned_to": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "assigned_to_name": "Agnes Agronomist",
    "assigned_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "assigned_by_name": "Adam K. Admin",
    "due_date": "2026-12-24",
    "priority": "HIGH",
    "status": "COMPLETED",
    "overdue": false,
    "completed_at": "2026-12-23T00:19:26",
    "completion_notes": "Re-scouted 20 plants: 2 with mines, leaves removed",
    "created_at": "2026-12-23T00:19:26",
    "updated_at": "2026-12-23T00:19:26"
  }
}
```

### Get a task

`GET /api/v1/tasks/{task_id}`

**Who:** Manager or assignee  
**Purpose:** PUT updates (OWNER, ADMIN), DELETE soft-deletes.

**Response 200**
```json
{
  "success": true,
  "message": "Task retrieved",
  "data": {
    "task_id": "951b7108-2b9b-4f69-9d02-3d62d6c8ed24",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "farm_name": "Kinangop Highlands Farm",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "title": "Re-scout North Field for leaf miner",
    "description": "Inspect 20 plants per row block and record findings",
    "assigned_to": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "assigned_to_name": "Agnes Agronomist",
    "assigned_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "assigned_by_name": "Adam K. Admin",
    "due_date": "2026-12-24",
    "priority": "HIGH",
    "status": "COMPLETED",
    "overdue": false,
    "completed_at": "2026-12-23T00:19:26",
    "completion_notes": "Re-scouted 20 plants: 2 with mines, leaves removed",
    "created_at": "2026-12-23T00:19:26",
    "updated_at": "2026-12-23T00:19:26"
  }
}
```

### Schedule a calendar activity

`POST /api/v1/calendar/events`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** Manual activities: FERTILIZER_APPLICATION, SPRAYING, IRRIGATION, SCOUTING, WEEDING, PRUNING, OTHER. Planting and expected-harvest dates appear automatically with each cycle, and tasks appear automatically.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "event_type": "SPRAYING",
  "title": "Preventive fungicide round - North Field",
  "scheduled_date": "2026-12-23",
  "cycle_id": "{{cycle_id}}",
  "block_id": "{{block_id}}"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Event scheduled",
  "data": {
    "event_id": "a5b31e49-b597-49a3-8e52-592ec06731d5",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "farm_name": "Kinangop Highlands Farm",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "event_type": "SPRAYING",
    "title": "Preventive fungicide round - North Field",
    "description": null,
    "scheduled_date": "2026-12-23",
    "status": "SCHEDULED",
    "overdue": false,
    "days_until": 0,
    "completed_at": null,
    "production_record_id": null,
    "task_id": null,
    "auto_generated": 0,
    "created_at": "2026-12-23T00:19:26"
  }
}
```

### Upcoming activities

`GET /api/v1/calendar/upcoming?farm_id={farm_id}&days=14`

**Who:** OWNER, ADMIN, AGRONOMIST (scoped)  
**Purpose:** SCHEDULED activities from today to today+days.

**Response 200**
```json
{
  "success": true,
  "message": "Upcoming activities retrieved",
  "data": [
    {
      "event_id": "a5b31e49-b597-49a3-8e52-592ec06731d5",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "farm_name": "Kinangop Highlands Farm",
      "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
      "block_name": "North Field",
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "cycle_name": "Tomatoes - North Field - Long rains",
      "event_type": "SPRAYING",
      "title": "Preventive fungicide round - North Field",
      "description": null,
      "scheduled_date": "2026-12-23",
      "status": "SCHEDULED",
      "overdue": false,
      "days_until": 0,
      "completed_at": null,
      "production_record_id": null,
      "task_id": null,
      "auto_generated": 0,
      "created_at": "2026-12-23T00:19:26"
    }
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 1,
    "total_pages": 1,
    "within_days": 14
  }
}
```

### Calendar window

`GET /api/v1/calendar?farm_id={farm_id}&date_from=2026-11-12&date_to=2027-01-21`

**Who:** OWNER, ADMIN, AGRONOMIST (scoped)  
**Purpose:** Filters: date_from, date_to (max 366 days), type, status, cycle_id, block_id.

**Response 200**
```json
{
  "success": true,
  "message": "Calendar retrieved",
  "data": [
    {
      "event_id": "175e9ec1-d484-4c7a-a735-32b1a582905e",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "farm_name": "Kinangop Highlands Farm",
      "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
      "block_name": "North Field",
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "cycle_name": "Tomatoes - North Field - Long rains",
      "event_type": "PLANTING",
      "title": "Planting: Tomatoes - North Field - Long rains",
      "description": null,
      "scheduled_date": "2026-11-22",
      "status": "SCHEDULED",
      "overdue": true,
      "days_until": -31,
      "completed_at": null,
      "production_record_id": null,
      "task_id": null,
      "auto_generated": 1,
      "created_at": "2026-12-23T00:19:24"
    },
    {
      "event_id": "a5b31e49-b597-49a3-8e52-592ec06731d5",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "farm_name": "Kinangop Highlands Farm",
      "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
      "block_name": "North Field",
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "cycle_name": "Tomatoes - North Field - Long rains",
      "event_type": "SPRAYING",
      "title": "Preventive fungicide round - North Field",
      "description": null,
      "scheduled_date": "2026-12-23",
      "status": "SCHEDULED",
      "overdue": false,
      "days_until": 0,
      "completed_at": null,
      "production_record_id": null,
      "task_id": null,
      "auto_generated": 0,
      "created_at": "2026-12-23T00:19:26"
    },
    "..."
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 3,
    "total_pages": 1,
    "window": {
      "date_from": "2026-11-12",
      "date_to": "2027-01-21"
    }
  }
}
```

### Overdue activities

`GET /api/v1/calendar/overdue?farm_id={farm_id}`

**Who:** OWNER, ADMIN, AGRONOMIST (scoped)  
**Purpose:** SCHEDULED activities whose date has passed.

**Response 200**
```json
{
  "success": true,
  "message": "Overdue activities retrieved",
  "data": [
    {
      "event_id": "175e9ec1-d484-4c7a-a735-32b1a582905e",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "farm_name": "Kinangop Highlands Farm",
      "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
      "block_name": "North Field",
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "cycle_name": "Tomatoes - North Field - Long rains",
      "event_type": "PLANTING",
      "title": "Planting: Tomatoes - North Field - Long rains",
      "description": null,
      "scheduled_date": "2026-11-22",
      "status": "SCHEDULED",
      "overdue": true,
      "days_until": -31,
      "completed_at": null,
      "production_record_id": null,
      "task_id": null,
      "auto_generated": 1,
      "created_at": "2026-12-23T00:19:24"
    }
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 1,
    "total_pages": 1
  }
}
```

### Complete an activity

`PATCH /api/v1/calendar/events/{event_id}/status`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** Optionally link the production record that fulfilled it (`production_record_id`).

**Request body**
```json
{
  "status": "COMPLETED"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Event marked COMPLETED",
  "data": {
    "event_id": "a5b31e49-b597-49a3-8e52-592ec06731d5",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "farm_name": "Kinangop Highlands Farm",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "event_type": "SPRAYING",
    "title": "Preventive fungicide round - North Field",
    "description": null,
    "scheduled_date": "2026-12-23",
    "status": "COMPLETED",
    "overdue": false,
    "days_until": 0,
    "completed_at": "2026-12-23T00:19:26",
    "production_record_id": null,
    "task_id": null,
    "auto_generated": 0,
    "created_at": "2026-12-23T00:19:26"
  }
}
```

### My notifications

`GET /api/v1/notifications?per_page=5`

**Who:** Everyone (own notifications only)  
**Purpose:** Low stock, expiring inputs, weather alerts, production updates, pending approvals, harvest reminders, pest/disease alerts, tasks. In-app today; e-mail/SMS/WhatsApp can be added through the delivery table. `meta.unread` is the badge count.

**Response 200**
```json
{
  "success": true,
  "message": "Notifications retrieved",
  "data": [
    {
      "notification_id": "7124eb58-37dd-4f77-80d1-a144d03ee592",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "notification_type": "TASK_ASSIGNED",
      "title": "New task: Re-scout North Field for leaf miner",
      "message": "Due 2026-12-24. Assigned by Adam K. Admin.",
      "priority": "HIGH",
      "related_entity": "task",
      "related_id": "951b7108-2b9b-4f69-9d02-3d62d6c8ed24",
      "is_read": false,
      "read_at": null,
      "created_at": "2026-12-23T00:19:26"
    },
    {
      "notification_id": "d203fee3-4d93-42ac-ba3e-b77ea40b5190",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "notification_type": "WEATHER_ALERT",
      "title": "Heavy rain forecast on 2026-12-25",
      "message": "About 31 mm of rain is forecast. Consider delaying spraying, fertiliser application and harvesting, and check field drainage.",
      "priority": "NORMAL",
      "related_entity": "weather_alert",
      "related_id": null,
      "is_read": false,
      "read_at": null,
      "created_at": "2026-12-23T00:19:25"
    },
    "..."
  ],
  "meta": {
    "page": 1,
    "per_page": 5,
    "total": 5,
    "total_pages": 1,
    "unread": 5
  }
}
```

### Unread count

`GET /api/v1/notifications/unread-count`

**Who:** Everyone  
**Purpose:** For the header badge.

**Response 200**
```json
{
  "success": true,
  "message": "Unread count retrieved",
  "data": {
    "unread": 5,
    "high_priority": 2
  }
}
```

### Mark one as read

`PATCH /api/v1/notifications/{notification_id}/read`

**Who:** Everyone  
**Purpose:** POST /notifications/read-all marks all of them.

**Response 200**
```json
{
  "success": true,
  "message": "Notification marked as read",
  "data": null
}
```

### Agronomist tries to create a task

`POST /api/v1/tasks`

**Who:** AGRONOMIST (403)  
**Purpose:** Only owners and admins create tasks.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "title": "Nope",
  "assigned_to": "{{agro_id}}",
  "due_date": "2026-12-23"
}
```

**Response 403**
```json
{
  "success": false,
  "message": "Your role on this farm is not permitted to perform this action",
  "errors": []
}
```

### Admin tries to record a treatment

`POST /api/v1/treatments`

**Who:** ADMIN (403)  
**Purpose:** Treatments are recorded by agronomists.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "treatment_date": "2026-12-22",
  "treatment_type": "CULTURAL"
}
```

**Response 403**
```json
{
  "success": false,
  "message": "Your role on this farm is not permitted to perform this action",
  "errors": []
}
```


## 6. How the weather module works

* **Source and cache.** Data comes from Open-Meteo (no API key) for the farm's GPS point and is cached in MySQL. *The weather values in the examples above were produced by a simulated provider, because the documentation was generated without internet access; the structure is exactly what the live provider fills.* Switching provider later means adding one class (`app/services/weather_service.py`).
* **Observations and forecasts are separate tables and are labelled in every response (`type`).** Past days and the current reading are observations; today onwards is forecast. If the provider is unreachable the cached rows are returned with `stale: true`; with no cache you get 503. Nothing is invented.
* **Scheduled updates.** `flask --app run refresh-weather` refreshes every active farm and regenerates alerts (run it every 6 hours). `flask --app run generate-alerts` creates inventory, overdue-task and harvest-reminder notifications (run it daily).
* **Alert rules** (thresholds are settings you can change in `system_settings`; they are sensible defaults, not agronomic facts):

| Alert | Rule (defaults) | Basis |
|---|---|---|
| HEAVY_RAIN | forecast rain >= 25 mm/day (`weather_heavy_rain_mm`); HIGH at 2x | FORECAST |
| HIGH_TEMPERATURE | forecast max >= 32 C (`weather_high_temp_c`); HIGH at +4 C | FORECAST |
| LOW_TEMPERATURE | forecast min <= 5 C (`weather_low_temp_c`); HIGH and "frost risk" at <= 2 C | FORECAST |
| STRONG_WIND | forecast wind >= 40 km/h (`weather_strong_wind_kmh`) | FORECAST |
| SPRAY_WARNING | rain probability >= 60% (`weather_spray_rain_prob`) or >= 5 mm today/tomorrow, while crops are growing; points to the label's rain-free period | FORECAST |
| IRRIGATION_ADVISORY | < 5 mm forecast over the week (`weather_dry_spell_mm`); and < 10 mm observed in the last 14 days | FORECAST / OBSERVATION |
| DISEASE_PRESSURE | 3+ consecutive days with rain probability >= 60% and humidity >= 80%; indicative only | FORECAST |

Alerts are de-duplicated, forecast alerts that no longer hold are dismissed (and re-activated if the conditions return), finished ones expire, and MEDIUM or higher alerts notify the farm's owner, admins and agronomists.

## 7. Crop-health safety rules enforced by these endpoints

* Potential risks (knowledge base) are never presented as findings; scouting findings start SUSPECTED and are confirmed in a separate recorded step.
* The system supplies **no pesticide doses, intervals or product recommendations**. The product register starts empty; chemical treatments must carry label dose, unit and pre-harvest interval.
* A harvest cannot be recorded (or moved) inside the pre-harvest interval of a chemical treatment.
* Seeded pest, disease and advisory content is starter material (`verified: false`) until an agronomist reviews it.

## 8. Attachments in this batch

`POST /api/v1/files` accepts `entity_type=SCOUTING` (photos of symptoms; AGRONOMIST) and `PEST` / `DISEASE` (reference images; OWNER).
