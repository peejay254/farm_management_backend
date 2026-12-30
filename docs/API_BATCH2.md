# API reference - Batch 2 (crops, production cycles, production records)

Crops catalogue, production cycles with growth-stage logs and observations, production records with the approval workflow, and file uploads.

Base URL: `/api/v1`. Send `Authorization: Bearer <access_token>` on every endpoint except those marked Public. Every response uses the envelope `{"success", "message", "data"[, "meta"]}` or, on failure, `{"success": false, "message", "errors": []}`.

Status codes: 200 OK - 201 created - 400 invalid request - 401 not authenticated - 403 not permitted - 404 not found - 409 conflict (duplicate, wrong state) - 422 validation / business rule - 429 rate limited - 500 server error.

All examples below are **real responses** captured from the running API.

List endpoints accept `page`, `per_page` (max 100), `sort_by`, `sort_dir` and return `meta: {page, per_page, total, total_pages}`.

## Endpoint summary

| Method | URL | Who | Purpose |
|---|---|---|---|
| GET | `/api/v1/crops` | OWNER, ADMIN, AGRONOMIST | The seven starter crops are seeded |
| GET | `/api/v1/crops/1` | OWNER, ADMIN, AGRONOMIST | Crop with its varieties and ordered growth stages |
| GET | `/api/v1/crops/1/growth-stages` | OWNER, ADMIN, AGRONOMIST | `minimum_days` / `maximum_days` = typical days after planting during which the stage occurs (NULL until configured) |
| POST | `/api/v1/crops` | OWNER | Adding a crop needs no database change: add varieties and growth stages afterwards |
| POST | `/api/v1/crops/{new_crop_id}/varieties` | OWNER | Variety with its maturity period (used to suggest the expected harvest date) |
| POST | `/api/v1/crops/{new_crop_id}/growth-stages` | OWNER | Stage order and name are unique per crop |
| POST | `/api/v1/crop-cycles` | ADMIN, AGRONOMIST of the farm (OWNER is read-only) | One crop on one block for one season |
| GET | `/api/v1/crop-cycles` | OWNER, ADMIN, AGRONOMIST (scoped) | Filters: farm_id, block_id, crop_id, status, season_id, planting_from, planting_to, q |
| GET | `/api/v1/crop-cycles/{cycle_id}` | Anyone with access to the farm | Cycle with a live summary: records by status, harvest to date, direct cost to date (approved records only), current stage |
| PUT | `/api/v1/crop-cycles/{cycle_id}` | ADMIN, AGRONOMIST | Farm, block and crop cannot change |
| GET | `/api/v1/crop-cycles/{cycle_id}/growth-stages` | Anyone with access to the farm | The crop's stages with `logged`, `is_current` (latest logged stage) and `expected_now` (days since planting inside the configured range) |
| POST | `/api/v1/crop-cycles/{cycle_id}/stage-logs` | AGRONOMIST | The stage actually observed in the field |
| GET | `/api/v1/crop-cycles/{cycle_id}/stage-logs` | Anyone with access to the farm | Newest first |
| POST | `/api/v1/crop-cycles/{cycle_id}/observations` | ADMIN, AGRONOMIST | Free-form observation |
| GET | `/api/v1/crop-cycles/{cycle_id}/observations` | Anyone with access to the farm | Filters: type, severity |
| GET | `/api/v1/activity-types` | OWNER, ADMIN, AGRONOMIST | Codes accepted in `activity_type` |
| POST | `/api/v1/production-records` | AGRONOMIST | Saved as DRAFT |
| PUT | `/api/v1/production-records/{record_id}` | Author (own DRAFT/REJECTED); ADMIN (draft, submitted, and cost fields of approved) | An approved record's inputs are locked because stock was already issued |
| POST | `/api/v1/production-records/{record_id}/submit` | Author | DRAFT or REJECTED -> SUBMITTED |
| POST | `/api/v1/production-records/{record_id}/approve` | ADMIN (cannot approve a record they recorded) | SUBMITTED -> APPROVED |
| POST | `/api/v1/production-records/{record2_id}/reject` | ADMIN | A reason is mandatory; the author is notified and can edit and resubmit |
| DELETE | `/api/v1/production-records/{record2_id}` | Author (DRAFT/REJECTED); ADMIN (any status) | Soft delete |
| GET | `/api/v1/production-records` | OWNER, ADMIN, AGRONOMIST (scoped) | Filters: farm_id, cycle_id, block_id, crop_id, activity_type, status, recorded_by, date_from, date_to, q |
| GET | `/api/v1/production-records/{record_id}` | Anyone with access to the farm | Record with inputs, costs, reviewer and attached files |
| GET | `/api/v1/crop-cycles/{cycle_id}/production-records` | Anyone with access to the farm | Same filters, limited to one cycle |
| PATCH | `/api/v1/crop-cycles/{cycle_id}/status` | ADMIN, AGRONOMIST | PLANNED->ACTIVE|CANCELLED, ACTIVE->HARVESTING|COMPLETED|CANCELLED, HARVESTING->ACTIVE|COMPLETED|CANCELLED |

## 1. Crop catalogue (all roles read; OWNER manages)

### List crops

`GET /api/v1/crops?category=CEREAL`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** The seven starter crops are seeded. Filters: status, category, q; sort_by crop_name|crop_category|created_at.

