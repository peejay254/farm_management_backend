# API reference - Batch 5 (seasons, dashboards, reports and exports)

Seasons, the eight dashboard APIs and the eight reports with JSON, CSV, Excel and PDF output.

Base URL: `/api/v1`. Send `Authorization: Bearer <access_token>` on every endpoint except those marked Public. Every response uses the envelope `{"success", "message", "data"[, "meta"]}` or, on failure, `{"success": false, "message", "errors": []}`.

Status codes: 200 OK - 201 created - 400 invalid request - 401 not authenticated - 403 not permitted - 404 not found - 409 conflict (duplicate, wrong state) - 422 validation / business rule - 429 rate limited - 500 server error.

All examples below are **real responses** captured from the running API.

List endpoints accept `page`, `per_page` (max 100), `sort_by`, `sort_dir` and return `meta: {page, per_page, total, total_pages}`.

## Endpoint summary

| Method | URL | Who | Purpose |
|---|---|---|---|
| POST | `/api/v1/seasons` | OWNER | A named period such as the long or short rains |
| GET | `/api/v1/seasons` | Everyone with access to the farm | Shows how many cycles belong to each season |
| PUT | `/api/v1/seasons/{season_id}` | OWNER | Name, type and dates |
| GET | `/api/v1/dashboard/overview` | OWNER, ADMIN, AGRONOMIST (sections vary by role) | Active farms, acreage under production, active cycles, crops cultivated, harvest for the period, items needing attention (records awaiting approval, low and expiring stock, overdue tasks, weather alerts, confirmed pest/disease) and - for owner/admin - the financial headline and stock value |
| GET | `/api/v1/dashboard/production` | OWNER, ADMIN, AGRONOMIST | Activities completed vs pending, by type and by month; harvest by crop and by block (with yield per acre); growth-stage distribution of open cycles; yield per acre and actual vs expected yield per cycle |
| GET | `/api/v1/dashboard/inventory` | OWNER, ADMIN | Item count, stock value, low-stock and expiring items, stock value by category, monthly consumption and purchase value, consumption by category, top consumed items |
| GET | `/api/v1/dashboard/financial` | OWNER, ADMIN | Headline figures (production costs, operational expenses, revenue, gross and net profit, margins, receivables), cost breakdown by category, revenue by source, profitability by crop and a monthly series |
| GET | `/api/v1/dashboard/harvest` | OWNER, ADMIN, AGRONOMIST (sales: OWNER, ADMIN) | Harvest totals, by crop, monthly trend per crop, quality grades (kg) and sales performance: revenue, received, outstanding, price per kg, sell-through, top customers |
| GET | `/api/v1/dashboard/crop-performance` | OWNER, ADMIN, AGRONOMIST (cost columns: OWNER, ADMIN) | Per cycle: yield per acre, actual vs expected, change versus the previous cycle of the same crop on the same block; plus comparison across blocks and crops |
| GET | `/api/v1/dashboard/weather` | OWNER, ADMIN, AGRONOMIST | Per farm: latest observed conditions, today's forecast, 7-day rain, active alerts by severity and the last 30 days of rainfall |
| GET | `/api/v1/dashboard/crop-health` | OWNER, ADMIN, AGRONOMIST | Scouting activity, pest and disease incidences, most affected crops, severity distribution, treatments (including pre-harvest intervals still running) |
| GET | `/api/v1/reports` | OWNER, ADMIN | The reports you may run, their formats and filters |
| GET | `/api/v1/reports/production` | OWNER, ADMIN | Production records with labour, equipment, other and input costs and a summary by activity |
| GET | `/api/v1/reports/harvest` | OWNER, ADMIN | Harvest sessions with grades, rejects, sold and still-available quantities and labour cost; summary by crop |
| GET | `/api/v1/reports/inventory` | OWNER, ADMIN | Stock on hand and value (default `type=stock`) |
| GET | `/api/v1/reports/expenses` | OWNER, ADMIN | Direct and overhead expenses with totals by category |
| GET | `/api/v1/reports/revenue` | OWNER, ADMIN | Crop sales and other income with totals by source |
| GET | `/api/v1/reports/profitability` | OWNER, ADMIN | Four sections: cycle profitability (gross), profitability by crop, cost breakdown by category, and the profit and loss for the period (net profit after overheads) |
| GET | `/api/v1/reports/crop-performance` | OWNER, ADMIN | Yield per acre, actual vs expected, change vs the previous cycle, comparison by crop and block |
| GET | `/api/v1/reports/farm-summary` | OWNER, ADMIN | One document: farms, production activities, harvest by crop, financial summary, profitability by crop, inventory and crop health |
| POST | `/api/v1/production-records` | AGRONOMIST | The input quantity is a request: nothing leaves stock until an admin approves the record |
| POST | `/api/v1/production-records/{rec_fert_id}/approve` | ADMIN | Stock is issued at the weighted-average cost in the same transaction |
| GET | `/api/v1/inventory/items/{dap_id}` | OWNER, ADMIN | The balance fell by 25 kg and the ledger shows a STOCK_OUT linked to the cycle and the record |
| POST | `/api/v1/treatments` | AGRONOMIST | Links what was applied (label dose, interval) to the production record that consumed the stock |
| POST | `/api/v1/users` | OWNER (409) | Usernames and e-mails are unique |
| POST | `/api/v1/harvests` | AGRONOMIST (422) | Grade A + B + C + rejected cannot exceed the quantity harvested |
| POST | `/api/v1/inventory/transactions` | ADMIN (422) | Returns cannot exceed what the STOCK_OUT issued |
| POST | `/api/v1/farms` | OWNER | A farm the admin and agronomist are NOT assigned to |
| POST | `/api/v1/blocks` | OWNER | Used to try cross-farm access |
| GET | `/api/v1/farms/{farm2_id}` | AGRONOMIST (403) | Farm-level access control: users only reach farms they are assigned to |
| GET | `/api/v1/blocks` | ADMIN (403) | Asking for a farm outside your scope is refused, not silently empty |
| GET | `/api/v1/inventory/items` | ADMIN (403) | Same rule for inventory |
| POST | `/api/v1/crop-cycles` | AGRONOMIST (403) | Cannot create records on a farm they are not assigned to |

## 1. Seasons (used as a filter by reports and finance)

### Create a season

`POST /api/v1/seasons`

