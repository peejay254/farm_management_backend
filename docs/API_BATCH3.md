# API reference - Batch 3 (inventory, harvests and sales, expenses, revenue, financial reporting)

Inventory with an immutable stock ledger, harvests and sales, expenses, revenue and financial summaries.

Base URL: `/api/v1`. Send `Authorization: Bearer <access_token>` on every endpoint except those marked Public. Every response uses the envelope `{"success", "message", "data"[, "meta"]}` or, on failure, `{"success": false, "message", "errors": []}`.

Status codes: 200 OK - 201 created - 400 invalid request - 401 not authenticated - 403 not permitted - 404 not found - 409 conflict (duplicate, wrong state) - 422 validation / business rule - 429 rate limited - 500 server error.

All examples below are **real responses** captured from the running API.

List endpoints accept `page`, `per_page` (max 100), `sort_by`, `sort_dir` and return `meta: {page, per_page, total, total_pages}`.

## Endpoint summary

| Method | URL | Who | Purpose |
|---|---|---|---|
| GET | `/api/v1/inventory/categories` | OWNER, ADMIN | Each category maps to the expense category recognised when its stock is used |
| POST | `/api/v1/inventory/suppliers` | ADMIN | Suppliers are kept per farm |
| GET | `/api/v1/inventory/suppliers` | OWNER, ADMIN | Filters: farm_id, status, q |
| POST | `/api/v1/inventory/items` | ADMIN | Optional opening_quantity + opening_unit_cost create an opening-balance STOCK_IN in the same transaction |
| GET | `/api/v1/inventory/items` | OWNER, ADMIN | Filters: farm_id, category_id, status, low_stock=true, expiring_days, q; sort_by item_name|current_quantity|stock_value|expiry_date|category_name |
| PUT | `/api/v1/inventory/items/{dap_id}` | ADMIN | Descriptive fields, category, reorder level, status |
| POST | `/api/v1/inventory/transactions` | ADMIN | Purchases are assets (inventory), not expenses: the cost is counted when the stock is used |
| GET | `/api/v1/inventory/transactions` | OWNER, ADMIN | Filters: farm_id, item_id, type, supplier_id, cycle_id, date_from, date_to, q (reference) |
| GET | `/api/v1/inventory/items/{dap_id}/history` | OWNER, ADMIN | Full ledger of one item with the running balance (balance_after); meta.item shows the current state |
| GET | `/api/v1/inventory/low-stock` | OWNER, ADMIN | Items at or below their reorder level |
| GET | `/api/v1/inventory/expiring` | OWNER, ADMIN | Items with stock expiring within `days` (default = setting expiry_alert_days, 30) |
| GET | `/api/v1/inventory/stock-summary` | OWNER, ADMIN | Totals, stock value, low-stock and expiring counts, value by category and by farm - ready for dashboard charts |
| POST | `/api/v1/harvests` | AGRONOMIST | A cycle can have many harvest sessions |
| GET | `/api/v1/harvests` | OWNER, ADMIN, AGRONOMIST (scoped) | Filters: farm_id, cycle_id, block_id, crop_id, date_from, date_to |
| GET | `/api/v1/harvests/{harvest_id}` | Anyone with access to the farm | Admins and owners also see quantity_sold and quantity_available |
| GET | `/api/v1/crop-cycles/{cycle_id}/harvests` | Anyone with access to the farm | All harvest sessions of a cycle |
| PUT | `/api/v1/harvests/{harvest_id}` | AGRONOMIST (own), ADMIN (any) | Cannot reduce the saleable quantity below what has been sold; the unit is locked once sales exist |
| POST | `/api/v1/harvests/{harvest_id}/sales` | ADMIN | Partial sales are supported |
| PATCH | `/api/v1/harvests/{harvest_id}/sales/{sale_id}/payment` | ADMIN | `amount_received` is the cumulative amount received; the status and the revenue entry follow |
| GET | `/api/v1/harvests/{harvest_id}/sales` | OWNER, ADMIN | meta.totals: quantity sold/available, revenue, received and outstanding |
| DELETE | `/api/v1/harvests/{harvest_id}/sales/{sale2_id}` | ADMIN | The quantity becomes available again and the revenue entry is removed (history kept) |
| GET | `/api/v1/expense-categories` | OWNER, ADMIN | `is_inventory_backed` / `is_activity_backed` show which costs must be recorded elsewhere to avoid double counting |
| POST | `/api/v1/expenses` | ADMIN | With `cycle_id` the expense is a DIRECT cost of that cycle |
| GET | `/api/v1/expenses` | OWNER, ADMIN | Filters: farm_id, cycle_id, block_id, category, type, date_from, date_to, q |
| PUT | `/api/v1/expenses/{expense_id}` | ADMIN | Send `cycle_id: null` to turn a direct cost into an overhead |
| POST | `/api/v1/revenue` | ADMIN | Income that is not a crop sale |
| GET | `/api/v1/revenue` | OWNER, ADMIN | Filters: farm_id, cycle_id, source, payment_status, date_from, date_to; meta.summary.total |
| GET | `/api/v1/financial/summary` | OWNER, ADMIN | Revenue, direct production costs (by category and source), overheads, GROSS profit (revenue - direct costs) and NET profit (gross - overheads), margins, cost/revenue per acre and per kg, and a monthly series for charts |
| GET | `/api/v1/financial/crop-profitability` | OWNER, ADMIN | Cycle-based profitability grouped by crop (and every cycle): cost, revenue, gross profit and margin, cost per acre and per kg, yield per acre, actual vs expected yield |

## 1. Inventory set-up (ADMIN manages; OWNER views)

### List inventory categories

`GET /api/v1/inventory/categories`

**Who:** OWNER, ADMIN  
**Purpose:** Each category maps to the expense category recognised when its stock is used.

**Response 200**
```json
{
  "success": true,
  "message": "Categories retrieved",
  "data": [
    {
      "category_id": 9,
      "category_name": "Farm equipment",
      "description": "Tools and equipment (durable)",
      "is_consumable": 0,
      "expense_category": null
    },
    {
      "category_id": 1,
      "category_name": "Fertilizers",
      "description": "Basal and top-dressing fertilizers",
      "is_consumable": 1,
      "expense_category": "Fertilizers"
    },
    "..."
  ]
}
```

### Create supplier

`POST /api/v1/inventory/suppliers`