**Response 200**
```json
{
  "success": true,
  "message": "Crops retrieved",
  "data": [
    {
      "crop_id": 4,
      "crop_name": "Maize",
      "scientific_name": "Zea mays",
      "crop_category": "CEREAL",
      "default_yield_unit": "KG",
      "crop_image": null,
      "status": "ACTIVE",
      "varieties_count": 0,
      "stages_count": 6
    },
    {
      "crop_id": 6,
      "crop_name": "Rice",
      "scientific_name": "Oryza sativa",
      "crop_category": "CEREAL",
      "default_yield_unit": "KG",
      "crop_image": null,
      "status": "ACTIVE",
      "varieties_count": 0,
      "stages_count": 7
    }
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 2,
    "total_pages": 1
  }
}
```

### Get crop

`GET /api/v1/crops/1`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** Crop with its varieties and ordered growth stages.

**Response 200**
```json
{
  "success": true,
  "message": "Crop retrieved",
  "data": {
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "scientific_name": "Solanum lycopersicum",
    "crop_category": "VEGETABLE",
    "description": null,
    "crop_image": null,
    "default_yield_unit": "KG",
    "status": "ACTIVE",
    "created_at": "2026-12-22T21:19:20",
    "varieties": [],
    "growth_stages": [
      {
        "stage_id": 1,
        "stage_name": "Nursery & Germination",
        "stage_order": 1,
        "minimum_days": null,
        "maximum_days": null
      },
      {
        "stage_id": 2,
        "stage_name": "Transplanting & Establishment",
        "stage_order": 2,
        "minimum_days": null,
        "maximum_days": null
      },
      "..."
    ]
  }
}
```

### List growth stages of a crop

`GET /api/v1/crops/1/growth-stages`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** `minimum_days` / `maximum_days` = typical days after planting during which the stage occurs (NULL until configured).

**Response 200**
```json
{
  "success": true,
  "message": "Growth stages retrieved",
  "data": [
    {
      "stage_id": 1,
      "crop_id": 1,
      "stage_name": "Nursery & Germination",
      "stage_order": 1,
      "minimum_days": null,
      "maximum_days": null,
      "description": "Seed sown and seedlings raised in nursery.",
      "key_agronomic_requirements": "Fine seedbed, clean media, consistent moisture, protection from pests."
    },
    {
      "stage_id": 2,
      "crop_id": 1,
      "stage_name": "Transplanting & Establishment",
      "stage_order": 2,
      "minimum_days": null,
      "maximum_days": null,
      "description": "Seedlings moved to the field and establish roots.",
      "key_agronomic_requirements": "Hardened seedlings, adequate moisture at transplanting, weed-free field."
    },
    "..."
  ]
}
```

### Create crop

`POST /api/v1/crops`

**Who:** OWNER  
**Purpose:** Adding a crop needs no database change: add varieties and growth stages afterwards.

**Request body**
```json
{
  "crop_name": "Sorghum",
  "scientific_name": "Sorghum bicolor",
  "crop_category": "CEREAL",
  "default_yield_unit": "KG"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Crop created successfully",
  "data": {
    "crop_id": 8,
    "crop_name": "Sorghum",
    "scientific_name": "Sorghum bicolor",
    "crop_category": "CEREAL",
    "description": null,
    "crop_image": null,
    "default_yield_unit": "KG",
    "status": "ACTIVE",
    "created_at": "2026-12-23T00:19:24"
  }
}
```

### Create variety

`POST /api/v1/crops/{new_crop_id}/varieties`

**Who:** OWNER  
**Purpose:** Variety with its maturity period (used to suggest the expected harvest date).

**Request body**
```json
{
  "variety_name": "Gadam",
  "maturity_period_days": 100,
  "description": "Early maturing"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Variety created successfully",
  "data": {
    "variety_id": 1,
    "crop_id": 8,
    "variety_name": "Gadam",
    "description": "Early maturing",
    "maturity_period_days": 100,
    "status": "ACTIVE"
  }
}
```

### Create growth stage

`POST /api/v1/crops/{new_crop_id}/growth-stages`

**Who:** OWNER  
**Purpose:** Stage order and name are unique per crop.

**Request body**
```json
{
  "stage_name": "Emergence",
  "stage_order": 1,
  "minimum_days": 0,
  "maximum_days": 10,
  "key_agronomic_requirements": "Even moisture and a firm seedbed"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Growth stage created successfully",
  "data": {
    "stage_id": 44,
    "crop_id": 8,
    "stage_name": "Emergence",
    "stage_order": 1,
    "minimum_days": 0,
    "maximum_days": 10,
    "description": null,
    "key_agronomic_requirements": "Even moisture and a firm seedbed"
  }
}
```

## 2. Production cycles

### Create production cycle

`POST /api/v1/crop-cycles`