**Who:** OWNER  
**Purpose:** A named period such as the long or short rains. Production cycles can be tagged with `season_id`; reports, finance and dashboards accept `season_id` as a filter.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "season_name": "Long Rains 2026",
  "season_type": "LONG_RAINS",
  "start_date": "2026-03-01",
  "end_date": "2026-08-31"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Season created successfully",
  "data": {
    "season_id": "3687d3f4-e579-41fb-8656-576249ef01be",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "season_name": "Long Rains 2026",
    "season_type": "LONG_RAINS",
    "start_date": "2026-03-01",
    "end_date": "2026-08-31",
    "created_at": "2026-12-23T00:19:27"
  }
}
```

### List seasons

`GET /api/v1/seasons?farm_id={farm_id}`

**Who:** Everyone with access to the farm  
**Purpose:** Shows how many cycles belong to each season.

**Response 200**
```json
{
  "success": true,
  "message": "Seasons retrieved",
  "data": [
    {
      "season_id": "3687d3f4-e579-41fb-8656-576249ef01be",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "season_name": "Long Rains 2026",
      "season_type": "LONG_RAINS",
      "start_date": "2026-03-01",
      "end_date": "2026-08-31",
      "created_at": "2026-12-23T00:19:27",
      "cycles": 0
    }
  ]
}
```

### Update a season

`PUT /api/v1/seasons/{season_id}`

**Who:** OWNER  
**Purpose:** Name, type and dates.

**Request body**
```json
{
  "season_name": "Long Rains 2026 (Kinangop)"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Season updated",
  "data": {
    "season_id": "3687d3f4-e579-41fb-8656-576249ef01be",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "season_name": "Long Rains 2026 (Kinangop)",
    "season_type": "LONG_RAINS",
    "start_date": "2026-03-01",
    "end_date": "2026-08-31",
    "created_at": "2026-12-23T00:19:27"
  }
}
```

## 2. Dashboards (chart-ready JSON, real aggregates)

### Overview

`GET /api/v1/dashboard/overview?farm_id={farm_id}`

**Who:** OWNER, ADMIN, AGRONOMIST (sections vary by role)  
**Purpose:** Active farms, acreage under production, active cycles, crops cultivated, harvest for the period, items needing attention (records awaiting approval, low and expiring stock, overdue tasks, weather alerts, confirmed pest/disease) and - for owner/admin - the financial headline and stock value. Default period = current financial year to date; override with date_from/date_to or financial_year. Other filters: farm_id, cycle_id, crop_id, block_id, season_id.

**Response 200**
```json
{
  "success": true,
  "message": "Dashboard data retrieved",
  "data": {
    "farms": {
      "active_farms": 1,
      "total_farm_acreage": 125.0
    },
    "production": {
      "acreage_under_production": 10.0,
      "active_cycles": 1,
      "crops_cultivated": 1,
      "crop_names": [
        "Tomatoes"
      ],
      "harvest_kg_in_period": 3600.0,
      "harvest_sessions_in_period": 2
    },
    "inventory": {
      "stock_value": 68816.0
    },
    "attention": {
      "production_records_awaiting_approval": 0,
      "low_stock_items": 0,
      "expiring_items_30_days": 0,
      "overdue_tasks": 0,
      "active_weather_alerts": 3,
      "confirmed_pest_disease_last_30_days": 1
    },
    "financial": {
      "gross_profit": 19000.0,
      "net_profit": 4000.0,
      "revenue": 48600.0,
      "direct_costs": 29600.0,
      "overheads": 15000.0
    },
    "sections_omitted_for_your_role": [],
    "period": {
      "date_from": "2026-07-01",
      "date_to": "2026-12-23",
      "financial_year": "FY2026/27",
      "default_period": true
    },
    "scope": {
      "farm_ids": [
        "cf9ea4ef-2670-4aae-b2ea-c2871979bbea"
      ],
      "cycle_filter_applied": false,
      "currency": "KES"
    },
    "generated_at": "2026-12-23T00:19:27.149880"
  }
}
```

### Overview as an agronomist

`GET /api/v1/dashboard/overview?farm_id={farm_id}`

**Who:** AGRONOMIST  
**Purpose:** Financial and inventory sections are omitted for roles without those permissions (see `sections_omitted_for_your_role`).

**Response 200**
```json
{
  "success": true,
  "message": "Dashboard data retrieved",
  "data": {
    "farms": {
      "active_farms": 1,
      "total_farm_acreage": 125.0
    },
    "production": {
      "acreage_under_production": 10.0,
      "active_cycles": 1,
      "crops_cultivated": 1,
      "crop_names": [
        "Tomatoes"
      ],
      "harvest_kg_in_period": 3600.0,
      "harvest_sessions_in_period": 2
    },
    "attention": {
      "production_records_awaiting_approval": 0,
      "overdue_tasks": 0,
      "active_weather_alerts": 3,
      "confirmed_pest_disease_last_30_days": 1
    },
    "sections_omitted_for_your_role": [
      "financial",
      "inventory"
    ],
    "period": {
      "date_from": "2026-07-01",
      "date_to": "2026-12-23",
      "financial_year": "FY2026/27",
      "default_period": true
    },
    "scope": {
      "farm_ids": [
        "cf9ea4ef-2670-4aae-b2ea-c2871979bbea"
      ],
      "cycle_filter_applied": false,
      "currency": "KES"
    },
    "generated_at": "2026-12-23T00:19:27.174123"
  }
}
```

### Production dashboard

`GET /api/v1/dashboard/production?farm_id={farm_id}`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** Activities completed vs pending, by type and by month; harvest by crop and by block (with yield per acre); growth-stage distribution of open cycles; yield per acre and actual vs expected yield per cycle.

**Response 200**
```json
{
  "success": true,
  "message": "Dashboard data retrieved",
  "data": {
    "activities": {
      "completed": 1,
      "pending": 0,
      "awaiting_approval": 0,
      "rejected": 0,
      "total": 1
    },
    "activities_by_type": [
      {
        "name": "Land preparation",
        "value": 1,
        "approved": 1
      }
    ],
    "activities_monthly": [
      {
        "month": "2026-11",
        "approved": 1,
        "pending": 0,
        "rejected": 0
      }
    ],
    "production_by_crop_kg": [
      {
        "name": "Tomatoes",
        "value": 3600.0
      }
    ],
    "production_by_block": [
      {
        "block_name": "North Field",
        "farm_name": "Kinangop Highlands Farm",
        "harvest_kg": 3600.0,
        "planted_acres": 10.0,
        "yield_kg_per_acre": 360.0
      }
    ],
    "growth_stage_distribution": [
      {
        "name": "Flowering",
        "value": 1
      }
    ],
    "growth_stage_by_crop": [
      {
        "stage": "Flowering",
        "crop": "Tomatoes",
        "cycles": 1
      }
    ],
    "yield_per_acre": [
      {
        "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
        "cycle_name": "Tomatoes - North Field - Long rains",
        "crop_name": "Tomatoes",
        "block_name": "North Field",
        "yield_kg_per_acre": 360.0
      }
    ],
    "actual_vs_expected_yield": [
      {
        "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
        "cycle_name": "Tomatoes - North Field - Long rains",
        "crop_name": "Tomatoes",
        "planted_area": 10.0,
        "expected_kg": 27000.0,
        "actual_yield_kg": 3600.0,
        "actual_vs_expected_pct": 13.33,
        "cycle_status": "HARVESTING"
      }
    ],
    "period": {
      "date_from": "2026-07-01",
      "date_to": "2026-12-23",
      "financial_year": "FY2026/27",
      "default_period": true
    },
    "scope": {
      "farm_ids": [
        "cf9ea4ef-2670-4aae-b2ea-c2871979bbea"
      ],
      "cycle_filter_applied": false,
      "currency": "KES"
    },
    "generated_at": "2026-12-23T00:19:27.197056"
  }
}
```

### Inventory dashboard

`GET /api/v1/dashboard/inventory?farm_id={farm_id}`

**Who:** OWNER, ADMIN  
**Purpose:** Item count, stock value, low-stock and expiring items, stock value by category, monthly consumption and purchase value, consumption by category, top consumed items.

**Response 200**
```json
{
  "success": true,
  "message": "Dashboard data retrieved",
  "data": {
    "totals": {
      "total_items": 3,
      "inventory_value": 68816.0,
      "low_stock_items": 0,
      "out_of_stock_items": 0,
      "expiring_items": 0,
      "expiry_alert_days": 30
    },
    "low_stock": [],
    "expiring": [],
    "inventory_value_by_category": [
      {
        "name": "Fertilizers",
        "value": 39816.0
      },
      {
        "name": "Fungicides",
        "value": 29000.0
      }
    ],
    "consumption_trend_monthly": [
      {
        "month": "2026-12",
        "consumption_value": 8920.0,
        "purchases_value": 73600.0
      }
    ],
    "consumption_value_by_category": [
      {
        "name": "Fertilizers",
        "value": 8920.0
      }
    ],
    "top_consumed_items": [
      {
        "name": "DAP fertilizer",
        "unit": "KG",
        "quantity": 60.0,
        "value": 5520.0
      },
      {
        "name": "CAN fertilizer",
        "unit": "KG",
        "quantity": 40.0,
        "value": 3400.0
      }
    ],
    "period": {
      "date_from": "2026-07-01",
      "date_to": "2026-12-23",
      "financial_year": "FY2026/27",
      "default_period": true
    },
    "scope": {
      "farm_ids": [
        "cf9ea4ef-2670-4aae-b2ea-c2871979bbea"
      ],
      "cycle_filter_applied": false,
      "currency": "KES"
    },
    "generated_at": "2026-12-23T00:19:27.221532"
  }
}
```

### Financial dashboard

`GET /api/v1/dashboard/financial?farm_id={farm_id}`

**Who:** OWNER, ADMIN  
**Purpose:** Headline figures (production costs, operational expenses, revenue, gross and net profit, margins, receivables), cost breakdown by category, revenue by source, profitability by crop and a monthly series.

**Response 200**
```json
{
  "success": true,
  "message": "Dashboard data retrieved",
  "data": {
    "headline": {
      "total_production_costs": 29600.0,
      "total_operational_expenses": 15000.0,
      "total_revenue": 48600.0,
      "gross_profit": 19000.0,
      "gross_margin_pct": 39.09,
      "net_profit": 4000.0,
      "net_margin_pct": 8.23,
      "receivables_outstanding": 0.0
    },
    "cost_breakdown_by_category": [
      {
        "name": "Land preparation",
        "code": "LAND_PREP",
        "value": 17000.0,
        "percent": 57.43
      },
      {
        "name": "Transport",
        "code": "TRANSPORT",
        "value": 9000.0,
        "percent": 30.41
      },
      "..."
    ],
    "overheads_by_category": [
      {
        "category_code": "ADMINISTRATION",
        "amount": 15000.0
      }
    ],
    "revenue_by_source": [
      {
        "name": "BYPRODUCT_SALE",
        "value": 3600.0,
        "percent": 7.41
      },
      {
        "name": "CROP_SALE",
        "value": 45000.0,
        "percent": 92.59
      }
    ],
    "profitability_by_crop": [
      {
        "crop_id": 1,
        "crop_name": "Tomatoes",
        "revenue": 48600.0,
        "direct_costs": 29600.0,
        "gross_profit": 19000.0,
        "gross_margin_pct": 39.09
      }
    ],
    "monthly": [
      {
        "month": "2026-11",
        "revenue": 0.0,
        "direct_costs": 17000.0,
        "overheads": 0.0,
        "gross_profit": -17000.0,
        "net_profit": -17000.0
      },
      {
        "month": "2026-12",
        "revenue": 48600.0,
        "direct_costs": 12600.0,
        "overheads": 15000.0,
        "gross_profit": 36000.0,
        "net_profit": 21000.0
      }
    ],
    "metrics": {
      "planted_area_acres": 10.0,
      "cost_per_acre": 2960.0,
      "revenue_per_acre": 4860.0,
      "harvest_kg": 3600.0,
      "cost_per_kg": 8.22,
      "revenue_per_kg": 13.5,
      "basis": "cycles that had cost or revenue in the period"
    },
    "overheads_note": null,
    "period": {
      "date_from": "2026-07-01",
      "date_to": "2026-12-23",
      "financial_year": "FY2026/27",
      "default_period": true
    },
    "scope": {
      "farm_ids": [
        "cf9ea4ef-2670-4aae-b2ea-c2871979bbea"
      ],
      "cycle_filter_applied": false,
      "currency": "KES"
    },
    "generated_at": "2026-12-23T00:19:27.254833"
  }
}
```

### Harvest dashboard

`GET /api/v1/dashboard/harvest?farm_id={farm_id}`

**Who:** OWNER, ADMIN, AGRONOMIST (sales: OWNER, ADMIN)  
**Purpose:** Harvest totals, by crop, monthly trend per crop, quality grades (kg) and sales performance: revenue, received, outstanding, price per kg, sell-through, top customers.

**Response 200**
```json
{
  "success": true,
  "message": "Dashboard data retrieved",
  "data": {
    "totals": {
      "harvest_sessions": 2,
      "total_harvested_kg": 3600.0
    },
    "harvest_by_crop_kg": [
      {
        "name": "Tomatoes",
        "value": 3600.0,
        "sessions": 2
      }
    ],
    "harvest_trend_monthly": [
      {
        "month": "2026-12",
        "total_kg": 3600.0,
        "Tomatoes": 3600.0
      }
    ],
    "trend_crops": [
      "Tomatoes"
    ],
    "quality_grades_kg": [
      {
        "name": "Grade A",
        "value": 1500.0
      },
      {
        "name": "Grade B",
        "value": 600.0
      },
      "..."
    ],
    "sales": {
      "sales_count": 1,
      "revenue": 45000.0,
      "received": 45000.0,
      "outstanding": 0.0,
      "sold_kg": 1000.0,
      "average_price_per_kg": 45.0,
      "sell_through_of_period_harvests_pct": 28.99,
      "revenue_by_crop": [
        {
          "name": "Tomatoes",
          "value": 45000.0
        }
      ],
      "revenue_monthly": [
        {
          "month": "2026-12",
          "revenue": 45000.0,
          "received": 45000.0
        }
      ],
      "payment_status": [
        {
          "name": "PAID",
          "value": 1
        }
      ],
      "top_customers": [
        {
          "name": "Wakulima Market",
          "value": 45000.0
        }
      ]
    },
    "period": {
      "date_from": "2026-07-01",
      "date_to": "2026-12-23",
      "financial_year": "FY2026/27",
      "default_period": true
    },
    "scope": {
      "farm_ids": [
        "cf9ea4ef-2670-4aae-b2ea-c2871979bbea"
      ],
      "cycle_filter_applied": false,
      "currency": "KES"
    },
    "generated_at": "2026-12-23T00:19:27.285853"
  }
}
```

### Crop performance dashboard

`GET /api/v1/dashboard/crop-performance?farm_id={farm_id}`

**Who:** OWNER, ADMIN, AGRONOMIST (cost columns: OWNER, ADMIN)  
**Purpose:** Per cycle: yield per acre, actual vs expected, change versus the previous cycle of the same crop on the same block; plus comparison across blocks and crops. The period filters on the planting date (default: every cycle).

**Response 200**
```json
{
  "success": true,
  "message": "Dashboard data retrieved",
  "data": {
    "by_crop": [
      {
        "crop_name": "Tomatoes",
        "cycles": 1,
        "planted_acres": 10.0,
        "harvest_kg": 3600.0,
        "avg_yield_kg_per_acre": 360.0,
        "yield_vs_expected_pct": 13.33
      }
    ],
    "block_comparison": [
      {
        "crop_name": "Tomatoes",
        "block_name": "North Field",
        "cycles": 1,
        "avg_yield_kg_per_acre": 360.0
      }
    ],
    "cycles": [
      {
        "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
        "cycle_name": "Tomatoes - North Field - Long rains",
        "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
        "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
        "block_name": "North Field",
        "crop_id": 1,
        "crop_name": "Tomatoes",
        "planting_date": "2026-11-22",
        "cycle_status": "HARVESTING",
        "planted_area": 10.0,
        "actual_yield_kg": 3600.0,
        "yield_kg_per_acre": 360.0,
        "expected_yield": 27000.0,
        "expected_yield_unit": "KG",
        "cost_per_kg": 8.22,
        "total_cost": 29600.0,
        "total_revenue": 48600.0,
        "gross_profit": 19000.0,
        "expected_kg": 27000.0,
        "actual_vs_expected_pct": 13.33,
        "previous_cycle_yield_kg_per_acre": null,
        "change_vs_previous_cycle_pct": null
      }
    ],
    "period": {
      "date_from": null,
      "date_to": null,
      "financial_year": null,
      "default_period": true
    },
    "scope": {
      "farm_ids": [
        "cf9ea4ef-2670-4aae-b2ea-c2871979bbea"
      ],
      "cycle_filter_applied": false,
      "currency": "KES"
    },
    "generated_at": "2026-12-23T00:19:27.311452"
  }
}
```

### Weather dashboard

`GET /api/v1/dashboard/weather?farm_id={farm_id}`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** Per farm: latest observed conditions, today's forecast, 7-day rain, active alerts by severity and the last 30 days of rainfall. Reads the cache only; it never calls the weather provider.

**Response 200**
```json
{
  "success": true,
  "message": "Dashboard data retrieved",
  "data": {
    "farms": [
      {
        "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
        "farm_name": "Kinangop Highlands Farm",
        "has_location": true,
        "current": {
          "observed_at": "2026-12-23T00:19:00",
          "temperature": 19.4,
          "rainfall": 0.2,
          "humidity": 81.0,
          "wind_speed": 13.0,
          "wind_direction": 220,
          "data_source": "open-meteo"
        },
        "today_forecast": {
          "forecast_date": "2026-12-23",
          "temperature_min": 9.0,
          "temperature_max": 22.5,
          "rainfall_probability": 40.0,
          "expected_rainfall": 2.0,
          "weather_description": "Overcast"
        },
        "next_7_days_rain_mm": 52.9,
        "alerts": {
          "total": 3,
          "by_severity": {
            "MEDIUM": 1,
            "LOW": 2
          }
        },
        "rainfall_last_30_days": [
          {
            "date": "2026-12-16",
            "rainfall_mm": 3.2
          },
          {
            "date": "2026-12-17",
            "rainfall_mm": 0.0
          },
          "..."
        ],
        "cache": {
          "fetched_at": "2026-12-23T00:19:25",
          "age_minutes": 0
        }
      }
    ],
    "note": "Served from the MySQL cache; use POST /weather/refresh/{farm_id} or the scheduled job to update it.",
    "period": {
      "date_from": null,
      "date_to": null,
      "financial_year": null,
      "default_period": false
    },
    "scope": {
      "farm_ids": [
        "cf9ea4ef-2670-4aae-b2ea-c2871979bbea"
      ],
      "cycle_filter_applied": false,
      "currency": "KES"
    },
    "generated_at": "2026-12-23T00:19:27.336192"
  }
}
```

### Crop-health dashboard

`GET /api/v1/dashboard/crop-health?farm_id={farm_id}`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** Scouting activity, pest and disease incidences, most affected crops, severity distribution, treatments (including pre-harvest intervals still running).

**Response 200**
```json
{
  "success": true,
  "message": "Dashboard data retrieved",
  "data": {
    "scouting": {
      "records": 3,
      "clean_rounds": 1,
      "findings": 2,
      "confirmed": 1,
      "suspected": 1,
      "ruled_out": 0
    },
    "pest_incidences": [
      {
        "name": "Tomato leafminer",
        "records": 1,
        "confirmed": 1,
        "avg_incidence_pct": 10.0
      }
    ],
    "disease_incidences": [
      {
        "name": "Late blight",
        "records": 1,
        "confirmed": 0,
        "avg_incidence_pct": 15.0
      }
    ],
    "most_affected_crops": [
      {
        "name": "Tomatoes",
        "findings": 2,
        "confirmed": 1,
        "high_severity": 1,
        "avg_incidence_pct": 12.5
      }
    ],
    "severity_distribution": [
      {
        "name": "MODERATE",
        "value": 1
      },
      {
        "name": "HIGH",
        "value": 1
      }
    ],
    "scouting_activity_monthly": [
      {
        "month": "2026-12",
        "scouting_rounds": 3,
        "findings": 2
      }
    ],
    "treatments": {
      "total": 2,
      "chemical": 1,
      "pre_harvest_intervals_running": 1,
      "label_not_followed": 0,
      "by_type": [
        {
          "name": "CULTURAL",
          "value": 1
        },
        {
          "name": "CHEMICAL",
          "value": 1
        }
      ],
      "by_crop": [
        {
          "name": "Tomatoes",
          "value": 2
        }
      ]
    },
    "period": {
      "date_from": "2026-07-01",
      "date_to": "2026-12-23",
      "financial_year": "FY2026/27",
      "default_period": true
    },
    "scope": {
      "farm_ids": [
        "cf9ea4ef-2670-4aae-b2ea-c2871979bbea"
      ],
      "cycle_filter_applied": false,
      "currency": "KES"
    },
    "generated_at": "2026-12-23T00:19:27.362704"
  }
}
```

### Agronomist asks for stock figures

`GET /api/v1/dashboard/inventory?farm_id={farm_id}`

**Who:** AGRONOMIST (403)  
**Purpose:** Inventory and financial dashboards are owner/admin only.

**Response 403**
```json
{
  "success": false,
  "message": "Your role does not have access to this resource",
  "errors": []
}
```

### Agronomist asks for financial figures

`GET /api/v1/dashboard/financial?farm_id={farm_id}`

**Who:** AGRONOMIST (403)  
**Purpose:** Same.

**Response 403**
```json
{
  "success": false,
  "message": "Your role does not have access to this resource",
  "errors": []
}
```

### Invalid period

`GET /api/v1/dashboard/overview?farm_id={farm_id}&financial_year=2026&date_from=2026-07-01`

**Who:** OWNER (400)  
**Purpose:** Use either financial_year or date_from/date_to.

**Response 400**
```json
{
  "success": false,
  "message": "Use either financial_year or date_from/date_to, not both",
  "errors": []
}
```

## 3. Reports (OWNER, ADMIN) - JSON here; CSV, Excel and PDF with ?format=

### List available reports

`GET /api/v1/reports`

**Who:** OWNER, ADMIN  
**Purpose:** The reports you may run, their formats and filters.

**Response 200**
```json
{
  "success": true,
  "message": "Reports retrieved",
  "data": [
    {
      "name": "production",
      "title": "Production Activities Report",
      "description": "Production records with labour, equipment, other and input costs; summary by activity.",
      "url": "/api/v1/reports/production",
      "formats": [
        "json",
        "csv",
        "..."
      ],
      "filters": [
        "farm_id",
        "crop_id",
        "..."
      ]
    },
    {
      "name": "harvest",
      "title": "Harvest Report",
      "description": "Harvest sessions with grades, rejects, sales position and labour; summary by crop.",
      "url": "/api/v1/reports/harvest",
      "formats": [
        "json",
        "csv",
        "..."
      ],
      "filters": [
        "farm_id",
        "crop_id",
        "..."
      ]
    },
    "..."
  ]
}
```

### Production report

`GET /api/v1/reports/production?farm_id={farm_id}&format=json`

**Who:** OWNER, ADMIN  
**Purpose:** Production records with labour, equipment, other and input costs and a summary by activity. Extra filter: status. Totals count approved records only.

**Response 200**
```json
{
  "success": true,
  "message": "Production Activities Report generated",
  "data": {
    "report": "production",
    "title": "Production Activities Report",
    "filters": [
      {
        "label": "Farm(s)",
        "value": "Kinangop Highlands Farm"
      },
      {
        "label": "Period",
        "value": "All dates"
      }
    ],
    "generated_at": "2026-12-23T00:19:27.457577",
    "generated_by": "Jane Farmer",
    "notes": [],
    "sections": [
      {
        "title": "Production records",
        "note": "Records: 1 (approved 1, submitted 0, draft 0, rejected 0). Only approved records count towards costs.",
        "columns": [
          {
            "key": "date",
            "label": "Date",
            "type": "date"
          },
          {
            "key": "farm",
            "label": "Farm",
            "type": "text"
          },
          "..."
        ],
        "rows": [
          {
            "date": "2026-11-17",
            "farm": "Kinangop Highlands Farm",
            "block": "North Field",
            "crop": "Tomatoes",
            "cycle": "Tomatoes - North Field - Long rains",
            "activity": "Land preparation",
            "description": "Ploughing and harrowing 10 acres",
            "labour_used": 6.0,
            "labour_cost": 5000.0,
            "equipment_cost": 12000.0,
            "other_cost": 0.0,
            "inputs_cost": 0.0,
            "status": "APPROVED",
            "recorded_by": "Agnes Agronomist",
            "total_cost": 17000.0
          }
        ],
        "totals": {
          "date": "Approved records total",
          "labour_cost": 5000.0,
          "equipment_cost": 12000.0,
          "other_cost": 0.0,
          "inputs_cost": 0.0,
          "total_cost": 17000.0
        }
      },
      {
        "title": "Summary by activity",
        "note": null,
        "columns": [
          {
            "key": "activity",
            "label": "Activity",
            "type": "text"
          },
          {
            "key": "records",
            "label": "Records",
            "type": "int"
          },
          "..."
        ],
        "rows": [
          {
            "activity": "Land preparation",
            "records": 1,
            "approved": 1,
            "approved_cost": 17000.0
          }
        ],
        "totals": null
      }
    ]
  }
}
```

### Harvest report

`GET /api/v1/reports/harvest?farm_id={farm_id}&format=json`

**Who:** OWNER, ADMIN  
**Purpose:** Harvest sessions with grades, rejects, sold and still-available quantities and labour cost; summary by crop.

**Response 200**
```json
{
  "success": true,
  "message": "Harvest Report generated",
  "data": {
    "report": "harvest",
    "title": "Harvest Report",
    "filters": [
      {
        "label": "Farm(s)",
        "value": "Kinangop Highlands Farm"
      },
      {
        "label": "Period",
        "value": "All dates"
      }
    ],
    "generated_at": "2026-12-23T00:19:27.478012",
    "generated_by": "Adam K. Admin",
    "notes": [],
    "sections": [
      {
        "title": "Harvest records",
        "note": "Quantities are in each record's own unit; weight (kg) is normalised for comparison. Grade, rejected and saleable quantities use the record's unit.",
        "columns": [
          {
            "key": "date",
            "label": "Date",
            "type": "date"
          },
          {
            "key": "farm",
            "label": "Farm",
            "type": "text"
          },
          "..."
        ],
        "rows": [
          {
            "date": "2026-12-20",
            "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
            "farm": "Kinangop Highlands Farm",
            "block": "North Field",
            "crop": "Tomatoes",
            "cycle": "Tomatoes - North Field - Long rains",
            "quantity_harvested": 2400.0,
            "unit": "KG",
            "quantity_kg": 2400.0,
            "grade_a_quantity": 1500.0,
            "grade_b_quantity": 600.0,
            "grade_c_quantity": 200.0,
            "rejected_quantity": 100.0,
            "saleable_quantity": 2300.0,
            "sold": 1000.0,
            "harvesting_labour_cost": 3600.0,
            "recorded_by": "Agnes Agronomist",
            "available": 1300.0
          },
          {
            "date": "2026-12-21",
            "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
            "farm": "Kinangop Highlands Farm",
            "block": "North Field",
            "crop": "Tomatoes",
            "cycle": "Tomatoes - North Field - Long rains",
            "quantity_harvested": 1.2,
            "unit": "TONNE",
            "quantity_kg": 1200.0,
            "grade_a_quantity": 0.0,
            "grade_b_quantity": 0.0,
            "grade_c_quantity": 0.0,
            "rejected_quantity": 0.05,
            "saleable_quantity": 1.15,
            "sold": 0.0,
            "harvesting_labour_cost": 0.0,
            "recorded_by": "Agnes Agronomist",
            "available": 1.15
          }
        ],
        "totals": {
          "date": "Total",
          "quantity_kg": 3600.0,
          "harvesting_labour_cost": 3600.0
        }
      },
      {
        "title": "Summary by crop",
        "note": null,
        "columns": [
          {
            "key": "crop",
            "label": "Crop",
            "type": "text"
          },
          {
            "key": "sessions",
            "label": "Harvest sessions",
            "type": "int"
          },
          "..."
        ],
        "rows": [
          {
            "crop": "Tomatoes",
            "sessions": 2,
            "kg": 3600.0,
            "labour": 3600.0
          }
        ],
        "totals": null
      }
    ]
  }
}
```

### Inventory stock report

`GET /api/v1/reports/inventory?farm_id={farm_id}&format=json`

**Who:** OWNER, ADMIN  
**Purpose:** Stock on hand and value (default `type=stock`).

**Response 200**
```json
{
  "success": true,
  "message": "Inventory Report generated",
  "data": {
    "report": "inventory",
    "title": "Inventory Stock Report",
    "filters": [
      {
        "label": "Farm(s)",
        "value": "Kinangop Highlands Farm"
      },
      {
        "label": "Period",
        "value": "All dates"
      }
    ],
    "generated_at": "2026-12-23T00:19:27.498327",
    "generated_by": "Jane Farmer",
    "notes": [],
    "sections": [
      {
        "title": "Stock on hand (as at 2026-12-23)",
        "note": null,
        "columns": [
          {
            "key": "farm",
            "label": "Farm",
            "type": "text"
          },
          {
            "key": "category",
            "label": "Category",
            "type": "text"
          },
          "..."
        ],
        "rows": [
          {
            "farm": "Kinangop Highlands Farm",
            "category": "Fertilizers",
            "item": "CAN fertilizer",
            "brand": "Yara",
            "unit": "KG",
            "quantity": 200.0,
            "avg_cost": 85.0,
            "value": 17000.0,
            "reorder_level": 0.0,
            "low_stock": false,
            "expiry_date": null,
            "days_to_expiry": null,
            "location": null,
            "status": "ACTIVE"
          },
          {
            "farm": "Kinangop Highlands Farm",
            "category": "Fertilizers",
            "item": "DAP fertilizer",
            "brand": "Yara",
            "unit": "KG",
            "quantity": 248.0,
            "avg_cost": 92.0,
            "value": 22816.0,
            "reorder_level": 80.0,
            "low_stock": false,
            "expiry_date": "2028-03-31",
            "days_to_expiry": 464,
            "location": "Main store - shelf 2",
            "status": "ACTIVE"
          },
          "..."
        ],
        "totals": {
          "farm": "Total value (active items)",
          "value": 68816.0
        }
      },
      {
        "title": "Value by category",
        "note": null,
        "columns": [
          {
            "key": "category",
            "label": "Category",
            "type": "text"
          },
          {
            "key": "items",
            "label": "Items",
            "type": "int"
          },
          "..."
        ],
        "rows": [
          {
            "category": "Fertilizers",
            "items": 2,
            "value": 39816.0
          },
          {
            "category": "Fungicides",
            "items": 1,
            "value": 29000.0
          }
        ],
        "totals": null
      }
    ]
  }
}
```

### Inventory movements report

`GET /api/v1/reports/inventory?farm_id={farm_id}&type=movements&format=json`

**Who:** OWNER, ADMIN  
**Purpose:** `type=movements`: every stock movement in the period with totals by type.

**Response 200**
```json
{
  "success": true,
  "message": "Inventory Report generated",
  "data": {
    "report": "inventory",
    "title": "Inventory Movements Report",
    "filters": [
      {
        "label": "Farm(s)",
        "value": "Kinangop Highlands Farm"
      },
      {
        "label": "Period",
        "value": "All dates"
      }
    ],
    "generated_at": "2026-12-23T00:19:27.519369",
    "generated_by": "Jane Farmer",
    "notes": [],
    "sections": [
      {
        "title": "Stock movements",
        "note": null,
        "columns": [
          {
            "key": "date",
            "label": "Date",
            "type": "date"
          },
          {
            "key": "farm",
            "label": "Farm",
            "type": "text"
          },
          "..."
        ],
        "rows": [
          {
            "date": "2026-12-07",
            "farm": "Kinangop Highlands Farm",
            "item": "CAN fertilizer",
            "unit": "KG",
            "type": "STOCK_OUT",
            "quantity": -40.0,
            "unit_cost": 85.0,
            "total_cost": 3400.0,
            "supplier": null,
            "reference": "PR-d73d95c6-bca3-4fee-9fb2-b80b733c3742-1",
            "cycle": "Tomatoes - North Field - Long rains",
            "reason": null,
            "recorded_by": "Adam K. Admin",
            "remarks": "Issued on approval of production record"
          },
          {
            "date": "2026-12-23",
            "farm": "Kinangop Highlands Farm",
            "item": "CAN fertilizer",
            "unit": "KG",
            "type": "STOCK_IN",
            "quantity": 200.0,
            "unit_cost": 85.0,
            "total_cost": 17000.0,
            "supplier": null,
            "reference": "OPENING-DOC",
            "cycle": null,
            "reason": null,
            "recorded_by": "Jane Farmer",
            "remarks": null
          },
          "..."
        ],
        "totals": null
      },
      {
        "title": "Totals by type",
        "note": null,
        "columns": [
          {
            "key": "type",
            "label": "Type",
            "type": "text"
          },
          {
            "key": "movements",
            "label": "Movements",
            "type": "int"
          },
          "..."
        ],
        "rows": [
          {
            "type": "STOCK_OUT",
            "movements": 2,
            "value": 8920.0
          },
          {
            "type": "STOCK_IN",
            "movements": 3,
            "value": 73600.0
          },
          "..."
        ],
        "totals": null
      }
    ]
  }
}
```

### Expenses report

`GET /api/v1/reports/expenses?farm_id={farm_id}&format=json`

**Who:** OWNER, ADMIN  
**Purpose:** Direct and overhead expenses with totals by category. Extra filters: category, type.

**Response 200**
```json
{
  "success": true,
  "message": "Farm Expenses Report generated",
  "data": {
    "report": "expenses",
    "title": "Farm Expenses Report",
    "filters": [
      {
        "label": "Farm(s)",
        "value": "Kinangop Highlands Farm"
      },
      {
        "label": "Period",
        "value": "All dates"
      }
    ],
    "generated_at": "2026-12-23T00:19:27.539048",
    "generated_by": "Adam K. Admin",
    "notes": [],
    "sections": [
      {
        "title": "Expenses",
        "note": "Purchases of inventory items are not expenses until the stock is used (see the profitability report). DIRECT = attributed to a cycle; OVERHEAD = general farm cost.",
        "columns": [
          {
            "key": "date",
            "label": "Date",
            "type": "date"
          },
          {
            "key": "farm",
            "label": "Farm",
            "type": "text"
          },
          "..."
        ],
        "rows": [
          {
            "date": "2026-12-21",
            "farm": "Kinangop Highlands Farm",
            "type": "OVERHEAD",
            "category": "Administration",
            "description": "Farm office rent - December",
            "cycle": null,
            "block": null,
            "amount": 15000.0,
            "method": "CASH",
            "reference": null,
            "recorded_by": "Adam K. Admin"
          },
          {
            "date": "2026-12-21",
            "farm": "Kinangop Highlands Farm",
            "type": "DIRECT",
            "category": "Transport",
            "description": "Transport of tomatoes to Nakuru market",
            "cycle": "Tomatoes - North Field - Long rains",
            "block": null,
            "amount": 9000.0,
            "method": "MPESA",
            "reference": "SH41XK92",
            "recorded_by": "Adam K. Admin"
          }
        ],
        "totals": {
          "date": "Total",
          "amount": 24000.0
        }
      },
      {
        "title": "Summary by category",
        "note": null,
        "columns": [
          {
            "key": "category",
            "label": "Category",
            "type": "text"
          },
          {
            "key": "type",
            "label": "Type",
            "type": "text"
          },
          "..."
        ],
        "rows": [
          {
            "category": "Administration",
            "type": "OVERHEAD",
            "count": 1,
            "amount": 15000.0
          },
          {
            "category": "Transport",
            "type": "DIRECT",
            "count": 1,
            "amount": 9000.0
          }
        ],
        "totals": null
      }
    ]
  }
}
```

### Revenue report

`GET /api/v1/reports/revenue?farm_id={farm_id}&format=json`

**Who:** OWNER, ADMIN  
**Purpose:** Crop sales and other income with totals by source.

**Response 200**
```json
{
  "success": true,
  "message": "Farm Revenue Report generated",
  "data": {
    "report": "revenue",
    "title": "Farm Revenue Report",
    "filters": [
      {
        "label": "Farm(s)",
        "value": "Kinangop Highlands Farm"
      },
      {
        "label": "Period",
        "value": "All dates"
      }
    ],
    "generated_at": "2026-12-23T00:19:27.557336",
    "generated_by": "Adam K. Admin",
    "notes": [],
    "sections": [
      {
        "title": "Revenue",
        "note": null,
        "columns": [
          {
            "key": "date",
            "label": "Date",
            "type": "date"
          },
          {
            "key": "farm",
            "label": "Farm",
            "type": "text"
          },
          "..."
        ],
        "rows": [
          {
            "date": "2026-12-21",
            "farm": "Kinangop Highlands Farm",
            "source": "BYPRODUCT_SALE",
            "description": "Sale of tomato seedlings",
            "cycle": "Tomatoes - North Field - Long rains",
            "quantity": 300.0,
            "unit_price": 12.0,
            "amount": 3600.0,
            "payment": "PAID",
            "recorded_by": "Adam K. Admin"
          },
          {
            "date": "2026-12-23",
            "farm": "Kinangop Highlands Farm",
            "source": "CROP_SALE",
            "description": "Sale of Tomatoes to Wakulima Market",
            "cycle": "Tomatoes - North Field - Long rains",
            "quantity": 1000.0,
            "unit_price": 45.0,
            "amount": 45000.0,
            "payment": "PAID",
            "recorded_by": "Adam K. Admin"
          }
        ],
        "totals": {
          "date": "Total",
          "amount": 48600.0
        }
      },
      {
        "title": "Summary by source",
        "note": null,
        "columns": [
          {
            "key": "source",
            "label": "Source",
            "type": "text"
          },
          {
            "key": "count",
            "label": "Entries",
            "type": "int"
          },
          "..."
        ],
        "rows": [
          {
            "source": "CROP_SALE",
            "count": 1,
            "amount": 45000.0
          },
          {
            "source": "BYPRODUCT_SALE",
            "count": 1,
            "amount": 3600.0
          }
        ],
        "totals": null
      }
    ]
  }
}
```

### Profitability report

`GET /api/v1/reports/profitability?farm_id={farm_id}&format=json`

**Who:** OWNER, ADMIN  
**Purpose:** Four sections: cycle profitability (gross), profitability by crop, cost breakdown by category, and the profit and loss for the period (net profit after overheads).

**Response 200**
```json
{
  "success": true,
  "message": "Profitability Report generated",
  "data": {
    "report": "profitability",
    "title": "Profitability Report",
    "filters": [
      {
        "label": "Farm(s)",
        "value": "Kinangop Highlands Farm"
      },
      {
        "label": "Period",
        "value": "All dates"
      }
    ],
    "generated_at": "2026-12-23T00:19:27.581078",
    "generated_by": "Jane Farmer",
    "notes": [],
    "sections": [
      {
        "title": "Cycle profitability (gross profit = revenue - direct costs)",
        "note": "Cycles planted in the period. Net profit also deducts farm overheads, which are period costs - see the profit and loss section.",
        "columns": [
          {
            "key": "planting_date",
            "label": "Planted",
            "type": "date"
          },
          {
            "key": "crop_name",
            "label": "Crop",
            "type": "text"
          },
          "..."
        ],
        "rows": [
          {
            "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
            "cycle_name": "Tomatoes - North Field - Long rains",
            "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
            "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
            "block_name": "North Field",
            "crop_id": 1,
            "crop_name": "Tomatoes",
            "planting_date": "2026-11-22",
            "cycle_status": "HARVESTING",
            "planted_area": 10.0,
            "expected_yield": 27000.0,
            "expected_yield_unit": "KG",
            "actual_yield_kg": 3600.0,
            "total_cost": 29600.0,
            "total_revenue": 48600.0,
            "gross_profit": 19000.0,
            "gross_margin_pct": 39.09,
            "cost_per_acre": 2960.0,
            "revenue_per_acre": 4860.0,
            "cost_per_kg": 8.22,
            "yield_kg_per_acre": 360.0
          }
        ],
        "totals": {
          "planting_date": "Total",
          "planted_area": 10.0,
          "actual_yield_kg": 3600.0,
          "total_cost": 29600.0,
          "total_revenue": 48600.0,
          "gross_profit": 19000.0,
          "gross_margin_pct": 39.09
        }
      },
      {
        "title": "Profitability by crop (gross)",
        "note": null,
        "columns": [
          {
            "key": "crop_name",
            "label": "Crop",
            "type": "text"
          },
          {
            "key": "cycles",
            "label": "Cycles",
            "type": "int"
          },
          "..."
        ],
        "rows": [
          {
            "crop_id": 1,
            "crop_name": "Tomatoes",
            "cycles": 1,
            "planted_area": 10.0,
            "actual_yield_kg": 3600.0,
            "yield_kg_per_acre": 360.0,
            "expected_yield_kg": 27000.0,
            "yield_vs_expected_pct": 13.33,
            "total_cost": 29600.0,
            "total_revenue": 48600.0,
            "gross_profit": 19000.0,
            "gross_margin_pct": 39.09,
            "cost_per_acre": 2960.0,
            "revenue_per_acre": 4860.0,
            "cost_per_kg": 8.22
          }
        ],
        "totals": null
      },
      "..."
    ]
  }
}
```

### Crop performance report

`GET /api/v1/reports/crop-performance?farm_id={farm_id}&format=json`

**Who:** OWNER, ADMIN  
**Purpose:** Yield per acre, actual vs expected, change vs the previous cycle, comparison by crop and block.

**Response 200**
```json
{
  "success": true,
  "message": "Crop Performance Report generated",
  "data": {
    "report": "crop-performance",
    "title": "Crop Performance Report",
    "filters": [
      {
        "label": "Farm(s)",
        "value": "Kinangop Highlands Farm"
      },
      {
        "label": "Period",
        "value": "All dates"
      }
    ],
    "generated_at": "2026-12-23T00:19:27.599625",
    "generated_by": "Jane Farmer",
    "notes": [],
    "sections": [
      {
        "title": "Cycles",
        "note": "Previous-cycle comparison is against the previous cycle of the same crop on the same block.",
        "columns": [
          {
            "key": "crop_name",
            "label": "Crop",
            "type": "text"
          },
          {
            "key": "block_name",
            "label": "Block",
            "type": "text"
          },
          "..."
        ],
        "rows": [
          {
            "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
            "cycle_name": "Tomatoes - North Field - Long rains",
            "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
            "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
            "block_name": "North Field",
            "crop_id": 1,
            "crop_name": "Tomatoes",
            "planting_date": "2026-11-22",
            "cycle_status": "HARVESTING",
            "planted_area": 10.0,
            "actual_yield_kg": 3600.0,
            "yield_kg_per_acre": 360.0,
            "expected_yield": 27000.0,
            "expected_yield_unit": "KG",
            "cost_per_kg": 8.22,
            "total_cost": 29600.0,
            "total_revenue": 48600.0,
            "gross_profit": 19000.0,
            "expected_kg": 27000.0,
            "actual_vs_expected_pct": 13.33,
            "previous_cycle_yield_kg_per_acre": null,
            "change_vs_previous_cycle_pct": null
          }
        ],
        "totals": null
      },
      {
        "title": "By crop",
        "note": null,
        "columns": [
          {
            "key": "crop_name",
            "label": "Crop",
            "type": "text"
          },
          {
            "key": "cycles",
            "label": "Cycles",
            "type": "int"
          },
          "..."
        ],
        "rows": [
          {
            "crop_name": "Tomatoes",
            "cycles": 1,
            "planted_acres": 10.0,
            "harvest_kg": 3600.0,
            "avg_yield_kg_per_acre": 360.0,
            "yield_vs_expected_pct": 13.33
          }
        ],
        "totals": null
      },
      "..."
    ]
  }
}
```

### Farm summary report

`GET /api/v1/reports/farm-summary?farm_id={farm_id}&format=json`

**Who:** OWNER, ADMIN  
**Purpose:** One document: farms, production activities, harvest by crop, financial summary, profitability by crop, inventory and crop health.

**Response 200**
```json
{
  "success": true,
  "message": "Farm Summary Report generated",
  "data": {
    "report": "farm-summary",
    "title": "Farm Summary Report",
    "filters": [
      {
        "label": "Farm(s)",
        "value": "Kinangop Highlands Farm"
      },
      {
        "label": "Period",
        "value": "All dates"
      }
    ],
    "generated_at": "2026-12-23T00:19:27.631512",
    "generated_by": "Jane Farmer",
    "notes": [],
    "sections": [
      {
        "title": "Farms",
        "note": null,
        "columns": [
          {
            "key": "farm_name",
            "label": "Farm",
            "type": "text"
          },
          {
            "key": "farm_code",
            "label": "Code",
            "type": "text"
          },
          "..."
        ],
        "rows": [
          {
            "farm_name": "Kinangop Highlands Farm",
            "farm_code": "FRM-C8OKR5",
            "county": "Nyandarua",
            "total_acreage": 125.0,
            "blocks": 1,
            "acres_under_production": 10.0,
            "active_cycles": 1,
            "users": 2
          }
        ],
        "totals": {
          "farm_name": "Total",
          "total_acreage": 125.0,
          "acres_under_production": 10.0,
          "active_cycles": 1.0
        }
      },
      {
        "title": "Production activities in the period",
        "note": null,
        "columns": [
          {
            "key": "measure",
            "label": "Measure",
            "type": "text"
          },
          {
            "key": "value",
            "label": "Value",
            "type": "int"
          }
        ],
        "rows": [
          {
            "measure": "Completed (approved)",
            "value": 1
          },
          {
            "measure": "Pending (draft + submitted)",
            "value": 0
          },
          "..."
        ],
        "totals": null
      },
      "..."
    ]
  }
}
```

### Agronomist asks for a report

`GET /api/v1/reports/production?farm_id={farm_id}`

**Who:** AGRONOMIST (403)  
**Purpose:** Reports are owner/admin only.

**Response 403**
```json
{
  "success": false,
  "message": "You do not have permission to perform this action",
  "errors": []
}
```

### Unknown format

`GET /api/v1/reports/production?farm_id={farm_id}&format=docx`

**Who:** OWNER (400)  
**Purpose:** format must be json, csv, xlsx or pdf.

**Response 400**
```json
{
  "success": false,
  "message": "format must be one of: json, csv, xlsx, pdf",
  "errors": []
}
```

## 4. Phase 4 end-to-end checks (stock-consuming applications)

### Record a fertilizer application using stock

`POST /api/v1/production-records`

**Who:** AGRONOMIST  
**Purpose:** The input quantity is a request: nothing leaves stock until an admin approves the record.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "activity_type": "FERTILIZER_APPLICATION",
  "activity_date": "2026-12-22",
  "activity_description": "Top dressing, North Field",
  "labour_used": 2,
  "labour_cost": 1200,
  "inputs": [
    {
      "inventory_item_id": "{{dap_id}}",
      "quantity_used": 25
    }
  ],
  "submit": true
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Production record submitted for approval",
  "data": {
    "record_id": "9d82aba0-f9f8-43da-be24-d8200fae8dff",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "activity_type_id": 6,
    "activity_type": "FERTILIZER_APPLICATION",
    "activity_name": "Fertilizer application",
    "activity_date": "2026-12-22",
    "activity_description": "Top dressing, North Field",
    "labour_used": 2.0,
    "labour_cost": 1200.0,
    "equipment_cost": 0.0,
    "other_cost": 0.0,
    "activity_cost_total": 1200.0,
    "inputs_cost": 0.0,
    "approval_status": "SUBMITTED",
    "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "recorded_by_name": "Agnes Agronomist",
    "reviewed_by": null,
    "reviewed_by_name": null,
    "reviewed_at": null,
    "review_comment": null,
    "remarks": null,
    "created_at": "2026-12-23T00:19:28",
    "updated_at": "2026-12-23T00:19:28",
    "inputs": [
      {
        "id": 2,
        "inventory_item_id": "64134334-298f-4067-990a-fb069785e673",
        "item_name": "DAP fertilizer",
        "brand_name": "Yara",
        "unit": "KG",
        "quantity_used": 25.0,
        "unit_cost": null,
        "total_cost": null,
        "inventory_transaction_id": null
      }
    ],
    "total_cost": 1200.0,
    "costs_counted": false,
    "files": []
  }
}
```