**Who:** ADMIN  
**Purpose:** Suppliers are kept per farm.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "supplier_name": "Kinangop Agrovet",
  "contact_person": "Mary Wanjiku",
  "phone_number": "+254722000111",
  "county_id": 18
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Supplier created successfully",
  "data": {
    "supplier_id": "f3a9d008-01c3-4474-b85b-7f4783b5ab4e",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "supplier_name": "Kinangop Agrovet",
    "contact_person": "Mary Wanjiku",
    "phone_number": "+254722000111",
    "email": null,
    "physical_address": null,
    "county_id": 18,
    "status": "ACTIVE",
    "created_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "created_at": "2026-12-23T00:19:25",
    "updated_at": "2026-12-23T00:19:25",
    "deleted_at": null,
    "county": "Nyandarua"
  }
}
```

### List suppliers

`GET /api/v1/inventory/suppliers?farm_id={farm_id}`

**Who:** OWNER, ADMIN  
**Purpose:** Filters: farm_id, status, q. Update with PUT /inventory/suppliers/{id}; soft-delete with DELETE.

**Response 200**
```json
{
  "success": true,
  "message": "Suppliers retrieved",
  "data": [
    {
      "supplier_id": "f3a9d008-01c3-4474-b85b-7f4783b5ab4e",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "supplier_name": "Kinangop Agrovet",
      "contact_person": "Mary Wanjiku",
      "phone_number": "+254722000111",
      "email": null,
      "physical_address": null,
      "county_id": 18,
      "county": "Nyandarua",
      "status": "ACTIVE",
      "created_at": "2026-12-23T00:19:25"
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

### Create item with opening stock

`POST /api/v1/inventory/items`

**Who:** ADMIN  
**Purpose:** Optional opening_quantity + opening_unit_cost create an opening-balance STOCK_IN in the same transaction. Quantity and cost can afterwards change only through stock transactions.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "category_id": 1,
  "item_name": "DAP fertilizer",
  "brand_name": "Yara",
  "unit_of_measure": "KG",
  "reorder_level": 50,
  "storage_location": "Main store",
  "expiry_date": "2028-03-31",
  "opening_quantity": 300,
  "opening_unit_cost": 92
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Inventory item created successfully",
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
    "reorder_level": 50.0,
    "current_quantity": 300.0,
    "average_unit_cost": 92.0,
    "stock_value": 27600.0,
    "is_low_stock": false,
    "expiry_date": "2028-03-31",
    "days_to_expiry": 464,
    "storage_location": "Main store",
    "status": "ACTIVE",
    "created_at": "2026-12-23T00:19:25",
    "updated_at": "2026-12-23T00:19:25"
  }
}
```

### Create item without stock

`POST /api/v1/inventory/items`

**Who:** ADMIN  
**Purpose:** Stock arrives later with a STOCK_IN transaction.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "category_id": 4,
  "item_name": "Ridomil Gold",
  "unit_of_measure": "KG",
  "reorder_level": 5
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Inventory item created successfully",
  "data": {
    "item_id": "4f421772-d6a8-44e1-be2b-10c8b9a35656",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "farm_name": "Kinangop Highlands Farm",
    "category_id": 4,
    "category_name": "Fungicides",
    "item_name": "Ridomil Gold",
    "brand_name": "",
    "product_description": null,
    "unit_of_measure": "KG",
    "reorder_level": 5.0,
    "current_quantity": 0.0,
    "average_unit_cost": 0.0,
    "stock_value": 0.0,
    "is_low_stock": true,
    "expiry_date": null,
    "days_to_expiry": null,
    "storage_location": null,
    "status": "ACTIVE",
    "created_at": "2026-12-23T00:19:25",
    "updated_at": "2026-12-23T00:19:25"
  }
}
```

### List items

`GET /api/v1/inventory/items?farm_id={farm_id}&q=dap`

**Who:** OWNER, ADMIN  
**Purpose:** Filters: farm_id, category_id, status, low_stock=true, expiring_days, q; sort_by item_name|current_quantity|stock_value|expiry_date|category_name.

**Response 200**
```json
{
  "success": true,
  "message": "Inventory items retrieved",
  "data": [
    {
      "item_id": "64134334-298f-4067-990a-fb069785e673",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "farm_name": "Kinangop Highlands Farm",
      "category_id": 1,
      "category_name": "Fertilizers",
      "item_name": "DAP fertilizer",
      "brand_name": "Yara",
      "product_description": null,
      "unit_of_measure": "KG",
      "reorder_level": 50.0,
      "current_quantity": 300.0,
      "average_unit_cost": 92.0,
      "stock_value": 27600.0,
      "is_low_stock": false,
      "expiry_date": "2028-03-31",
      "days_to_expiry": 464,
      "storage_location": "Main store",
      "status": "ACTIVE",
      "created_at": "2026-12-23T00:19:25",
      "updated_at": "2026-12-23T00:19:25"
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

### Update item

`PUT /api/v1/inventory/items/{dap_id}`

**Who:** ADMIN  
**Purpose:** Descriptive fields, category, reorder level, status. The unit cannot change after movements exist.

**Request body**
```json
{
  "reorder_level": 80,
  "storage_location": "Main store - shelf 2"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Inventory item updated",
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
    "current_quantity": 300.0,
    "average_unit_cost": 92.0,
    "stock_value": 27600.0,
    "is_low_stock": false,
    "expiry_date": "2028-03-31",
    "days_to_expiry": 464,
    "storage_location": "Main store - shelf 2",
    "status": "ACTIVE",
    "created_at": "2026-12-23T00:19:25",
    "updated_at": "2026-12-23T00:19:25"
  }
}
```

## 2. Stock movements

### Stock received (purchase)

`POST /api/v1/inventory/transactions`

**Who:** ADMIN  
**Purpose:** Purchases are assets (inventory), not expenses: the cost is counted when the stock is used. The weighted-average cost is recalculated; the item's expiry becomes the earliest expiry on the shelf.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "item_id": "{{fung_id}}",
  "transaction_type": "STOCK_IN",
  "quantity": 20,
  "unit_cost": 1450,
  "supplier_id": "{{supplier_id}}",
  "reference_number": "INV-2026-0412",
  "expiry_date": "2027-09-30"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Stock In recorded",
  "data": {
    "transaction_id": "1df8f588-c658-4d76-81d3-839119d17d67",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "item_id": "4f421772-d6a8-44e1-be2b-10c8b9a35656",
    "item_name": "Ridomil Gold",
    "unit": "KG",
    "transaction_type": "STOCK_IN",
    "quantity": 20.0,
    "quantity_delta": 20.0,
    "unit_cost": 1450.0,
    "total_cost": 29000.0,
    "balance_after": 20.0,
    "supplier_id": "f3a9d008-01c3-4474-b85b-7f4783b5ab4e",
    "supplier_name": "Kinangop Agrovet",
    "reference_number": "INV-2026-0412",
    "transaction_date": "2026-12-23",
    "expiry_date": "2027-09-30",
    "cycle_id": null,
    "production_record_id": null,
    "destination_farm_id": null,
    "linked_transaction_id": null,
    "adjustment_reason": null,
    "approved_by": null,
    "recorded_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "recorded_by_name": "Adam K. Admin",
    "remarks": null,
    "created_at": "2026-12-23T00:19:25.122438",
    "item": {
      "item_id": "4f421772-d6a8-44e1-be2b-10c8b9a35656",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "farm_name": "Kinangop Highlands Farm",
      "category_id": 4,
      "category_name": "Fungicides",
      "item_name": "Ridomil Gold",
      "brand_name": "",
      "product_description": null,
      "unit_of_measure": "KG",
      "reorder_level": 5.0,
      "current_quantity": 20.0,
      "average_unit_cost": 1450.0,
      "stock_value": 29000.0,
      "is_low_stock": false,
      "expiry_date": "2027-09-30",
      "days_to_expiry": 281,
      "storage_location": null,
      "status": "ACTIVE",
      "created_at": "2026-12-23T00:19:25",
      "updated_at": "2026-12-23T00:19:25"
    }
  }
}
```

### Issue stock (STOCK_OUT)

`POST /api/v1/inventory/transactions`

**Who:** ADMIN  
**Purpose:** Manual issue; `remarks` (purpose) is required. Costs reach a cycle through approved production records, so record crop applications there.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "item_id": "{{dap_id}}",
  "transaction_type": "STOCK_OUT",
  "quantity": 60,
  "cycle_id": "{{cycle_id}}",
  "remarks": "Issued to North Field top-dressing team"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Stock Out recorded",
  "data": {
    "transaction_id": "36c4b0f8-6f56-4e61-8a7e-5103d67be274",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "item_id": "64134334-298f-4067-990a-fb069785e673",
    "item_name": "DAP fertilizer",
    "unit": "KG",
    "transaction_type": "STOCK_OUT",
    "quantity": 60.0,
    "quantity_delta": -60.0,
    "unit_cost": 92.0,
    "total_cost": 5520.0,
    "balance_after": 240.0,
    "supplier_id": null,
    "supplier_name": null,
    "reference_number": null,
    "transaction_date": "2026-12-23",
    "expiry_date": null,
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "production_record_id": null,
    "destination_farm_id": null,
    "linked_transaction_id": null,
    "adjustment_reason": null,
    "approved_by": null,
    "recorded_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "recorded_by_name": "Adam K. Admin",
    "remarks": "Issued to North Field top-dressing team",
    "created_at": "2026-12-23T00:19:25.143211",
    "item": {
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
      "current_quantity": 240.0,
      "average_unit_cost": 92.0,
      "stock_value": 22080.0,
      "is_low_stock": false,
      "expiry_date": "2028-03-31",
      "days_to_expiry": 464,
      "storage_location": "Main store - shelf 2",
      "status": "ACTIVE",
      "created_at": "2026-12-23T00:19:25",
      "updated_at": "2026-12-23T00:19:25"
    }
  }
}
```

### Return unused stock

`POST /api/v1/inventory/transactions`

**Who:** ADMIN  
**Purpose:** Returns are linked to the original STOCK_OUT, restored at its cost, and cannot exceed the quantity issued.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "item_id": "{{dap_id}}",
  "transaction_type": "RETURN",
  "quantity": 10,
  "linked_transaction_id": "{{out_tx}}"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Return recorded",
  "data": {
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
    "created_at": "2026-12-23T00:19:25.164769",
    "item": {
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
      "current_quantity": 250.0,
      "average_unit_cost": 92.0,
      "stock_value": 23000.0,
      "is_low_stock": false,
      "expiry_date": "2028-03-31",
      "days_to_expiry": 464,
      "storage_location": "Main store - shelf 2",
      "status": "ACTIVE",
      "created_at": "2026-12-23T00:19:25",
      "updated_at": "2026-12-23T00:19:25"
    }
  }
}
```