**Who:** ADMIN, AGRONOMIST of the farm (OWNER is read-only)  
**Purpose:** One crop on one block for one season. Status is ACTIVE when the planting date has passed, otherwise PLANNED. The expected harvest date defaults to planting date + variety maturity days; planting and expected-harvest calendar events are created automatically. The sum of open cycles on a block cannot exceed the block's acreage.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "block_id": "{{block_id}}",
  "crop_id": 1,
  "variety_id": "{{variety_id}}",
  "planting_date": "2026-11-22",
  "planted_area": 10,
  "expected_yield": 25000,
  "expected_yield_unit": "KG",
  "seed_quantity": 0.5,
  "seed_unit": "KG"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Production cycle created successfully",
  "data": {
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Nov 2026",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "crop_id": 1,
    "variety_id": 2,
    "season_id": null,
    "weather_location_id": "eac42113-1d62-4538-a69c-97f179a2a312",
    "planting_date": "2026-11-22",
    "expected_harvest_date": "2027-03-12",
    "actual_harvest_end_date": null,
    "planted_area": 10.0,
    "seed_quantity": 0.5,
    "seed_unit": "KG",
    "expected_yield": 25000.0,
    "expected_yield_unit": "KG",
    "cycle_status": "ACTIVE",
    "notes": null,
    "created_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "created_at": "2026-12-23T00:19:24",
    "updated_at": "2026-12-23T00:19:24",
    "deleted_at": null,
    "crop_name": "Tomatoes",
    "block_name": "North Field",
    "block_acreage": 40.0,
    "farm_name": "Kinangop Highlands Farm",
    "variety_name": "Anna F1"
  }
}
```

### List cycles

`GET /api/v1/crop-cycles?farm_id={farm_id}&status=ACTIVE`

**Who:** OWNER, ADMIN, AGRONOMIST (scoped)  
**Purpose:** Filters: farm_id, block_id, crop_id, status, season_id, planting_from, planting_to, q. Shows days since planting, harvested kg and current stage. Newest planting first.

**Response 200**
```json
{
  "success": true,
  "message": "Production cycles retrieved",
  "data": [
    {
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "cycle_name": "Tomatoes - North Field - Nov 2026",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "farm_name": "Kinangop Highlands Farm",
      "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
      "block_name": "North Field",
      "crop_id": 1,
      "crop_name": "Tomatoes",
      "variety_id": 2,
      "variety_name": "Anna F1",
      "season_id": null,
      "planting_date": "2026-11-22",
      "expected_harvest_date": "2027-03-12",
      "actual_harvest_end_date": null,
      "planted_area": 10.0,
      "expected_yield": 25000.0,
      "expected_yield_unit": "KG",
      "cycle_status": "ACTIVE",
      "days_since_planting": 31,
      "harvested_kg": 0.0,
      "current_stage": null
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

### Get cycle

`GET /api/v1/crop-cycles/{cycle_id}`

**Who:** Anyone with access to the farm  
**Purpose:** Cycle with a live summary: records by status, harvest to date, direct cost to date (approved records only), current stage.

**Response 200**
```json
{
  "success": true,
  "message": "Production cycle retrieved",
  "data": {
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Nov 2026",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "crop_id": 1,
    "variety_id": 2,
    "season_id": null,
    "weather_location_id": "eac42113-1d62-4538-a69c-97f179a2a312",
    "planting_date": "2026-11-22",
    "expected_harvest_date": "2027-03-12",
    "actual_harvest_end_date": null,
    "planted_area": 10.0,
    "seed_quantity": 0.5,
    "seed_unit": "KG",
    "expected_yield": 25000.0,
    "expected_yield_unit": "KG",
    "cycle_status": "ACTIVE",
    "notes": null,
    "created_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "created_at": "2026-12-23T00:19:24",
    "updated_at": "2026-12-23T00:19:24",
    "deleted_at": null,
    "crop_name": "Tomatoes",
    "block_name": "North Field",
    "block_acreage": 40.0,
    "farm_name": "Kinangop Highlands Farm",
    "variety_name": "Anna F1",
    "summary": {
      "production_records_by_status": {},
      "harvest_sessions": 0,
      "harvested_kg": 0,
      "first_harvest": null,
      "last_harvest": null,
      "direct_cost_to_date": 0,
      "current_stage": null,
      "days_since_planting": 31,
      "expected_yield": 25000.0,
      "expected_yield_unit": "KG"
    }
  }
}
```

### Update cycle

`PUT /api/v1/crop-cycles/{cycle_id}`

**Who:** ADMIN, AGRONOMIST  
**Purpose:** Farm, block and crop cannot change. Completed/cancelled cycles are locked.

**Request body**
```json
{
  "cycle_name": "Tomatoes - North Field - Long rains",
  "expected_yield": 27000
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Production cycle updated",
  "data": {
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "crop_id": 1,
    "variety_id": 2,
    "season_id": null,
    "weather_location_id": "eac42113-1d62-4538-a69c-97f179a2a312",
    "planting_date": "2026-11-22",
    "expected_harvest_date": "2027-03-12",
    "actual_harvest_end_date": null,
    "planted_area": 10.0,
    "seed_quantity": 0.5,
    "seed_unit": "KG",
    "expected_yield": 27000.0,
    "expected_yield_unit": "KG",
    "cycle_status": "ACTIVE",
    "notes": null,
    "created_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "created_at": "2026-12-23T00:19:24",
    "updated_at": "2026-12-23T00:19:24",
    "deleted_at": null,
    "crop_name": "Tomatoes",
    "block_name": "North Field",
    "block_acreage": 40.0,
    "farm_name": "Kinangop Highlands Farm",
    "variety_name": "Anna F1"
  }
}
```

### Cycle growth stages

`GET /api/v1/crop-cycles/{cycle_id}/growth-stages`

**Who:** Anyone with access to the farm  
**Purpose:** The crop's stages with `logged`, `is_current` (latest logged stage) and `expected_now` (days since planting inside the configured range).

**Response 200**
```json
{
  "success": true,
  "message": "Cycle growth stages retrieved",
  "data": {
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "days_since_planting": 31,
    "stages": [
      {
        "stage_id": 1,
        "stage_name": "Nursery & Germination",
        "stage_order": 1,
        "minimum_days": null,
        "maximum_days": null,
        "description": "Seed sown and seedlings raised in nursery.",
        "key_agronomic_requirements": "Fine seedbed, clean media, consistent moisture, protection from pests.",
        "last_observed": null,
        "observations": 0,
        "logged": false,
        "is_current": false,
        "expected_now": false
      },
      {
        "stage_id": 2,
        "stage_name": "Transplanting & Establishment",
        "stage_order": 2,
        "minimum_days": null,
        "maximum_days": null,
        "description": "Seedlings moved to the field and establish roots.",
        "key_agronomic_requirements": "Hardened seedlings, adequate moisture at transplanting, weed-free field.",
        "last_observed": null,
        "observations": 0,
        "logged": false,
        "is_current": false,
        "expected_now": false
      },
      "..."
    ]
  }
}
```

### Record growth stage

`POST /api/v1/crop-cycles/{cycle_id}/stage-logs`

**Who:** AGRONOMIST  
**Purpose:** The stage actually observed in the field. Cycle must be ACTIVE or HARVESTING; date cannot be in the future or before planting.

**Request body**
```json
{
  "stage_id": "{{stage_flower}}",
  "observation_date": "2026-12-19",
  "observations": "First flower clusters open on about 30% of plants"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Growth stage recorded",
  "data": {
    "log_id": "3506c16b-ca56-4514-8567-ab492b0d9c1b",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "stage_id": 4,
    "stage_name": "Flowering",
    "stage_order": 4,
    "observation_date": "2026-12-19",
    "observations": "First flower clusters open on about 30% of plants",
    "photograph": null,
    "observed_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "observed_by_name": "Agnes Agronomist",
    "created_at": "2026-12-23T00:19:24"
  }
}
```

### List stage logs

`GET /api/v1/crop-cycles/{cycle_id}/stage-logs`

**Who:** Anyone with access to the farm  
**Purpose:** Newest first.

**Response 200**
```json
{
  "success": true,
  "message": "Stage logs retrieved",
  "data": [
    {
      "log_id": "3506c16b-ca56-4514-8567-ab492b0d9c1b",
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "stage_id": 4,
      "stage_name": "Flowering",
      "stage_order": 4,
      "observation_date": "2026-12-19",
      "observations": "First flower clusters open on about 30% of plants",
      "photograph": null,
      "observed_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
      "observed_by_name": "Agnes Agronomist",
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

### Record field observation

`POST /api/v1/crop-cycles/{cycle_id}/observations`

**Who:** ADMIN, AGRONOMIST  
**Purpose:** Free-form observation. (Structured pest and disease scouting arrives in Batch 4.)

**Request body**
```json
{
  "observation_date": "2026-12-21",
  "observation_type": "PEST",
  "observation_description": "Leaf mining noticed on lower leaves",
  "severity": "LOW",
  "affected_area": 0.5,
  "recommendation": "Scout again in 3 days"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Observation recorded",
  "data": {
    "observation_id": "63291567-773c-4d4c-9614-768dbf16a9f2",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "observation_date": "2026-12-21",
    "growth_stage_id": null,
    "observation_type": "PEST",
    "observation_description": "Leaf mining noticed on lower leaves",
    "severity": "LOW",
    "affected_area": 0.5,
    "photograph": null,
    "recommendation": "Scout again in 3 days",
    "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "created_at": "2026-12-23T00:19:24",
    "deleted_at": null
  }
}
```

### List observations

`GET /api/v1/crop-cycles/{cycle_id}/observations?type=PEST`

**Who:** Anyone with access to the farm  
**Purpose:** Filters: type, severity.

**Response 200**
```json
{
  "success": true,
  "message": "Observations retrieved",
  "data": [
    {
      "observation_id": "63291567-773c-4d4c-9614-768dbf16a9f2",
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
      "observation_date": "2026-12-21",
      "growth_stage_id": null,
      "stage_name": null,
      "observation_type": "PEST",
      "observation_description": "Leaf mining noticed on lower leaves",
      "severity": "LOW",
      "affected_area": 0.5,
      "photograph": null,
      "recommendation": "Scout again in 3 days",
      "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
      "recorded_by_name": "Agnes Agronomist",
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

## 3. Production records and approval workflow

### List activity types

`GET /api/v1/activity-types`

**Who:** OWNER, ADMIN, AGRONOMIST  
**Purpose:** Codes accepted in `activity_type`.

**Response 200**
```json
{
  "success": true,
  "message": "Activity types retrieved",
  "data": [
    {
      "activity_type_id": 3,
      "activity_code": "HARROWING",
      "activity_name": "Harrowing",
      "activity_group": "LAND_PREPARATION"
    },
    {
      "activity_type_id": 1,
      "activity_code": "LAND_PREPARATION",
      "activity_name": "Land preparation",
      "activity_group": "LAND_PREPARATION"
    },
    "..."
  ]
}
```

### Create production record (draft)

`POST /api/v1/production-records`

**Who:** AGRONOMIST  
**Purpose:** Saved as DRAFT. Add `"submit": true` to send it straight for approval. Land preparation and irrigation costs roll up into their own cost categories.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "activity_type": "LAND_PREPARATION",
  "activity_date": "2026-11-17",
  "activity_description": "Ploughing and harrowing 10 acres",
  "labour_used": 6,
  "labour_cost": 4500,
  "equipment_cost": 12000,
  "remarks": "Hired tractor"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Production record saved as draft",
  "data": {
    "record_id": "becb8caa-8607-4b68-ba55-0dbd7fa0c0fa",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "activity_type_id": 1,
    "activity_type": "LAND_PREPARATION",
    "activity_name": "Land preparation",
    "activity_date": "2026-11-17",
    "activity_description": "Ploughing and harrowing 10 acres",
    "labour_used": 6.0,
    "labour_cost": 4500.0,
    "equipment_cost": 12000.0,
    "other_cost": 0.0,
    "activity_cost_total": 16500.0,
    "inputs_cost": 0.0,
    "approval_status": "DRAFT",
    "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "recorded_by_name": "Agnes Agronomist",
    "reviewed_by": null,
    "reviewed_by_name": null,
    "reviewed_at": null,
    "review_comment": null,
    "remarks": "Hired tractor",
    "created_at": "2026-12-23T00:19:24",
    "updated_at": "2026-12-23T00:19:24",
    "inputs": [],
    "total_cost": 16500.0,
    "costs_counted": false,
    "files": []
  }
}
```

### Update draft record

`PUT /api/v1/production-records/{record_id}`

**Who:** Author (own DRAFT/REJECTED); ADMIN (draft, submitted, and cost fields of approved)  
**Purpose:** An approved record's inputs are locked because stock was already issued.

**Request body**
```json
{
  "labour_cost": 5000
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Production record updated",
  "data": {
    "record_id": "becb8caa-8607-4b68-ba55-0dbd7fa0c0fa",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "activity_type_id": 1,
    "activity_type": "LAND_PREPARATION",
    "activity_name": "Land preparation",
    "activity_date": "2026-11-17",
    "activity_description": "Ploughing and harrowing 10 acres",
    "labour_used": 6.0,
    "labour_cost": 5000.0,
    "equipment_cost": 12000.0,
    "other_cost": 0.0,
    "activity_cost_total": 17000.0,
    "inputs_cost": 0.0,
    "approval_status": "DRAFT",
    "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "recorded_by_name": "Agnes Agronomist",
    "reviewed_by": null,
    "reviewed_by_name": null,
    "reviewed_at": null,
    "review_comment": null,
    "remarks": "Hired tractor",
    "created_at": "2026-12-23T00:19:24",
    "updated_at": "2026-12-23T00:19:24",
    "inputs": [],
    "total_cost": 17000.0,
    "costs_counted": false,
    "files": []
  }
}
```

### Submit for approval

`POST /api/v1/production-records/{record_id}/submit`

**Who:** Author  
**Purpose:** DRAFT or REJECTED -> SUBMITTED. Farm admins receive an in-app notification.

**Response 200**
```json
{
  "success": true,
  "message": "Production record submitted for approval",
  "data": {
    "record_id": "becb8caa-8607-4b68-ba55-0dbd7fa0c0fa",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "activity_type_id": 1,
    "activity_type": "LAND_PREPARATION",
    "activity_name": "Land preparation",
    "activity_date": "2026-11-17",
    "activity_description": "Ploughing and harrowing 10 acres",
    "labour_used": 6.0,
    "labour_cost": 5000.0,
    "equipment_cost": 12000.0,
    "other_cost": 0.0,
    "activity_cost_total": 17000.0,
    "inputs_cost": 0.0,
    "approval_status": "SUBMITTED",
    "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "recorded_by_name": "Agnes Agronomist",
    "reviewed_by": null,
    "reviewed_by_name": null,
    "reviewed_at": null,
    "review_comment": null,
    "remarks": "Hired tractor",
    "created_at": "2026-12-23T00:19:24",
    "updated_at": "2026-12-23T00:19:24",
    "inputs": [],
    "total_cost": 17000.0,
    "costs_counted": false,
    "files": []
  }
}
```

### Approve record

`POST /api/v1/production-records/{record_id}/approve`

**Who:** ADMIN (cannot approve a record they recorded)  
**Purpose:** SUBMITTED -> APPROVED. Only now do the record's costs count towards the cycle. Inputs are issued from stock in the same database transaction.

**Request body**
```json
{
  "comment": "Verified against the tractor invoice"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Production record approved",
  "data": {
    "record_id": "becb8caa-8607-4b68-ba55-0dbd7fa0c0fa",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "activity_type_id": 1,
    "activity_type": "LAND_PREPARATION",
    "activity_name": "Land preparation",
    "activity_date": "2026-11-17",
    "activity_description": "Ploughing and harrowing 10 acres",
    "labour_used": 6.0,
    "labour_cost": 5000.0,
    "equipment_cost": 12000.0,
    "other_cost": 0.0,
    "activity_cost_total": 17000.0,
    "inputs_cost": 0.0,
    "approval_status": "APPROVED",
    "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "recorded_by_name": "Agnes Agronomist",
    "reviewed_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "reviewed_by_name": "Adam K. Admin",
    "reviewed_at": "2026-12-23T00:19:24",
    "review_comment": "Verified against the tractor invoice",
    "remarks": "Hired tractor",
    "created_at": "2026-12-23T00:19:24",
    "updated_at": "2026-12-23T00:19:24",
    "inputs": [],
    "total_cost": 17000.0,
    "costs_counted": true,
    "files": []
  }
}
```

### Create record that rejects

`POST /api/v1/production-records`

**Who:** AGRONOMIST  
**Purpose:** Created directly as SUBMITTED.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "activity_type": "WEEDING",
  "activity_date": "2026-12-12",
  "labour_cost": 2000,
  "submit": true
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Production record submitted for approval",
  "data": {
    "record_id": "8bd85193-88a0-45f1-a601-a31f90c97962",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "activity_type_id": 9,
    "activity_type": "WEEDING",
    "activity_name": "Weeding",
    "activity_date": "2026-12-12",
    "activity_description": null,
    "labour_used": null,
    "labour_cost": 2000.0,
    "equipment_cost": 0.0,
    "other_cost": 0.0,
    "activity_cost_total": 2000.0,
    "inputs_cost": 0.0,
    "approval_status": "SUBMITTED",
    "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "recorded_by_name": "Agnes Agronomist",
    "reviewed_by": null,
    "reviewed_by_name": null,
    "reviewed_at": null,
    "review_comment": null,
    "remarks": null,
    "created_at": "2026-12-23T00:19:24",
    "updated_at": "2026-12-23T00:19:24",
    "inputs": [],
    "total_cost": 2000.0,
    "costs_counted": false,
    "files": []
  }
}
```

### Reject record

`POST /api/v1/production-records/{record2_id}/reject`

**Who:** ADMIN  
**Purpose:** A reason is mandatory; the author is notified and can edit and resubmit.

**Request body**
```json
{
  "reason": "Wrong date - weeding was done on the 12th"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Production record rejected",
  "data": {
    "record_id": "8bd85193-88a0-45f1-a601-a31f90c97962",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "activity_type_id": 9,
    "activity_type": "WEEDING",
    "activity_name": "Weeding",
    "activity_date": "2026-12-12",
    "activity_description": null,
    "labour_used": null,
    "labour_cost": 2000.0,
    "equipment_cost": 0.0,
    "other_cost": 0.0,
    "activity_cost_total": 2000.0,
    "inputs_cost": 0.0,
    "approval_status": "REJECTED",
    "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "recorded_by_name": "Agnes Agronomist",
    "reviewed_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "reviewed_by_name": "Adam K. Admin",
    "reviewed_at": "2026-12-23T00:19:24",
    "review_comment": "Wrong date - weeding was done on the 12th",
    "remarks": null,
    "created_at": "2026-12-23T00:19:24",
    "updated_at": "2026-12-23T00:19:24",
    "inputs": [],
    "total_cost": 2000.0,
    "costs_counted": false,
    "files": []
  }
}
```

### Delete rejected record

`DELETE /api/v1/production-records/{record2_id}`

**Who:** Author (DRAFT/REJECTED); ADMIN (any status)  
**Purpose:** Soft delete. Deleting an APPROVED record (ADMIN) returns its inputs to stock automatically.

**Response 200**
```json
{
  "success": true,
  "message": "Production record deleted",
  "data": null
}
```

### List production records

`GET /api/v1/production-records?farm_id={farm_id}&status=APPROVED`

**Who:** OWNER, ADMIN, AGRONOMIST (scoped)  
**Purpose:** Filters: farm_id, cycle_id, block_id, crop_id, activity_type, status, recorded_by, date_from, date_to, q. `meta.summary` gives approved activity cost and records awaiting approval. Newest activity first.

**Response 200**
```json
{
  "success": true,
  "message": "Production records retrieved",
  "data": [
    {
      "record_id": "becb8caa-8607-4b68-ba55-0dbd7fa0c0fa",
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "cycle_name": "Tomatoes - North Field - Long rains",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "crop_name": "Tomatoes",
      "block_name": "North Field",
      "activity_type": "LAND_PREPARATION",
      "activity_name": "Land preparation",
      "activity_date": "2026-11-17",
      "activity_cost_total": 17000.0,
      "inputs_cost": 0.0,
      "approval_status": "APPROVED",
      "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
      "recorded_by_name": "Agnes Agronomist",
      "reviewed_by": "a680db8b-2864-40d1-b076-daed4295d515",
      "reviewed_at": "2026-12-23T00:19:24",
      "created_at": "2026-12-23T00:19:24"
    }
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 1,
    "total_pages": 1,
    "summary": {
      "approved_activity_cost": 17000.0,
      "awaiting_approval": 0
    }
  }
}
```

### Get production record

`GET /api/v1/production-records/{record_id}`

**Who:** Anyone with access to the farm  
**Purpose:** Record with inputs, costs, reviewer and attached files.

**Response 200**
```json
{
  "success": true,
  "message": "Production record retrieved",
  "data": {
    "record_id": "becb8caa-8607-4b68-ba55-0dbd7fa0c0fa",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "activity_type_id": 1,
    "activity_type": "LAND_PREPARATION",
    "activity_name": "Land preparation",
    "activity_date": "2026-11-17",
    "activity_description": "Ploughing and harrowing 10 acres",
    "labour_used": 6.0,
    "labour_cost": 5000.0,
    "equipment_cost": 12000.0,
    "other_cost": 0.0,
    "activity_cost_total": 17000.0,
    "inputs_cost": 0.0,
    "approval_status": "APPROVED",
    "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "recorded_by_name": "Agnes Agronomist",
    "reviewed_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "reviewed_by_name": "Adam K. Admin",
    "reviewed_at": "2026-12-23T00:19:24",
    "review_comment": "Verified against the tractor invoice",
    "remarks": "Hired tractor",
    "created_at": "2026-12-23T00:19:24",
    "updated_at": "2026-12-23T00:19:24",
    "inputs": [],
    "total_cost": 17000.0,
    "costs_counted": true,
    "files": []
  }
}
```

### Cycle production records

`GET /api/v1/crop-cycles/{cycle_id}/production-records`

**Who:** Anyone with access to the farm  
**Purpose:** Same filters, limited to one cycle.

**Response 200**
```json
{
  "success": true,
  "message": "Production records retrieved",
  "data": [
    {
      "record_id": "becb8caa-8607-4b68-ba55-0dbd7fa0c0fa",
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "cycle_name": "Tomatoes - North Field - Long rains",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "crop_name": "Tomatoes",
      "block_name": "North Field",
      "activity_type": "LAND_PREPARATION",
      "activity_name": "Land preparation",
      "activity_date": "2026-11-17",
      "activity_cost_total": 17000.0,
      "inputs_cost": 0.0,
      "approval_status": "APPROVED",
      "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
      "recorded_by_name": "Agnes Agronomist",
      "reviewed_by": "a680db8b-2864-40d1-b076-daed4295d515",
      "reviewed_at": "2026-12-23T00:19:24",
      "created_at": "2026-12-23T00:19:24"
    }
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 1,
    "total_pages": 1,
    "summary": {
      "approved_activity_cost": 17000.0,
      "awaiting_approval": 0
    }
  }
}
```

### Record with inventory inputs

`POST /api/v1/production-records`

**Who:** AGRONOMIST  
**Purpose:** Inputs name inventory items on the farm. Nothing is issued until approval (the response warns if stock is short). *Inventory items are managed through the inventory API in Batch 3; here one was pre-loaded with 200 kg at KES 85.*

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "activity_type": "FERTILIZER_APPLICATION",
  "activity_date": "2026-12-07",
  "activity_description": "Top dressing with CAN",
  "labour_used": 3,
  "labour_cost": 1500,
  "inputs": [
    {
      "inventory_item_id": "{{item_id}}",
      "quantity_used": 40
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
    "record_id": "d73d95c6-bca3-4fee-9fb2-b80b733c3742",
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
    "activity_date": "2026-12-07",
    "activity_description": "Top dressing with CAN",
    "labour_used": 3.0,
    "labour_cost": 1500.0,
    "equipment_cost": 0.0,
    "other_cost": 0.0,
    "activity_cost_total": 1500.0,
    "inputs_cost": 0.0,
    "approval_status": "SUBMITTED",
    "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "recorded_by_name": "Agnes Agronomist",
    "reviewed_by": null,
    "reviewed_by_name": null,
    "reviewed_at": null,
    "review_comment": null,
    "remarks": null,
    "created_at": "2026-12-23T00:19:24",
    "updated_at": "2026-12-23T00:19:24",
    "inputs": [
      {
        "id": 1,
        "inventory_item_id": "d8ec43bd-cd77-4aa0-bfe2-b60e98dd1138",
        "item_name": "CAN fertilizer",
        "brand_name": "Yara",
        "unit": "KG",
        "quantity_used": 40.0,
        "unit_cost": null,
        "total_cost": null,
        "inventory_transaction_id": null
      }
    ],
    "total_cost": 1500.0,
    "costs_counted": false,
    "files": []
  }
}
```

### Approve record with inputs

`POST /api/v1/production-records/{record3_id}/approve`

**Who:** ADMIN  
**Purpose:** Issues 40 kg at the weighted-average cost (KES 85) = KES 3,400 input cost, linked to the cycle and the record. If stock were short the whole approval would fail with 422 and nothing would change.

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
    "record_id": "d73d95c6-bca3-4fee-9fb2-b80b733c3742",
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
    "activity_date": "2026-12-07",
    "activity_description": "Top dressing with CAN",
    "labour_used": 3.0,
    "labour_cost": 1500.0,
    "equipment_cost": 0.0,
    "other_cost": 0.0,
    "activity_cost_total": 1500.0,
    "inputs_cost": 3400.0,
    "approval_status": "APPROVED",
    "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "recorded_by_name": "Agnes Agronomist",
    "reviewed_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "reviewed_by_name": "Adam K. Admin",
    "reviewed_at": "2026-12-23T00:19:24",
    "review_comment": null,
    "remarks": null,
    "created_at": "2026-12-23T00:19:24",
    "updated_at": "2026-12-23T00:19:24",
    "inputs": [
      {
        "id": 1,
        "inventory_item_id": "d8ec43bd-cd77-4aa0-bfe2-b60e98dd1138",
        "item_name": "CAN fertilizer",
        "brand_name": "Yara",
        "unit": "KG",
        "quantity_used": 40.0,
        "unit_cost": 85.0,
        "total_cost": 3400.0,
        "inventory_transaction_id": "c393e537-e608-4851-a353-fd9327e58de0"
      }
    ],
    "total_cost": 4900.0,
    "costs_counted": true,
    "files": []
  }
}
```

### Delete approved record (reverses stock)

`DELETE /api/v1/production-records/{record3_id}`

**Who:** ADMIN  
**Purpose:** Soft delete; the 40 kg go back to stock through a linked RETURN transaction and the costs leave the cycle.

**Response 200**
```json
{
  "success": true,
  "message": "Production record deleted and its inputs were returned to stock",
  "data": null
}
```

### Change cycle status

`PATCH /api/v1/crop-cycles/{cycle_id}/status`

**Who:** ADMIN, AGRONOMIST  
**Purpose:** PLANNED->ACTIVE|CANCELLED, ACTIVE->HARVESTING|COMPLETED|CANCELLED, HARVESTING->ACTIVE|COMPLETED|CANCELLED. Completing requires every submitted record to be reviewed; cancelling requires a `reason`.

**Request body**
```json
{
  "status": "HARVESTING"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Cycle status set to HARVESTING",
  "data": {
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "crop_id": 1,
    "variety_id": 2,
    "season_id": null,
    "weather_location_id": "eac42113-1d62-4538-a69c-97f179a2a312",
    "planting_date": "2026-11-22",
    "expected_harvest_date": "2027-03-12",
    "actual_harvest_end_date": null,
    "planted_area": 10.0,
    "seed_quantity": 0.5,
    "seed_unit": "KG",
    "expected_yield": 27000.0,
    "expected_yield_unit": "KG",
    "cycle_status": "HARVESTING",
    "notes": null,
    "created_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "created_at": "2026-12-23T00:19:24",
    "updated_at": "2026-12-23T00:19:24",
    "deleted_at": null,
    "crop_name": "Tomatoes",
    "block_name": "North Field",
    "block_acreage": 40.0,
    "farm_name": "Kinangop Highlands Farm",
    "variety_name": "Anna F1"
  }
}
```

## 4. Access-control and validation checks (these must be refused)

### Owner tries to create a cycle

`POST /api/v1/crop-cycles`

**Who:** OWNER (403)  
**Purpose:** The owner has read-only oversight of operations.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "block_id": "{{block_id}}",
  "crop_id": 1,
  "planting_date": "2026-12-21",
  "planted_area": 1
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

### Admin tries to create a record

`POST /api/v1/production-records`

**Who:** ADMIN (403)  
**Purpose:** Admins review and approve; agronomists record.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "activity_type": "WEEDING",
  "activity_date": "2026-12-21"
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

### Agronomist tries to approve

`POST /api/v1/production-records/{record_id}/approve`

**Who:** AGRONOMIST (403)  
**Purpose:** Approval is an ADMIN permission.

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

### Approve an already approved record

`POST /api/v1/production-records/{record_id}/approve`

**Who:** ADMIN (409)  
**Purpose:** A record can only be approved once (no double stock posting).

**Request body**
```json
{}
```

**Response 409**
```json
{
  "success": false,
  "message": "Only submitted records can be approved (this one is APPROVED)",
  "errors": []
}
```

### Future-dated activity

`POST /api/v1/production-records`

**Who:** AGRONOMIST (422)  
**Purpose:** Activities cannot be dated in the future.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "activity_type": "WEEDING",
  "activity_date": "2026-12-24"
}
```

**Response 422**
```json
{
  "success": false,
  "message": "Validation failed",
  "errors": [
    {
      "field": "activity_date",
      "message": "Cannot be in the future"
    }
  ]
}
```

### Unknown activity type

`POST /api/v1/production-records`

**Who:** AGRONOMIST (422)  
**Purpose:** See GET /activity-types.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "activity_type": "DANCING",
  "activity_date": "2026-12-21"
}
```

**Response 422**
```json
{
  "success": false,
  "message": "Validation failed",
  "errors": [
    {
      "field": "activity_type",
      "message": "Unknown activity type. See GET /activity-types"
    }
  ]
}
```

### Area exceeds the block

`POST /api/v1/crop-cycles`

**Who:** AGRONOMIST (422)  
**Purpose:** Open cycles already use 10 of the block's 40 acres, so 30 remain.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "block_id": "{{block_id}}",
  "crop_id": 5,
  "planting_date": "2026-12-21",
  "planted_area": 35
}
```

**Response 422**
```json
{
  "success": false,
  "message": "Validation failed",
  "errors": [
    {
      "field": "planted_area",
      "message": "Block North Field has 40.00 acres and open cycles already use 10.00; only 30.00 remain"
    }
  ]
}
```


## 5. File uploads (photos and documents)

Photos of crop conditions, stage logs, field observations and production-record attachments (PDF delivery notes) use one endpoint family. Files are validated by content signature (not just extension), renamed to unique server-side names and stored in `UPLOAD_FOLDER`; only the path and metadata are kept in MySQL. Maximum size `MAX_UPLOAD_MB` (default 5 MB), at most 10 files per record.

### Upload a file
`POST /api/v1/files` (multipart/form-data)

| Field | Value |
|---|---|
| `entity_type` | `CROP_STAGE_LOG`, `FIELD_OBSERVATION`, `PRODUCTION_RECORD` or `CROP` (Batches 3-4 add `HARVEST`, `EXPENSE_RECEIPT`, `SCOUTING`) |
| `entity_id` | id of the record the file belongs to |
| `file` | the image (jpg, png, webp) - or a PDF for production records |

```bash
curl -X POST http://127.0.0.1:5000/api/v1/files -H "Authorization: Bearer $AGRO_TOKEN" \
     -F entity_type=CROP_STAGE_LOG -F entity_id=<log_id> -F file=@leaf.jpg
```
Response `201`: `{"success": true, "message": "File uploaded", "data": {"file_id": "...", "entity_type": "CROP_STAGE_LOG", "entity_id": "...", "original_name": "leaf.jpg", "mime_type": "image/jpeg", "size_bytes": 48211, "url": "/api/v1/files/<file_id>"}}`

Who may attach: stage logs - AGRONOMIST; field observations - ADMIN, AGRONOMIST; production records - the author while the record is DRAFT/REJECTED, or ADMIN; crop images - OWNER. The first image also becomes the record's `photograph`.

| Method | URL | Purpose |
|---|---|---|
| GET | `/api/v1/files?entity_type=&entity_id=` | list files of a record |
| GET | `/api/v1/files/{file_id}` | download (any user with access to the farm; sent with a locked-down Content-Security-Policy) |
| DELETE | `/api/v1/files/{file_id}` | uploader, or farm OWNER/ADMIN (soft delete) |

Errors: 422 wrong type / content does not match the extension / too large / more than 10 files; 403 not allowed; 404 record not found.