### Approve it (issues 25 kg from stock)

`POST /api/v1/production-records/{rec_fert_id}/approve`

**Who:** ADMIN  
**Purpose:** Stock is issued at the weighted-average cost in the same transaction.

**Request body**
```json
{
  "comment": "Matches the store requisition"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Production record approved",
  "data": {
    "record_id": "9d82aba0-f9f8-43da-be24-d8200fae8dff",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "activity_type_id": 6,
    "activity_type": "FERTILIZER_APPLICATION",
    "activity_name": "Fertilizer application",
    "activity_date": "2026-12-22",
    "activity_description": "Top dressing, North Field",
    "labour_used": 2.0,
    "labour_cost": 1200.0,
    "equipment_cost": 0.0,
    "other_cost": 0.0,
    "activity_cost_total": 1200.0,
    "inputs_cost": 2300.0,
    "approval_status": "APPROVED",
    "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "recorded_by_name": "Agnes Agronomist",
    "reviewed_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "reviewed_by_name": "Adam K. Admin",
    "reviewed_at": "2026-12-23T00:19:28",
    "review_comment": "Matches the store requisition",
    "remarks": null,
    "created_at": "2026-12-23T00:19:28",
    "updated_at": "2026-12-23T00:19:28",
    "inputs": [
      {
        "id": 2,
        "inventory_item_id": "64134334-298f-4067-990a-fb069785e673",
        "item_name": "DAP fertilizer",
        "brand_name": "Yara",
        "unit": "KG",
        "quantity_used": 25.0,
        "unit_cost": 92.0,
        "total_cost": 2300.0,
        "inventory_transaction_id": "9324df71-cbc2-424a-bba9-5fd01e468195"
      }
    ],
    "total_cost": 3500.0,
    "costs_counted": true,
    "files": []
  }
}
```