### Stock adjustment

`POST /api/v1/inventory/transactions`

**Who:** OWNER (permission inventory.adjust)  
**Purpose:** The only way to correct stock. Needs direction and reason, is audited (STOCK_ADJUSTMENT), and can never make the balance negative. Grant `inventory.adjust` to ADMIN in role_permissions if you want admins to do it.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "item_id": "{{dap_id}}",
  "transaction_type": "ADJUSTMENT",
  "quantity": 2,
  "direction": "DECREASE",
  "reason": "Stock-take: damaged bag"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Adjustment recorded",
  "data": {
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
    "created_at": "2026-12-23T00:19:25.185225",
    "item": {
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
      "current_quantity": 248.0,
      "average_unit_cost": 92.0,
      "stock_value": 22816.0,
      "is_low_stock": false,
      "expiry_date": "2028-03-31",
      "days_to_expiry": 464,
      "storage_location": "Main store - shelf 2",
      "status": "ACTIVE",
      "created_at": "2026-12-23T00:19:25",
      "updated_at": "2026-12-23T00:19:25"
    }
  }
}
```

### List transactions

`GET /api/v1/inventory/transactions?farm_id={farm_id}&item_id={dap_id}`

**Who:** OWNER, ADMIN  
**Purpose:** Filters: farm_id, item_id, type, supplier_id, cycle_id, date_from, date_to, q (reference). Newest first.

**Response 200**
```json
{
  "success": true,
  "message": "Inventory transactions retrieved",
  "data": [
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
      "adjustment_reason": "Stock-take: damaged bag",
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
      "adjustment_reason": null,
      "recorded_by": "a680db8b-2864-40d1-b076-daed4295d515",
      "recorded_by_name": "Adam K. Admin",
      "remarks": null,
      "created_at": "2026-12-23T00:19:25.164769"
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

### Item history

`GET /api/v1/inventory/items/{dap_id}/history`

**Who:** OWNER, ADMIN  
**Purpose:** Full ledger of one item with the running balance (balance_after); meta.item shows the current state.

**Response 200**
```json
{
  "success": true,
  "message": "Item history retrieved",
  "data": [
    {
      "transaction_id": "8fd1d3e0-aa50-4822-babc-0e576cf9c652",
      "transaction_type": "ADJUSTMENT",
      "quantity": 2.0,
      "quantity_delta": -2.0,
      "unit_cost": 92.0,
      "total_cost": 184.0,
      "balance_after": 248.0,
      "transaction_date": "2026-12-23",
      "reference_number": null,
      "supplier_name": null,
      "cycle_id": null,
      "production_record_id": null,
      "adjustment_reason": "Stock-take: damaged bag",
      "recorded_by": "a38b2300-ff1d-4393-a290-1755402082ea",
      "recorded_by_name": "Jane Farmer",
      "remarks": null,
      "created_at": "2026-12-23T00:19:25.185225"
    },
    {
      "transaction_id": "95a56de6-ed3f-4009-8fe3-036cf52a9ddc",
      "transaction_type": "RETURN",
      "quantity": 10.0,
      "quantity_delta": 10.0,
      "unit_cost": 92.0,
      "total_cost": 920.0,
      "balance_after": 250.0,
      "transaction_date": "2026-12-23",
      "reference_number": null,
      "supplier_name": null,
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "production_record_id": null,
      "adjustment_reason": null,
      "recorded_by": "a680db8b-2864-40d1-b076-daed4295d515",
      "recorded_by_name": "Adam K. Admin",
      "remarks": null,
      "created_at": "2026-12-23T00:19:25.164769"
    },
    "..."
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 4,
    "total_pages": 1,
    "item": {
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
      "current_quantity": 248.0,
      "average_unit_cost": 92.0,
      "stock_value": 22816.0,
      "is_low_stock": false,
      "expiry_date": "2028-03-31",
      "days_to_expiry": 464,
      "storage_location": "Main store - shelf 2",
      "status": "ACTIVE",
      "created_at": "2026-12-23T00:19:25",
      "updated_at": "2026-12-23T00:19:25"
    }
  }
}
```

### Low-stock items

`GET /api/v1/inventory/low-stock?farm_id={farm_id}`

**Who:** OWNER, ADMIN  
**Purpose:** Items at or below their reorder level. Admins/owner also receive an in-app LOW_STOCK notification the moment stock crosses the level.

**Response 200**
```json
{
  "success": true,
  "message": "Low-stock items retrieved",
  "data": [],
  "meta": {
    "total": 0
  }
}
```

### Expiring items

`GET /api/v1/inventory/expiring?farm_id={farm_id}&days=730`

**Who:** OWNER, ADMIN  
**Purpose:** Items with stock expiring within `days` (default = setting expiry_alert_days, 30). `expired` flags items already past their date.

**Response 200**
```json
{
  "success": true,
  "message": "Expiring items retrieved",
  "data": [
    {
      "item_id": "4f421772-d6a8-44e1-be2b-10c8b9a35656",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "farm_name": "Kinangop Highlands Farm",
      "category_id": 4,
      "category_name": "Fungicides",
      "item_name": "Ridomil Gold",
      "brand_name": "",
      "product_description": null,
      "unit_of_measure": "KG",
      "reorder_level": 5.0,
      "current_quantity": 20.0,
      "average_unit_cost": 1450.0,
      "stock_value": 29000.0,
      "is_low_stock": false,
      "expiry_date": "2027-09-30",
      "days_to_expiry": 281,
      "storage_location": null,
      "status": "ACTIVE",
      "created_at": "2026-12-23T00:19:25",
      "updated_at": "2026-12-23T00:19:25",
      "expired": false
    },
    {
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
      "current_quantity": 248.0,
      "average_unit_cost": 92.0,
      "stock_value": 22816.0,
      "is_low_stock": false,
      "expiry_date": "2028-03-31",
      "days_to_expiry": 464,
      "storage_location": "Main store - shelf 2",
      "status": "ACTIVE",
      "created_at": "2026-12-23T00:19:25",
      "updated_at": "2026-12-23T00:19:25",
      "expired": false
    }
  ],
  "meta": {
    "total": 2,
    "within_days": 730,
    "already_expired": 0
  }
}
```

### Stock summary

`GET /api/v1/inventory/stock-summary?farm_id={farm_id}`

**Who:** OWNER, ADMIN  
**Purpose:** Totals, stock value, low-stock and expiring counts, value by category and by farm - ready for dashboard charts.

**Response 200**
```json
{
  "success": true,
  "message": "Stock summary retrieved",
  "data": {
    "total_items": 3,
    "total_value": 68816.0,
    "low_stock_items": 0,
    "out_of_stock_items": 0,
    "expiring_items": 0,
    "expiry_alert_days": 30,
    "by_category": [
      {
        "category_id": 1,
        "category_name": "Fertilizers",
        "items": 2,
        "stock_value": 39816.0
      },
      {
        "category_id": 4,
        "category_name": "Fungicides",
        "items": 1,
        "stock_value": 29000.0
      }
    ],
    "by_farm": [
      {
        "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
        "farm_name": "Kinangop Highlands Farm",
        "items": 3,
        "stock_value": 68816.0
      }
    ]
  }
}
```

### Issue more than is in stock

`POST /api/v1/inventory/transactions`

**Who:** ADMIN (422)  
**Purpose:** Negative stock is impossible: refused by the API, and by a database CHECK as a backstop.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "item_id": "{{dap_id}}",
  "transaction_type": "STOCK_OUT",
  "quantity": 5000,
  "remarks": "Test"
}
```

**Response 422**
```json
{
  "success": false,
  "message": "Insufficient stock for DAP fertilizer: available 248 KG, requested 5000",
  "errors": [
    {
      "field": "quantity",
      "message": "Would make the stock balance negative"
    }
  ]
}
```

### Admin tries an adjustment

`POST /api/v1/inventory/transactions`

**Who:** ADMIN (403)  
**Purpose:** Adjustments need inventory.adjust.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "item_id": "{{dap_id}}",
  "transaction_type": "ADJUSTMENT",
  "quantity": 1,
  "direction": "INCREASE",
  "reason": "x"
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

### Agronomist tries to view stock

`GET /api/v1/inventory/items`

**Who:** AGRONOMIST (403)  
**Purpose:** Agronomists do not manage or view inventory.

**Response 403**
```json
{
  "success": false,
  "message": "Your role does not have access to this resource",
  "errors": []
}
```

## 3. Harvests and sales

### Record harvest

`POST /api/v1/harvests`

**Who:** AGRONOMIST  
**Purpose:** A cycle can have many harvest sessions. Units that are not weights (CRATE, BAG...) also need `quantity_kg`. Quantities are normalised to kg for yield and cost-per-kg maths. The first harvest moves an ACTIVE cycle to HARVESTING.

**Request body**
```json
{
  "cycle_id": "{{cycle_id}}",
  "harvest_date": "2026-12-20",
  "quantity_harvested": 2400,
  "unit": "KG",
  "grade_a_quantity": 1500,
  "grade_b_quantity": 600,
  "grade_c_quantity": 200,
  "rejected_quantity": 100,
  "quality_notes": "Firm fruit, good colour",
  "harvesting_labour_cost": 3600
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Harvest recorded successfully",
  "data": {
    "harvest_id": "2ee733ee-15ce-4cec-b775-3276a402c5bf",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "harvest_date": "2026-12-20",
    "quantity_harvested": 2400.0,
    "unit": "KG",
    "quantity_kg": 2400.0,
    "grade_a_quantity": 1500.0,
    "grade_b_quantity": 600.0,
    "grade_c_quantity": 200.0,
    "rejected_quantity": 100.0,
    "saleable_quantity": 2300.0,
    "quality_notes": "Firm fruit, good colour",
    "harvesting_labour_cost": 3600.0,
    "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "recorded_by_name": "Agnes Agronomist",
    "remarks": null,
    "created_at": "2026-12-23T00:19:25",
    "updated_at": "2026-12-23T00:19:25"
  }
}
```

### List harvests

`GET /api/v1/harvests?farm_id={farm_id}`

**Who:** OWNER, ADMIN, AGRONOMIST (scoped)  
**Purpose:** Filters: farm_id, cycle_id, block_id, crop_id, date_from, date_to. meta.summary gives sessions, total kg and kg by grade. Agronomists never see sales fields.

**Response 200**
```json
{
  "success": true,
  "message": "Harvest records retrieved",
  "data": [
    {
      "harvest_id": "88f51343-1107-455e-aae1-c5bbe3d7c7bd",
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "cycle_name": "Tomatoes - North Field - Long rains",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "crop_id": 1,
      "crop_name": "Tomatoes",
      "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
      "block_name": "North Field",
      "harvest_date": "2026-12-21",
      "quantity_harvested": 1.2,
      "unit": "TONNE",
      "quantity_kg": 1200.0,
      "grade_a_quantity": 0.0,
      "grade_b_quantity": 0.0,
      "grade_c_quantity": 0.0,
      "rejected_quantity": 0.05,
      "saleable_quantity": 1.15,
      "quality_notes": null,
      "harvesting_labour_cost": 0.0,
      "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
      "recorded_by_name": "Agnes Agronomist",
      "remarks": null,
      "created_at": "2026-12-23T00:19:25",
      "updated_at": "2026-12-23T00:19:25"
    },
    {
      "harvest_id": "2ee733ee-15ce-4cec-b775-3276a402c5bf",
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "cycle_name": "Tomatoes - North Field - Long rains",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "crop_id": 1,
      "crop_name": "Tomatoes",
      "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
      "block_name": "North Field",
      "harvest_date": "2026-12-20",
      "quantity_harvested": 2400.0,
      "unit": "KG",
      "quantity_kg": 2400.0,
      "grade_a_quantity": 1500.0,
      "grade_b_quantity": 600.0,
      "grade_c_quantity": 200.0,
      "rejected_quantity": 100.0,
      "saleable_quantity": 2300.0,
      "quality_notes": "Firm fruit, good colour",
      "harvesting_labour_cost": 3600.0,
      "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
      "recorded_by_name": "Agnes Agronomist",
      "remarks": null,
      "created_at": "2026-12-23T00:19:25",
      "updated_at": "2026-12-23T00:19:25"
    }
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 2,
    "total_pages": 1,
    "summary": {
      "sessions": 2,
      "total_kg": 3600.0,
      "grade_a_kg": 1500.0,
      "grade_b_kg": 600.0,
      "grade_c_kg": 200.0,
      "rejected_kg": 150.0
    }
  }
}
```

### Get harvest (as admin)

`GET /api/v1/harvests/{harvest_id}`

**Who:** Anyone with access to the farm  
**Purpose:** Admins and owners also see quantity_sold and quantity_available.

**Response 200**
```json
{
  "success": true,
  "message": "Harvest record retrieved",
  "data": {
    "harvest_id": "2ee733ee-15ce-4cec-b775-3276a402c5bf",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "harvest_date": "2026-12-20",
    "quantity_harvested": 2400.0,
    "unit": "KG",
    "quantity_kg": 2400.0,
    "grade_a_quantity": 1500.0,
    "grade_b_quantity": 600.0,
    "grade_c_quantity": 200.0,
    "rejected_quantity": 100.0,
    "saleable_quantity": 2300.0,
    "quality_notes": "Firm fruit, good colour",
    "harvesting_labour_cost": 3600.0,
    "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "recorded_by_name": "Agnes Agronomist",
    "remarks": null,
    "created_at": "2026-12-23T00:19:25",
    "updated_at": "2026-12-23T00:19:25",
    "quantity_sold": 0.0,
    "quantity_available": 2300.0,
    "files": []
  }
}
```

### Cycle harvests

`GET /api/v1/crop-cycles/{cycle_id}/harvests`

**Who:** Anyone with access to the farm  
**Purpose:** All harvest sessions of a cycle.

**Response 200**
```json
{
  "success": true,
  "message": "Harvest records retrieved",
  "data": [
    {
      "harvest_id": "88f51343-1107-455e-aae1-c5bbe3d7c7bd",
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "cycle_name": "Tomatoes - North Field - Long rains",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "crop_id": 1,
      "crop_name": "Tomatoes",
      "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
      "block_name": "North Field",
      "harvest_date": "2026-12-21",
      "quantity_harvested": 1.2,
      "unit": "TONNE",
      "quantity_kg": 1200.0,
      "grade_a_quantity": 0.0,
      "grade_b_quantity": 0.0,
      "grade_c_quantity": 0.0,
      "rejected_quantity": 0.05,
      "saleable_quantity": 1.15,
      "quality_notes": null,
      "harvesting_labour_cost": 0.0,
      "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
      "recorded_by_name": "Agnes Agronomist",
      "remarks": null,
      "created_at": "2026-12-23T00:19:25",
      "updated_at": "2026-12-23T00:19:25",
      "quantity_sold": 0.0,
      "quantity_available": 1.15
    },
    {
      "harvest_id": "2ee733ee-15ce-4cec-b775-3276a402c5bf",
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "cycle_name": "Tomatoes - North Field - Long rains",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "crop_id": 1,
      "crop_name": "Tomatoes",
      "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
      "block_name": "North Field",
      "harvest_date": "2026-12-20",
      "quantity_harvested": 2400.0,
      "unit": "KG",
      "quantity_kg": 2400.0,
      "grade_a_quantity": 1500.0,
      "grade_b_quantity": 600.0,
      "grade_c_quantity": 200.0,
      "rejected_quantity": 100.0,
      "saleable_quantity": 2300.0,
      "quality_notes": "Firm fruit, good colour",
      "harvesting_labour_cost": 3600.0,
      "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
      "recorded_by_name": "Agnes Agronomist",
      "remarks": null,
      "created_at": "2026-12-23T00:19:25",
      "updated_at": "2026-12-23T00:19:25",
      "quantity_sold": 0.0,
      "quantity_available": 2300.0
    }
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 2,
    "total_pages": 1,
    "summary": {
      "sessions": 2,
      "total_kg": 3600.0,
      "grade_a_kg": 1500.0,
      "grade_b_kg": 600.0,
      "grade_c_kg": 200.0,
      "rejected_kg": 150.0
    }
  }
}
```

### Update harvest

`PUT /api/v1/harvests/{harvest_id}`

**Who:** AGRONOMIST (own), ADMIN (any)  
**Purpose:** Cannot reduce the saleable quantity below what has been sold; the unit is locked once sales exist.

**Request body**
```json
{
  "quality_notes": "Firm fruit, good colour; 100 kg rejected for splitting"
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Harvest record updated",
  "data": {
    "harvest_id": "2ee733ee-15ce-4cec-b775-3276a402c5bf",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "crop_id": 1,
    "crop_name": "Tomatoes",
    "block_id": "92b2d799-b1a7-46cb-96c8-81ae9b647be2",
    "block_name": "North Field",
    "harvest_date": "2026-12-20",
    "quantity_harvested": 2400.0,
    "unit": "KG",
    "quantity_kg": 2400.0,
    "grade_a_quantity": 1500.0,
    "grade_b_quantity": 600.0,
    "grade_c_quantity": 200.0,
    "rejected_quantity": 100.0,
    "saleable_quantity": 2300.0,
    "quality_notes": "Firm fruit, good colour; 100 kg rejected for splitting",
    "harvesting_labour_cost": 3600.0,
    "recorded_by": "ffbc634f-7d4c-4bca-9073-db3a537d8372",
    "recorded_by_name": "Agnes Agronomist",
    "remarks": null,
    "created_at": "2026-12-23T00:19:25",
    "updated_at": "2026-12-23T00:19:25"
  }
}
```

### Record sale

`POST /api/v1/harvests/{harvest_id}/sales`

**Who:** ADMIN  
**Purpose:** Partial sales are supported. Payment status is derived from amount_received. The total sold can never exceed the saleable quantity (API check plus database trigger). A revenue entry is created automatically.

**Request body**
```json
{
  "customer_name": "Wakulima Market",
  "customer_phone": "+254733000222",
  "quantity_sold": 1000,
  "selling_price_per_unit": 45,
  "payment_method": "MPESA",
  "amount_received": 30000
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Sale recorded successfully",
  "data": {
    "sale_id": "702a13a6-04ed-4e3c-90ed-5137c4454eb6",
    "harvest_id": "2ee733ee-15ce-4cec-b775-3276a402c5bf",
    "unit": "KG",
    "customer_name": "Wakulima Market",
    "customer_phone": "+254733000222",
    "quantity_sold": 1000.0,
    "selling_price_per_unit": 45.0,
    "total_amount": 45000.0,
    "amount_received": 30000.0,
    "amount_outstanding": 15000.0,
    "sale_date": "2026-12-23",
    "payment_status": "PARTIAL",
    "payment_method": "MPESA",
    "recorded_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "recorded_by_name": "Adam K. Admin",
    "created_at": "2026-12-23T00:19:25",
    "cancelled_at": null,
    "quantity_available_after": 1300.0
  }
}
```

### Record second sale

`POST /api/v1/harvests/{harvest_id}/sales`

**Who:** ADMIN  
**Purpose:** Unpaid sale (status PENDING).

**Request body**
```json
{
  "customer_name": "Nakuru Fresh Produce",
  "quantity_sold": 800,
  "selling_price_per_unit": 48
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Sale recorded successfully",
  "data": {
    "sale_id": "dde721e2-b168-42a7-af72-f7f2918d95e5",
    "harvest_id": "2ee733ee-15ce-4cec-b775-3276a402c5bf",
    "unit": "KG",
    "customer_name": "Nakuru Fresh Produce",
    "customer_phone": null,
    "quantity_sold": 800.0,
    "selling_price_per_unit": 48.0,
    "total_amount": 38400.0,
    "amount_received": 0.0,
    "amount_outstanding": 38400.0,
    "sale_date": "2026-12-23",
    "payment_status": "PENDING",
    "payment_method": "CASH",
    "recorded_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "recorded_by_name": "Adam K. Admin",
    "created_at": "2026-12-23T00:19:25",
    "cancelled_at": null,
    "quantity_available_after": 500.0
  }
}
```

### Record a payment

`PATCH /api/v1/harvests/{harvest_id}/sales/{sale_id}/payment`

**Who:** ADMIN  
**Purpose:** `amount_received` is the cumulative amount received; the status and the revenue entry follow.

**Request body**
```json
{
  "amount_received": 45000
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Payment recorded",
  "data": {
    "sale_id": "702a13a6-04ed-4e3c-90ed-5137c4454eb6",
    "harvest_id": "2ee733ee-15ce-4cec-b775-3276a402c5bf",
    "unit": "KG",
    "customer_name": "Wakulima Market",
    "customer_phone": "+254733000222",
    "quantity_sold": 1000.0,
    "selling_price_per_unit": 45.0,
    "total_amount": 45000.0,
    "amount_received": 45000.0,
    "amount_outstanding": 0.0,
    "sale_date": "2026-12-23",
    "payment_status": "PAID",
    "payment_method": "MPESA",
    "recorded_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "recorded_by_name": "Adam K. Admin",
    "created_at": "2026-12-23T00:19:25",
    "cancelled_at": null
  }
}
```

### List sales of a harvest

`GET /api/v1/harvests/{harvest_id}/sales`

**Who:** OWNER, ADMIN  
**Purpose:** meta.totals: quantity sold/available, revenue, received and outstanding.

**Response 200**
```json
{
  "success": true,
  "message": "Sales retrieved",
  "data": [
    {
      "sale_id": "702a13a6-04ed-4e3c-90ed-5137c4454eb6",
      "harvest_id": "2ee733ee-15ce-4cec-b775-3276a402c5bf",
      "unit": "KG",
      "customer_name": "Wakulima Market",
      "customer_phone": "+254733000222",
      "quantity_sold": 1000.0,
      "selling_price_per_unit": 45.0,
      "total_amount": 45000.0,
      "amount_received": 45000.0,
      "amount_outstanding": 0.0,
      "sale_date": "2026-12-23",
      "payment_status": "PAID",
      "payment_method": "MPESA",
      "recorded_by": "a680db8b-2864-40d1-b076-daed4295d515",
      "recorded_by_name": "Adam K. Admin",
      "created_at": "2026-12-23T00:19:25",
      "cancelled_at": null
    },
    {
      "sale_id": "dde721e2-b168-42a7-af72-f7f2918d95e5",
      "harvest_id": "2ee733ee-15ce-4cec-b775-3276a402c5bf",
      "unit": "KG",
      "customer_name": "Nakuru Fresh Produce",
      "customer_phone": null,
      "quantity_sold": 800.0,
      "selling_price_per_unit": 48.0,
      "total_amount": 38400.0,
      "amount_received": 0.0,
      "amount_outstanding": 38400.0,
      "sale_date": "2026-12-23",
      "payment_status": "PENDING",
      "payment_method": "CASH",
      "recorded_by": "a680db8b-2864-40d1-b076-daed4295d515",
      "recorded_by_name": "Adam K. Admin",
      "created_at": "2026-12-23T00:19:25",
      "cancelled_at": null
    }
  ],
  "meta": {
    "totals": {
      "saleable_quantity": 2300.0,
      "quantity_sold": 1800.0,
      "unit": "KG",
      "revenue": 83400.0,
      "received": 45000.0,
      "quantity_available": 500.0,
      "outstanding": 38400.0
    }
  }
}
```

### Sell more than is available

`POST /api/v1/harvests/{harvest_id}/sales`

**Who:** ADMIN (422)  
**Purpose:** Refused with the exact quantity still available.

**Request body**
```json
{
  "customer_name": "Greedy Buyer",
  "quantity_sold": 5000,
  "selling_price_per_unit": 40
}
```

**Response 422**
```json
{
  "success": false,
  "message": "Only 500 KG is still available to sell from this harvest (harvested 2400, rejected 100, already sold 1800)",
  "errors": [
    {
      "field": "quantity_sold",
      "message": "Maximum 500 KG"
    }
  ]
}
```

### Cancel a sale

`DELETE /api/v1/harvests/{harvest_id}/sales/{sale2_id}`

**Who:** ADMIN  
**Purpose:** The quantity becomes available again and the revenue entry is removed (history kept).

**Response 200**
```json
{
  "success": true,
  "message": "Sale cancelled",
  "data": null
}
```

### Agronomist tries to read sales

`GET /api/v1/harvests/{harvest_id}/sales`

**Who:** AGRONOMIST (403)  
**Purpose:** Sales are an owner/admin view.

**Response 403**
```json
{
  "success": false,
  "message": "Your role on this farm is not permitted to perform this action",
  "errors": []
}
```

## 4. Expenses and revenue

### List expense categories

`GET /api/v1/expense-categories`

**Who:** OWNER, ADMIN  
**Purpose:** `is_inventory_backed` / `is_activity_backed` show which costs must be recorded elsewhere to avoid double counting.

**Response 200**
```json
{
  "success": true,
  "message": "Expense categories retrieved",
  "data": [
    {
      "category_id": 12,
      "category_code": "ADMINISTRATION",
      "category_name": "Administration",
      "description": "Management, licences, insurance, utilities (overhead)",
      "is_inventory_backed": 0,
      "is_activity_backed": 0
    },
    {
      "category_id": 3,
      "category_code": "CHEMICALS",
      "category_name": "Chemicals",
      "description": "Pesticides, fungicides, herbicides",
      "is_inventory_backed": 1,
      "is_activity_backed": 0
    },
    "..."
  ]
}
```

### Record direct expense

`POST /api/v1/expenses`

**Who:** ADMIN  
**Purpose:** With `cycle_id` the expense is a DIRECT cost of that cycle. A receipt can be attached with POST /files (EXPENSE_RECEIPT).

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "category": "TRANSPORT",
  "cycle_id": "{{cycle_id}}",
  "expense_description": "Transport of tomatoes to Nakuru market",
  "amount": 8500,
  "payment_date": "2026-12-21",
  "payment_method": "MPESA",
  "reference_number": "SH41XK92"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Expense recorded successfully",
  "data": {
    "expense_id": "78111d6d-2ff1-417b-bd13-6dbe63211f91",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "farm_name": "Kinangop Highlands Farm",
    "expense_type": "DIRECT",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "block_id": null,
    "block_name": null,
    "category_id": 10,
    "category_code": "TRANSPORT",
    "category_name": "Transport",
    "expense_description": "Transport of tomatoes to Nakuru market",
    "amount": 8500.0,
    "payment_date": "2026-12-21",
    "payment_method": "MPESA",
    "reference_number": "SH41XK92",
    "receipt_image": null,
    "recorded_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "recorded_by_name": "Adam K. Admin",
    "created_at": "2026-12-23T00:19:25",
    "updated_at": "2026-12-23T00:19:25"
  }
}
```

### Record overhead expense

`POST /api/v1/expenses`

**Who:** ADMIN  
**Purpose:** Without a cycle it is a farm OVERHEAD (used for net profit).

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "category": "ADMINISTRATION",
  "expense_description": "Farm office rent - December",
  "amount": 15000,
  "payment_date": "2026-12-21"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Expense recorded successfully",
  "data": {
    "expense_id": "482107d4-882a-4dc9-92bb-9a4dfd1951ae",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "farm_name": "Kinangop Highlands Farm",
    "expense_type": "OVERHEAD",
    "cycle_id": null,
    "cycle_name": null,
    "block_id": null,
    "block_name": null,
    "category_id": 12,
    "category_code": "ADMINISTRATION",
    "category_name": "Administration",
    "expense_description": "Farm office rent - December",
    "amount": 15000.0,
    "payment_date": "2026-12-21",
    "payment_method": "CASH",
    "reference_number": null,
    "receipt_image": null,
    "recorded_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "recorded_by_name": "Adam K. Admin",
    "created_at": "2026-12-23T00:19:25",
    "updated_at": "2026-12-23T00:19:25"
  }
}
```

### Seed purchase refused

`POST /api/v1/expenses`

**Who:** ADMIN (422)  
**Purpose:** Seed, fertilizer, chemical and packaging purchases belong in inventory: recording them here too would count the cost twice.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "category": "SEEDS",
  "expense_description": "Tomato seed",
  "amount": 6000,
  "payment_date": "2026-12-21"
}
```