### Check the stock balance

`GET /api/v1/inventory/items/{dap_id}`

**Who:** OWNER, ADMIN  
**Purpose:** The balance fell by 25 kg and the ledger shows a STOCK_OUT linked to the cycle and the record.

**Response 200**
```json
{
  "success": true,
  "message": "Inventory item retrieved",
  "data": {
    "item_id": "64134334-298f-4067-990a-fb069785e673",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "farm_name": "Kinangop Highlands Farm",
    "category_id": 1,
    "category_name": "Fertilizers",
    "item_name": "DAP fertilizer",
    "brand_name": "Yara",
    "product_description": null,
    "unit_of_measure": "KG",
    "reorder_level": 80.0,
    "current_quantity": 223.0,
    "average_unit_cost": 92.0,
    "stock_value": 20516.0,
    "is_low_stock": false,
    "expiry_date": "2028-03-31",
    "days_to_expiry": 464,
    "storage_location": "Main store - shelf 2",
    "status": "ACTIVE",
    "created_at": "2026-12-23T00:19:25",
    "updated_at": "2026-12-23T00:19:28",
    "recent_transactions": [
      {
        "transaction_id": "8fd1d3e0-aa50-4822-babc-0e576cf9c652",
        "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
        "item_id": "64134334-298f-4067-990a-fb069785e673",
        "item_name": "DAP fertilizer",
        "unit": "KG",
        "transaction_type": "ADJUSTMENT",
        "quantity": 2.0,
        "quantity_delta": -2.0,
        "unit_cost": 92.0,
        "total_cost": 184.0,
        "balance_after": 248.0,
        "supplier_id": null,
        "supplier_name": null,
        "reference_number": null,
        "transaction_date": "2026-12-23",
        "expiry_date": null,
        "cycle_id": null,
        "production_record_id": null,
        "destination_farm_id": null,
        "linked_transaction_id": null,
        "adjustment_reason": "Stock-take: damaged bag",
        "approved_by": "a38b2300-ff1d-4393-a290-1755402082ea",
        "recorded_by": "a38b2300-ff1d-4393-a290-1755402082ea",
        "recorded_by_name": "Jane Farmer",
        "remarks": null,
        "created_at": "2026-12-23T00:19:25.185225"
      },
      {
        "transaction_id": "95a56de6-ed3f-4009-8fe3-036cf52a9ddc",
        "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
        "item_id": "64134334-298f-4067-990a-fb069785e673",
        "item_name": "DAP fertilizer",
        "unit": "KG",
        "transaction_type": "RETURN",
        "quantity": 10.0,
        "quantity_delta": 10.0,
        "unit_cost": 92.0,
        "total_cost": 920.0,
        "balance_after": 250.0,
        "supplier_id": null,
        "supplier_name": null,
        "reference_number": null,
        "transaction_date": "2026-12-23",
        "expiry_date": null,
        "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
        "production_record_id": null,
        "destination_farm_id": null,
        "linked_transaction_id": "36c4b0f8-6f56-4e61-8a7e-5103d67be274",
        "adjustment_reason": null,
        "approved_by": null,
        "recorded_by": "a680db8b-2864-40d1-b076-daed4295d515",
        "recorded_by_name": "Adam K. Admin",
        "remarks": null,
        "created_at": "2026-12-23T00:19:25.164769"
      },
      "..."
    ]
  }
}
```

### Record a pesticide application using stock

`POST /api/v1/production-records`

**Who:** AGRONOMIST  
**Purpose:** Same flow for crop-protection products.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "activity_type": "SPRAYING",
  "activity_date": "2026-12-22",
  "activity_description": "Preventive fungicide spray, North Field",
  "labour_used": 2,
  "labour_cost": 800,
  "equipment_cost": 300,
  "inputs": [
    {
      "inventory_item_id": "{{fung_id}}",
      "quantity_used": 1.5
    }
  ],
  "submit": true
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Production record submitted for approval",
  "data": {
    "record_id": "1554d561-9f62-4b4f-b8f9-a05d04fbd7fd",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "activity_type_id": 11,
    "activity_type": "SPRAYING",
    "activity_name": "Spraying",
    "activity_date": "2026-12-22",
    "activity_description": "Preventive fungicide spray, North Field",
    "labour_used": 2.0,
    "labour_cost": 800.0,
    "equipment_cost": 300.0,
    "other_cost": 0.0,
    "activity_cost_total": 1100.0,
    "inputs_cost": 0.0,
    "approval_status": "SUBMITTED",
    "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "recorded_by_name": "Agnes Agronomist",
    "reviewed_by": null,
    "reviewed_by_name": null,
    "reviewed_at": null,
    "review_comment": null,
    "remarks": null,
    "created_at": "2026-12-23T00:19:28",
    "updated_at": "2026-12-23T00:19:28",
    "inputs": [
      {
        "id": 3,
        "inventory_item_id": "4f421772-d6a8-44e1-be2b-10c8b9a35656",
        "item_name": "Ridomil Gold",
        "brand_name": "",
        "unit": "KG",
        "quantity_used": 1.5,
        "unit_cost": null,
        "total_cost": null,
        "inventory_transaction_id": null
      }
    ],
    "total_cost": 1100.0,
    "costs_counted": false,
    "files": []
  }
}
```

### Approve the spraying record

`POST /api/v1/production-records/{rec_spray_id}/approve`

**Who:** ADMIN  
**Purpose:** Issues 1.5 kg of fungicide stock.

**Request body**
```json
{}
```

**Response 200**
```json
{
  "success": true,
  "message": "Production record approved",
  "data": {
    "record_id": "1554d561-9f62-4b4f-b8f9-a05d04fbd7fd",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "activity_type_id": 11,
    "activity_type": "SPRAYING",
    "activity_name": "Spraying",
    "activity_date": "2026-12-22",
    "activity_description": "Preventive fungicide spray, North Field",
    "labour_used": 2.0,
    "labour_cost": 800.0,
    "equipment_cost": 300.0,
    "other_cost": 0.0,
    "activity_cost_total": 1100.0,
    "inputs_cost": 2175.0,
    "approval_status": "APPROVED",
    "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "recorded_by_name": "Agnes Agronomist",
    "reviewed_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "reviewed_by_name": "Adam K. Admin",
    "reviewed_at": "2026-12-23T00:19:28",
    "review_comment": null,
    "remarks": null,
    "created_at": "2026-12-23T00:19:28",
    "updated_at": "2026-12-23T00:19:28",
    "inputs": [
      {
        "id": 3,
        "inventory_item_id": "4f421772-d6a8-44e1-be2b-10c8b9a35656",
        "item_name": "Ridomil Gold",
        "brand_name": "",
        "unit": "KG",
        "quantity_used": 1.5,
        "unit_cost": 1450.0,
        "total_cost": 2175.0,
        "inventory_transaction_id": "083245ef-dd96-42cf-bdf3-ac2784c1c48c"
      }
    ],
    "total_cost": 3275.0,
    "costs_counted": true,
    "files": []
  }
}
```

### Record the chemical treatment for that spraying

`POST /api/v1/treatments`

**Who:** AGRONOMIST  
**Purpose:** Links what was applied (label dose, interval) to the production record that consumed the stock.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "production_record_id": "{{rec_spray_id}}",
  "treatment_date": "2026-12-22",
  "treatment_type": "CHEMICAL",
  "product_id": "{{product_id}}",
  "dosage": 50,
  "application_unit": "ml per 20 L",
  "water_volume": 20,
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
    "treatment_id": "35e9fa50-5a7b-446d-b3f3-b5738a32f6fa",
    "scouting_id": null,
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "crop_name": "Tomatoes",
    "production_record_id": "1554d561-9f62-4b4f-b8f9-a05d04fbd7fd",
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
    "created_at": "2026-12-23T00:19:28",
    "safety_note": "Only use pesticides registered by PCPB (Kenya) for the crop; follow the product label for dose, water volume, protective equipment, re-entry and pre-harvest intervals, and rotate modes of action to delay resistance. These notes are general guidance, not a prescription."
  }
}
```