**Response 422**
```json
{
  "success": false,
  "message": "Validation failed",
  "errors": [
    {
      "field": "category",
      "message": "'Seeds' purchases must be recorded as inventory stock received (STOCK_IN). The cost is counted when the stock is used on a crop, so recording it here would count it twice"
    }
  ]
}
```

### Crop labour as an expense refused

`POST /api/v1/expenses`

**Who:** ADMIN (422)  
**Purpose:** Crop labour is recorded on the production or harvest record.

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "category": "LABOUR",
  "cycle_id": "{{cycle_id}}",
  "expense_description": "Casual labour",
  "amount": 4000,
  "payment_date": "2026-12-21"
}
```

**Response 422**
```json
{
  "success": false,
  "message": "Validation failed",
  "errors": [
    {
      "field": "category",
      "message": "'Labour' costs of a crop are recorded on the production or harvest record (labour, equipment and other cost fields), not as a separate expense"
    }
  ]
}
```

### List expenses

`GET /api/v1/expenses?farm_id={farm_id}`

**Who:** OWNER, ADMIN  
**Purpose:** Filters: farm_id, cycle_id, block_id, category, type, date_from, date_to, q. meta.summary gives total, direct and overhead.

**Response 200**
```json
{
  "success": true,
  "message": "Expenses retrieved",
  "data": [
    {
      "expense_id": "482107d4-882a-4dc9-92bb-9a4dfd1951ae",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "farm_name": "Kinangop Highlands Farm",
      "expense_type": "OVERHEAD",
      "cycle_id": null,
      "cycle_name": null,
      "block_id": null,
      "block_name": null,
      "category_id": 12,
      "category_code": "ADMINISTRATION",
      "category_name": "Administration",
      "expense_description": "Farm office rent - December",
      "amount": 15000.0,
      "payment_date": "2026-12-21",
      "payment_method": "CASH",
      "reference_number": null,
      "receipt_image": null,
      "recorded_by": "a680db8b-2864-40d1-b076-daed4295d515",
      "recorded_by_name": "Adam K. Admin",
      "created_at": "2026-12-23T00:19:25",
      "updated_at": "2026-12-23T00:19:25"
    },
    {
      "expense_id": "78111d6d-2ff1-417b-bd13-6dbe63211f91",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "farm_name": "Kinangop Highlands Farm",
      "expense_type": "DIRECT",
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "cycle_name": "Tomatoes - North Field - Long rains",
      "block_id": null,
      "block_name": null,
      "category_id": 10,
      "category_code": "TRANSPORT",
      "category_name": "Transport",
      "expense_description": "Transport of tomatoes to Nakuru market",
      "amount": 8500.0,
      "payment_date": "2026-12-21",
      "payment_method": "MPESA",
      "reference_number": "SH41XK92",
      "receipt_image": null,
      "recorded_by": "a680db8b-2864-40d1-b076-daed4295d515",
      "recorded_by_name": "Adam K. Admin",
      "created_at": "2026-12-23T00:19:25",
      "updated_at": "2026-12-23T00:19:25"
    }
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 2,
    "total_pages": 1,
    "summary": {
      "total": 23500.0,
      "direct": 8500.0,
      "overhead": 15000.0
    }
  }
}
```

### Update expense

`PUT /api/v1/expenses/{expense_id}`

**Who:** ADMIN  
**Purpose:** Send `cycle_id: null` to turn a direct cost into an overhead. GET /expenses/{id} shows files; DELETE soft-deletes.

**Request body**
```json
{
  "amount": 9000
}
```

**Response 200**
```json
{
  "success": true,
  "message": "Expense updated",
  "data": {
    "expense_id": "78111d6d-2ff1-417b-bd13-6dbe63211f91",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "farm_name": "Kinangop Highlands Farm",
    "expense_type": "DIRECT",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "block_id": null,
    "block_name": null,
    "category_id": 10,
    "category_code": "TRANSPORT",
    "category_name": "Transport",
    "expense_description": "Transport of tomatoes to Nakuru market",
    "amount": 9000.0,
    "payment_date": "2026-12-21",
    "payment_method": "MPESA",
    "reference_number": "SH41XK92",
    "receipt_image": null,
    "recorded_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "recorded_by_name": "Adam K. Admin",
    "created_at": "2026-12-23T00:19:25",
    "updated_at": "2026-12-23T00:19:25"
  }
}
```

### Record other revenue

`POST /api/v1/revenue`

**Who:** ADMIN  
**Purpose:** Income that is not a crop sale. Crop sales create their own revenue entry (CROP_SALE is refused here).

**Request body**
```json
{
  "farm_id": "{{farm_id}}",
  "cycle_id": "{{cycle_id}}",
  "revenue_source": "BYPRODUCT_SALE",
  "description": "Sale of tomato seedlings",
  "quantity": 300,
  "unit_price": 12,
  "transaction_date": "2026-12-21"
}
```

**Response 201**
```json
{
  "success": true,
  "message": "Revenue recorded successfully",
  "data": {
    "revenue_id": "6f890a16-b81d-4a9e-a44d-1a33abd5f3f8",
    "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
    "farm_name": "Kinangop Highlands Farm",
    "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
    "cycle_name": "Tomatoes - North Field - Long rains",
    "harvest_id": null,
    "sale_id": null,
    "revenue_source": "BYPRODUCT_SALE",
    "description": "Sale of tomato seedlings",
    "quantity": 300.0,
    "unit_price": 12.0,
    "total_amount": 3600.0,
    "transaction_date": "2026-12-21",
    "payment_status": "PAID",
    "recorded_by": "a680db8b-2864-40d1-b076-daed4295d515",
    "recorded_by_name": "Adam K. Admin",
    "created_at": "2026-12-23T00:19:25"
  }
}
```

### List revenue

`GET /api/v1/revenue?farm_id={farm_id}`

**Who:** OWNER, ADMIN  
**Purpose:** Filters: farm_id, cycle_id, source, payment_status, date_from, date_to; meta.summary.total.

**Response 200**
```json
{
  "success": true,
  "message": "Revenue retrieved",
  "data": [
    {
      "revenue_id": "3db0514d-b58b-46fb-9602-34313908ccad",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "farm_name": "Kinangop Highlands Farm",
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "cycle_name": "Tomatoes - North Field - Long rains",
      "harvest_id": "2ee733ee-15ce-4cec-b775-3276a402c5bf",
      "sale_id": "702a13a6-04ed-4e3c-90ed-5137c4454eb6",
      "revenue_source": "CROP_SALE",
      "description": "Sale of Tomatoes to Wakulima Market",
      "quantity": 1000.0,
      "unit_price": 45.0,
      "total_amount": 45000.0,
      "transaction_date": "2026-12-23",
      "payment_status": "PAID",
      "recorded_by": "a680db8b-2864-40d1-b076-daed4295d515",
      "recorded_by_name": "Adam K. Admin",
      "created_at": "2026-12-23T00:19:25"
    },
    {
      "revenue_id": "6f890a16-b81d-4a9e-a44d-1a33abd5f3f8",
      "farm_id": "cf9ea4ef-2670-4aae-b2ea-c2871979bbea",
      "farm_name": "Kinangop Highlands Farm",
      "cycle_id": "ee98da16-8e4d-4a07-b181-2711c850dd8d",
      "cycle_name": "Tomatoes - North Field - Long rains",
      "harvest_id": null,
      "sale_id": null,
      "revenue_source": "BYPRODUCT_SALE",
      "description": "Sale of tomato seedlings",
      "quantity": 300.0,
      "unit_price": 12.0,
      "total_amount": 3600.0,
      "transaction_date": "2026-12-21",
      "payment_status": "PAID",
      "recorded_by": "a680db8b-2864-40d1-b076-daed4295d515",
      "recorded_by_name": "Adam K. Admin",
      "created_at": "2026-12-23T00:19:25"
    }
  ],
  "meta": {
    "page": 1,
    "per_page": 20,
    "total": 2,
    "total_pages": 1,
    "summary": {
      "total": 48600.0
    }
  }
}
```

## 5. Financial reporting (OWNER, ADMIN)

### Financial summary

`GET /api/v1/financial/summary?farm_id={farm_id}`

**Who:** OWNER, ADMIN  
**Purpose:** Revenue, direct production costs (by category and source), overheads, GROSS profit (revenue - direct costs) and NET profit (gross - overheads), margins, cost/revenue per acre and per kg, and a monthly series for charts. Only approved production records count.

**Response 200**
```json
{
  "success": true,
  "message": "Financial summary retrieved",
  "data": {
    "revenue": {
      "total": 48600.0,
      "by_source": [
        {
          "source": "BYPRODUCT_SALE",
          "amount": 3600.0,
          "percent": 7.41
        },
        {
          "source": "CROP_SALE",
          "amount": 45000.0,
          "percent": 92.59
        }
      ],
      "receivables_outstanding": 0.0
    },
    "direct_costs": {
      "total": 29600.0,
      "by_category": [
        {
          "category_code": "LAND_PREP",
          "category_name": "Land preparation",
          "amount": 17000.0,
          "percent": 57.43
        },
        {
          "category_code": "TRANSPORT",
          "category_name": "Transport",
          "amount": 9000.0,
          "percent": 30.41
        },
        "..."
      ],
      "by_source": [
        {
          "source": "ACTIVITY_LABOUR",
          "amount": 5000.0
        },
        {
          "source": "ACTIVITY_EQUIPMENT",
          "amount": 12000.0
        },
        "..."
      ]
    },
    "overheads": {
      "total": 15000.0,
      "allocated": false,
      "note": null,
      "by_category": [
        {
          "category_code": "ADMINISTRATION",
          "amount": 15000.0
        }
      ]
    },
    "gross_profit": 19000.0,
    "gross_margin_pct": 39.09,
    "net_profit": 4000.0,
    "net_margin_pct": 8.23,
    "metrics": {
      "planted_area_acres": 10.0,
      "cost_per_acre": 2960.0,
      "revenue_per_acre": 4860.0,
      "harvest_kg": 3600.0,
      "cost_per_kg": 8.22,
      "revenue_per_kg": 13.5,
      "basis": "cycles that had cost or revenue in the period"
    },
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
    "period": {
      "date_from": null,
      "date_to": null,
      "financial_year": null
    },
    "scope": {
      "farm_ids": [
        "cf9ea4ef-2670-4aae-b2ea-c2871979bbea"
      ],
      "cycle_filter_applied": false,
      "cycles_matched": null,
      "currency": "KES"
    }
  }
}
```

### Summary for one cycle

`GET /api/v1/financial/summary?farm_id={farm_id}&cycle_id={cycle_id}&allocate_overheads=true`

**Who:** OWNER, ADMIN  
**Purpose:** Filters: cycle_id, crop_id, block_id, season_id, date_from/date_to or financial_year (Kenyan FY July-June). With a cycle-level filter overheads are excluded unless allocate_overheads=true (planted-area share).

**Response 200**
```json
{
  "success": true,
  "message": "Financial summary retrieved",
  "data": {
    "revenue": {
      "total": 48600.0,
      "by_source": [
        {
          "source": "BYPRODUCT_SALE",
          "amount": 3600.0,
          "percent": 7.41
        },
        {
          "source": "CROP_SALE",
          "amount": 45000.0,
          "percent": 92.59
        }
      ],
      "receivables_outstanding": 0.0
    },
    "direct_costs": {
      "total": 29600.0,
      "by_category": [
        {
          "category_code": "LAND_PREP",
          "category_name": "Land preparation",
          "amount": 17000.0,
          "percent": 57.43
        },
        {
          "category_code": "TRANSPORT",
          "category_name": "Transport",
          "amount": 9000.0,
          "percent": 30.41
        },
        "..."
      ],
      "by_source": [
        {
          "source": "ACTIVITY_LABOUR",
          "amount": 5000.0
        },
        {
          "source": "ACTIVITY_EQUIPMENT",
          "amount": 12000.0
        },
        "..."
      ]
    },
    "overheads": {
      "total": 15000.0,
      "allocated": true,
      "note": "Overheads allocated by planted-area share of the cycles that overlap the period",
      "by_category": [
        {
          "category_code": "ADMINISTRATION",
          "amount": 15000.0
        }
      ]
    },
    "gross_profit": 19000.0,
    "gross_margin_pct": 39.09,
    "net_profit": 4000.0,
    "net_margin_pct": 8.23,
    "metrics": {
      "planted_area_acres": 10.0,
      "cost_per_acre": 2960.0,
      "revenue_per_acre": 4860.0,
      "harvest_kg": 3600.0,
      "cost_per_kg": 8.22,
      "revenue_per_kg": 13.5,
      "basis": "cycles that had cost or revenue in the period"
    },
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
    "period": {
      "date_from": null,
      "date_to": null,
      "financial_year": null
    },
    "scope": {
      "farm_ids": [
        "cf9ea4ef-2670-4aae-b2ea-c2871979bbea"
      ],
      "cycle_filter_applied": true,
      "cycles_matched": 1,
      "currency": "KES"
    }
  }
}
```

### Summary for a financial year

`GET /api/v1/financial/summary?farm_id={farm_id}&financial_year=2026`

**Who:** OWNER, ADMIN  
**Purpose:** FY2026 = 1 July 2026 - 30 June 2027 (start month is the setting financial_year_start_month).

**Response 200**
```json
{
  "success": true,
  "message": "Financial summary retrieved",
  "data": {
    "revenue": {
      "total": 48600.0,
      "by_source": [
        {
          "source": "BYPRODUCT_SALE",
          "amount": 3600.0,
          "percent": 7.41
        },
        {
          "source": "CROP_SALE",
          "amount": 45000.0,
          "percent": 92.59
        }
      ],
      "receivables_outstanding": 0.0
    },
    "direct_costs": {
      "total": 29600.0,
      "by_category": [
        {
          "category_code": "LAND_PREP",
          "category_name": "Land preparation",
          "amount": 17000.0,
          "percent": 57.43
        },
        {
          "category_code": "TRANSPORT",
          "category_name": "Transport",
          "amount": 9000.0,
          "percent": 30.41
        },
        "..."
      ],
      "by_source": [
        {
          "source": "ACTIVITY_LABOUR",
          "amount": 5000.0
        },
        {
          "source": "ACTIVITY_EQUIPMENT",
          "amount": 12000.0
        },
        "..."
      ]
    },
    "overheads": {
      "total": 15000.0,
      "allocated": false,
      "note": null,
      "by_category": [
        {
          "category_code": "ADMINISTRATION",
          "amount": 15000.0
        }
      ]
    },
    "gross_profit": 19000.0,
    "gross_margin_pct": 39.09,
    "net_profit": 4000.0,
    "net_margin_pct": 8.23,
    "metrics": {
      "planted_area_acres": 10.0,
      "cost_per_acre": 2960.0,
      "revenue_per_acre": 4860.0,
      "harvest_kg": 3600.0,
      "cost_per_kg": 8.22,
      "revenue_per_kg": 13.5,
      "basis": "cycles that had cost or revenue in the period"
    },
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
    "period": {
      "date_from": "2026-07-01",
      "date_to": "2027-06-30",
      "financial_year": "FY2026/27"
    },
    "scope": {
      "farm_ids": [
        "cf9ea4ef-2670-4aae-b2ea-c2871979bbea"
      ],
      "cycle_filter_applied": false,
      "cycles_matched": null,
      "currency": "KES"
    }
  }
}
```

### Crop profitability

`GET /api/v1/financial/crop-profitability?farm_id={farm_id}`

**Who:** OWNER, ADMIN  
**Purpose:** Cycle-based profitability grouped by crop (and every cycle): cost, revenue, gross profit and margin, cost per acre and per kg, yield per acre, actual vs expected yield.

**Response 200**
```json
{
  "success": true,
  "message": "Crop profitability retrieved",
  "data": {
    "by_crop": [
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
    "by_cycle": [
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
      "cycles": 1,
      "total_cost": 29600.0,
      "total_revenue": 48600.0,
      "gross_profit": 19000.0,
      "gross_margin_pct": 39.09
    },
    "period": {
      "planting_from": null,
      "planting_to": null,
      "financial_year": null,
      "season_id": null
    }
  }
}
```

### Agronomist tries to see finances

`GET /api/v1/financial/summary?farm_id={farm_id}`

**Who:** AGRONOMIST (403)  
**Purpose:** Financial settings and reports are not available to agronomists.

**Response 403**
```json
{
  "success": false,
  "message": "Your role does not have access to this resource",
  "errors": []
}
```


## 6. Attachments in this batch

`POST /api/v1/files` (multipart) also accepts `entity_type=HARVEST` (harvest photos; agronomist who recorded it, or ADMIN) and `entity_type=EXPENSE_RECEIPT` (images or PDF; ADMIN). The first image of an expense becomes its `receipt_image`.

## 7. Accounting rules enforced by these endpoints

| Event | Recorded as | Counts as cost/revenue when |
|---|---|---|
| Buy seed, fertilizer, chemicals, packaging | inventory STOCK_IN | the stock is used on an **approved** production record |
| Labour/equipment of an activity | production record cost fields | the record is approved |
| Harvest labour | harvest record | recorded |
| Other crop-specific bills (transport, hire) | DIRECT expense with cycle | recorded |
| Office, permanent staff, insurance | OVERHEAD expense | recorded (net profit only) |
| Crop sale | sale on a harvest (auto revenue entry) | recorded |
| By-products, grants | POST /revenue | recorded |

Gross profit = revenue - direct costs. Net profit = gross profit - overheads. See `ACCOUNTING_MODEL.md`.