## 5. Phase 4 negative and cross-farm checks (all must be refused)

### Duplicate username

`POST /api/v1/users`

**Who:** OWNER (409)  
**Purpose:** Usernames and e-mails are unique.

**Request body**
```json
{
  "full_name": "Another Adam",
  "username": "adam",
  "email": "adam2@example.com",
  "role": "ADMIN"
}
```

**Response 409**
```json
{
  "success": false,
  "message": "A user with that username or e-mail already exists",
  "errors": []
}
```

### Harvest grades above the quantity

`POST /api/v1/harvests`

**Who:** AGRONOMIST (422)  
**Purpose:** Grade A + B + C + rejected cannot exceed the quantity harvested.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "harvest_date": "2026-12-21",
  "quantity_harvested": 100,
  "grade_a_quantity": 80,
  "grade_b_quantity": 40
}
```

**Response 422**
```json
{
  "success": false,
  "message": "Validation failed",
  "errors": [
    {
      "field": "grade_a_quantity",
      "message": "Grades plus rejected (120) cannot exceed the quantity harvested (100)"
    }
  ]
}
```

### Harvest of zero

`POST /api/v1/harvests`

**Who:** AGRONOMIST (422)  
**Purpose:** Quantities must be positive.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "harvest_date": "2026-12-21",
  "quantity_harvested": 0
}
```

**Response 422**
```json
{
  "success": false,
  "message": "Validation failed",
  "errors": [
    {
      "field": "quantity_harvested",
      "message": "Must be greater than 0"
    }
  ]
}
```

### Return more than was issued

`POST /api/v1/inventory/transactions`

**Who:** ADMIN (422)  
**Purpose:** Returns cannot exceed what the STOCK_OUT issued.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "item_id": "{{dap_id}}",
  "transaction_type": "RETURN",
  "quantity": 500,
  "linked_transaction_id": "{{out_tx}}"
}
```

**Response 422**
```json
{
  "success": false,
  "message": "Validation failed",
  "errors": [
    {
      "field": "quantity",
      "message": "Only 50 of the 60 issued can still be returned"
    }
  ]
}
```

### Create a second farm

`POST /api/v1/farms`

**Who:** OWNER  
**Purpose:** A farm the admin and agronomist are NOT assigned to.

**Request body**
```json
{
  "farm_name": "Second Farm",
  "county": "Kiambu",
  "total_acreage": 40,
  "latitude": -1.17,
  "longitude": 36.83
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Farm created successfully",
  "data": {
    "farm_id": "f09c0e38-cdae-473f-a2d4-25aec344fa9a",
    "farm_name": "Second Farm",
    "farm_code": "FRM-R5N1N8",
    "owner_user_id": "a38b2300-ff1d-4393-a290-1755402082ea",
    "county_id": 22,
    "county": "Kiambu",
    "sub_county": null,
    "ward": null,
    "physical_location": null,
    "latitude": -1.17,
    "longitude": 36.83,
    "altitude_m": null,
    "total_acreage": 40.0,
    "currency": "KES",
    "timezone": "Africa/Nairobi",
    "description": null,
    "status": "ACTIVE",
    "created_at": "2026-12-23T00:19:28",
    "my_role": "OWNER",
    "summary": {
      "blocks_count": 0,
      "blocks_acreage": 0.0,
      "active_cycles": 0,
      "users_count": 0
    }
  }
}
```

### Create a block on the second farm

`POST /api/v1/blocks`

**Who:** OWNER  
**Purpose:** Used to try cross-farm access.

**Request body**
```json
{
  "farm_id": "{{farm2_id}}",
  "block_name": "Other Field",
  "acreage": 10
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Block created successfully",
  "data": {
    "block_id": "1f78c443-343a-41c1-9c8e-81358e0c103d",
    "farm_id": "f09c0e38-cdae-473f-a2d4-25aec344fa9a",
    "block_name": "Other Field",
    "block_code": "B01",
    "acreage": 10.0,
    "soil_type": null,
    "irrigation_type": "RAIN_FED",
    "latitude": null,
    "longitude": null,
    "description": null,
    "status": "ACTIVE",
    "created_by": "a38b2300-ff1d-4393-a290-1755402082ea",
    "created_at": "2026-12-23T00:19:28",
    "updated_at": "2026-12-23T00:19:28",
    "deleted_at": null,
    "farm_name": "Second Farm"
  }
}
```

### Agronomist reads another farm

`GET /api/v1/farms/{farm2_id}`

**Who:** AGRONOMIST (403)  
**Purpose:** Farm-level access control: users only reach farms they are assigned to.

**Response 403**
```json
{
  "success": false,
  "message": "You do not have access to this farm",
  "errors": []
}
```

### Admin lists another farm's blocks

`GET /api/v1/blocks?farm_id={farm2_id}`

**Who:** ADMIN (403)  
**Purpose:** Asking for a farm outside your scope is refused, not silently empty.

**Response 403**
```json
{
  "success": false,
  "message": "You do not have access to this farm",
  "errors": []
}
```

### Admin reads another farm's stock

`GET /api/v1/inventory/items?farm_id={farm2_id}`

**Who:** ADMIN (403)  
**Purpose:** Same rule for inventory.

**Response 403**
```json
{
  "success": false,
  "message": "You do not have access to this farm",
  "errors": []
}
```

### Agronomist plans a cycle on another farm

`POST /api/v1/crop-cycles`

**Who:** AGRONOMIST (403)  
**Purpose:** Cannot create records on a farm they are not assigned to.

**Request body**
```json
{
  "farm_id": "{{farm2_id}}",
  "block_id": "{{block3_id}}",
  "crop_id": 1,
  "planting_date": "2026-12-21",
  "planted_area": 2
}
```

**Response 403**
```json
{
  "success": false,
  "message": "You do not have access to this farm",
  "errors": []
}
```

### Cycle on a block of a different farm

`POST /api/v1/crop-cycles`

**Who:** AGRONOMIST (422)  
**Purpose:** Even on their own farm, pointing at another farm's block is refused (and a database foreign key enforces it too).

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "block_id": "{{block3_id}}",
  "crop_id": 1,
  "planting_date": "2026-12-21",
  "planted_area": 2
}
```

**Response 422**
```json
{
  "success": false,
  "message": "Validation failed",
  "errors": [
    {
      "field": "block_id",
      "message": "Block not found on this farm"
    }
  ]
}
```

### Agronomist approves a record

`POST /api/v1/production-records/{rec_fert_id}/approve`

**Who:** AGRONOMIST (403)  
**Purpose:** Role restriction: approval is an admin permission.

**Request body**
```json
{}
```

**Response 403**
```json
{
  "success": false,
  "message": "Your role on this farm is not permitted to perform this action",
  "errors": []
}
```

### Admin tries to remove the owner's settings

`POST /api/v1/users`

**Who:** ADMIN (403)  
**Purpose:** Admins cannot create users or assign roles.

**Request body**
```json
{
  "full_name": "Sneaky",
  "username": "sneaky",
  "email": "s@example.com",
  "role": "ADMIN"
}
```

**Response 403**
```json
{
  "success": false,
  "message": "You do not have permission to perform this action",
  "errors": []
}
```


## 6. File exports (CSV, Excel, PDF)

Every report accepts `?format=csv`, `?format=xlsx` or `?format=pdf` and returns the file as an attachment (`Content-Disposition: attachment`, `Cache-Control: no-store`). Exports need the `reports.export` permission (OWNER and ADMIN), are limited to the caller's farms, and are written to the audit log (action EXPORT, with the filters used, the row count and the size).

| Format | What you get |
|---|---|
| CSV | UTF-8 with a byte-order mark (Excel opens it correctly); title, filters and generation time on top, then each section with its header, rows and totals; dates ISO, money with 2 decimals, booleans Yes/No |
| XLSX | One sheet per section; styled header row, number formats for money, quantities and percentages, totals row, filter buttons, frozen header, sensible column widths |
| PDF | Landscape A4, title and filters, each section as a paginated table with repeating headers, totals row, page numbers |

Captured example (`GET /api/v1/reports/expenses?farm_id=...&format=csv`, attachment; filename="expenses_20261223_0019.csv", 842 bytes):

```
Farm Expenses Report
Farm(s),Kinangop Highlands Farm
Period,All dates
Generated,2026-12-23 00:19 (Africa/Nairobi),Jane Farmer

Expenses
Date,Farm,Type,Category,Description,Cycle,Block,Amount (KES),Payment method,Reference,Recorded by
2026-12-21,Kinangop Highlands Farm,OVERHEAD,Administration,Farm office rent - December,,,15000.00,CASH,,Adam K. Admin
2026-12-21,Kinangop Highlands Farm,DIRECT,Transport,Transport of tomatoes to Nakuru market,Tomatoes - North Field - Long rains,,9000.00,MPESA,SH41XK92,Adam K. Admin
Total,,,,,,,24000.00,,,
Purchases of inventory items are not expenses until the stock is used (see the profitability report). DIRECT = attributed to a cycle; OVERHEAD = general farm cost.

```

The same farm's profitability workbook was 8942 bytes (attachment; filename="profitability_20261223_0019.xlsx") and the production PDF 3561 bytes (attachment; filename="production_20261223_0019.pdf").

**Safety and limits**

* *Spreadsheet-formula injection is neutralised*: any text cell that begins with `=`, `+`, `-` or `@` is written as text (prefixed with an apostrophe) in CSV and XLSX, so a hostile expense description cannot run as a formula when someone opens the export. JSON keeps the original text.
* Reports are limited to `MAX_REPORT_ROWS` rows (default 50,000) and PDFs to 5,000 rows; larger requests are refused with 422 and a hint to narrow the filters or use CSV/XLSX.
* Filters on every report: `farm_id`, `crop_id`, `cycle_id`, `block_id`, `season_id`, `date_from`/`date_to` or `financial_year` (Kenyan financial year, July to June). Some reports add `status`, `type`, `category` or `allocate_overheads`.

## 7. Dashboard conventions (for the React frontend)

* Pie/bar series are lists of `{"name": ..., "value": ...}`; time series are lists of `{"month": "2026-12", <series>: n}` (Recharts and Chart.js read these directly).
* `period` tells you exactly which dates were used (`default_period: true` means the current financial year to date); `scope` lists the farms included; `generated_at` is Africa/Nairobi time.
* Money is KES. Percentages are 0-100 numbers with two decimals; `null` means "not computable" (for example a margin with no revenue).
* Sections a role may not see are omitted rather than returned empty; the overview says which in `sections_omitted_for_your_role`.
