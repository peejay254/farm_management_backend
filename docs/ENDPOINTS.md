# Endpoint index

**171 endpoints** in 16 groups.

Generated from the application's route map, so it always matches the code. Every endpoint except `/health`, `/auth/login`, `/auth/refresh`, `/auth/forgot-password` and `/auth/reset-password` requires `Authorization: Bearer <access token>`. Roles, request bodies and real response examples are in `API_BATCH1.md` ... `API_BATCH5.md`; the role matrix is `RBAC_MATRIX.md`.

## Health

| Method | URL | Summary |
|---|---|---|
| GET | `/api/v1/health` | Public liveness/readiness probe. Reveals nothing beyond up/down. |

## A. Authentication

| Method | URL | Summary |
|---|---|---|
| PUT | `/api/v1/auth/change-password` | body: {"current_password": "...", "new_password": "..."} |
| POST | `/api/v1/auth/forgot-password` | body: {"email": "..."}   (public, rate limited) |
| POST | `/api/v1/auth/login` | (public, rate limited)   body: {"identifier": "<username or email>", "password": "..."} |
| POST | `/api/v1/auth/logout` | Authorization: Bearer <access>   optional body: {"refresh_token": "..."} |
| GET | `/api/v1/auth/profile` | -> the signed-in user, their system permissions and the farms they can access. |
| PUT | `/api/v1/auth/profile` | body: any of {"full_name","phone_number","email"}. Role, status and username cannot be changed here. |
| POST | `/api/v1/auth/profile/photo` | multipart/form-data, field 'photo' (jpg/png/webp, max MAX_UPLOAD_MB). Replaces the previous photo. Returns `profile_photo`, `file_id` and `url`. |
| GET | `/api/v1/auth/profile/photo` | -> the signed-in user's own photo as an image (404 if none). Needs the Authorization header, so web apps fetch it as a blob. |
| POST | `/api/v1/auth/refresh` | body: {"refresh_token": "..."}  -> new access + refresh token (old refresh token is revoked). |
| POST | `/api/v1/auth/reset-password` | body: {"token": "...", "new_password": "..."}   (public, rate limited) |

## B. User management

| Method | URL | Summary |
|---|---|---|
| GET | `/api/v1/users` |  |
| POST | `/api/v1/users` | (OWNER) |
| GET | `/api/v1/users/{user_id}` | -> user + farm assignments (only on farms the owner owns) |
| PUT | `/api/v1/users/{user_id}` | body: any of full_name, email, phone_number  (role / status / password have their own endpoints) |
| POST | `/api/v1/users/{user_id}/reset-password` | (OWNER) -> generates a temporary password (returned once); |
| PUT | `/api/v1/users/{user_id}/role` | body: {"role": "ADMIN/AGRONOMIST"} |
| PATCH | `/api/v1/users/{user_id}/status` | body: {"status": "ACTIVE/INACTIVE/SUSPENDED", "reason"?: "..."} |

## C. Farms

| Method | URL | Summary |
|---|---|---|
| GET | `/api/v1/farms` |  |
| POST | `/api/v1/farms` | (OWNER)  body: farm_name (required), farm_code?, county/county_id?, sub_county?, ward?, physical_location?, |
| GET | `/api/v1/farms/{farm_id}` | -> farm details + summary counts |
| PUT | `/api/v1/farms/{farm_id}` | (OWNER)  any farm field except ownership. total_acreage cannot drop below the acreage already allocated to blocks. |
| GET | `/api/v1/farms/{farm_id}/users` | (OWNER) |
| POST | `/api/v1/farms/{farm_id}/users` | (OWNER)  body: {"user_id": "..."} |
| DELETE | `/api/v1/farms/{farm_id}/users/{user_id}` | (OWNER) -> revokes the assignment (history kept; access ends immediately). |

## D. Farm blocks

| Method | URL | Summary |
|---|---|---|
| GET | `/api/v1/blocks` |  |
| POST | `/api/v1/blocks` | (OWNER)  body: farm_id, block_name, acreage (required); block_code?, soil_type?, irrigation_type?, latitude?, longitude?, description?, status? |
| GET | `/api/v1/blocks/{block_id}` | -> block + production-cycle history |
| PUT | `/api/v1/blocks/{block_id}` | (OWNER)  any block field except farm_id. |
| DELETE | `/api/v1/blocks/{block_id}` | (OWNER) -> soft delete. Refused while the block has planned/active/harvesting cycles; history is kept. |

## E/F. Crops, varieties, growth stages, cycles, stage logs, observations, seasons

| Method | URL | Summary |
|---|---|---|
| GET | `/api/v1/crop-cycles` |  |
| POST | `/api/v1/crop-cycles` | (ADMIN, AGRONOMIST of the farm) - one crop on one block for one season. |
| GET | `/api/v1/crop-cycles/{cycle_id}` | -> cycle + summary (records by status, harvest to date, cost to date, current stage) |
| PUT | `/api/v1/crop-cycles/{cycle_id}` | (ADMIN, AGRONOMIST) - farm, block and crop cannot change; completed/cancelled cycles are locked. |
| GET | `/api/v1/crop-cycles/{cycle_id}/growth-stages` | -> the crop's stages with: logged (observed in the field), last_observed, |
| GET | `/api/v1/crop-cycles/{cycle_id}/observations` |  |
| POST | `/api/v1/crop-cycles/{cycle_id}/observations` | (ADMIN, AGRONOMIST) - free-form field observation (use /scouting for structured pest & disease scouting). |
| GET | `/api/v1/crop-cycles/{cycle_id}/stage-logs` |  |
| POST | `/api/v1/crop-cycles/{cycle_id}/stage-logs` | (AGRONOMIST) {stage_id, observation_date, observations?} |
| PATCH | `/api/v1/crop-cycles/{cycle_id}/status` | body: {"status": "ACTIVE/HARVESTING/COMPLETED/CANCELLED", "actual_harvest_end_date"?, "reason"?} |
| GET | `/api/v1/crops` |  |
| POST | `/api/v1/crops` | (OWNER) - adding a crop needs no schema change; add varieties and growth stages afterwards. |
| GET | `/api/v1/crops/{crop_id}` | -> crop with its varieties and growth stages |
| PUT | `/api/v1/crops/{crop_id}` | (OWNER) |
| GET | `/api/v1/crops/{crop_id}/growth-stages` | - the crop's stages in order. minimum_days/maximum_days = typical |
| POST | `/api/v1/crops/{crop_id}/growth-stages` | (OWNER) {stage_name, stage_order, minimum_days?, maximum_days?, description?, key_agronomic_requirements?} |
| GET | `/api/v1/crops/{crop_id}/varieties` |  |
| POST | `/api/v1/crops/{crop_id}/varieties` | (OWNER) {variety_name, maturity_period_days?, description?} |
| GET | `/api/v1/seasons` | (everyone with access to the farm) |
| POST | `/api/v1/seasons` | (OWNER) {farm_id, season_name, season_type?, start_date, end_date} - e.g. "Long Rains 2026". Cycles can be tagged with season_id; reports and finance  |
| PUT | `/api/v1/seasons/{season_id}` | (OWNER) |

## G. Production records

| Method | URL | Summary |
|---|---|---|
| GET | `/api/v1/activity-types` | -> codes accepted by `activity_type` when recording production activities |
| GET | `/api/v1/crop-cycles/{cycle_id}/production-records` | (same filters) |
| GET | `/api/v1/production-records` |  |
| POST | `/api/v1/production-records` | (AGRONOMIST) |
| GET | `/api/v1/production-records/{record_id}` | -> record with inputs (and their cost once posted), totals and attached files |
| PUT | `/api/v1/production-records/{record_id}` |  |
| DELETE | `/api/v1/production-records/{record_id}` | - soft delete. |
| POST | `/api/v1/production-records/{record_id}/approve` | (ADMIN) {comment?} |
| POST | `/api/v1/production-records/{record_id}/reject` | (ADMIN) {reason} - SUBMITTED -> REJECTED; the author is notified and can edit and resubmit. |
| POST | `/api/v1/production-records/{record_id}/submit` | (author, or ADMIN) - DRAFT or REJECTED -> SUBMITTED; admins are notified. |

## H. Harvests and sales

| Method | URL | Summary |
|---|---|---|
| GET | `/api/v1/crop-cycles/{cycle_id}/harvests` |  |
| GET | `/api/v1/harvests` |  |
| POST | `/api/v1/harvests` | (AGRONOMIST)  cycle_id, harvest_date, quantity_harvested (required); unit (default = crop's yield unit), quantity_kg (needed for units that are not |
| GET | `/api/v1/harvests/{harvest_id}` |  |
| PUT | `/api/v1/harvests/{harvest_id}` | - AGRONOMIST (own records) / ADMIN (any). Cycle and crop cannot change; quantity cannot drop below what has already been sold. |
| DELETE | `/api/v1/harvests/{harvest_id}` | - soft delete; refused while active sales exist (cancel them first). |
| GET | `/api/v1/harvests/{harvest_id}/sales` | (OWNER, ADMIN) -> sales + totals |
| POST | `/api/v1/harvests/{harvest_id}/sales` | (ADMIN)  customer_name, quantity_sold, selling_price_per_unit required; sale_date (default today), payment_method, |
| DELETE | `/api/v1/harvests/{harvest_id}/sales/{sale_id}` | (ADMIN) - cancels the sale: the quantity becomes available again and its revenue entry is removed (history kept). |
| PATCH | `/api/v1/harvests/{harvest_id}/sales/{sale_id}/payment` | (ADMIN)  {"amount_received": <cumulative amount>, "payment_method"?} |

## I. Inventory

| Method | URL | Summary |
|---|---|---|
| GET | `/api/v1/inventory/categories` |  |
| GET | `/api/v1/inventory/expiring` | -> items with stock expiring within `days` (default: system setting expiry_alert_days); `expired` = already past |
| GET | `/api/v1/inventory/items` |  |
| POST | `/api/v1/inventory/items` | (ADMIN) - farm_id, category_id, item_name, unit_of_measure required. |
| GET | `/api/v1/inventory/lookup` | ?farm_id=&q=&category_id= - read-only item picker (ACTIVE items: name, brand, unit, category, quantity, low-stock flag; no costs). For users with inventory.view OR production.create (agronomists). |
| GET | `/api/v1/inventory/items/{item_id}` | -> item with its 10 most recent movements |
| PUT | `/api/v1/inventory/items/{item_id}` | (ADMIN) - descriptive fields, category, reorder level, status. Quantity and cost change only through transactions. |
| DELETE | `/api/v1/inventory/items/{item_id}` | (ADMIN) - soft delete; refused while stock remains (adjust or use it first). History is kept. |
| GET | `/api/v1/inventory/items/{item_id}/history` | -> the item plus its full ledger with running balance (newest first) |
| GET | `/api/v1/inventory/low-stock` | -> active items at or below their reorder level (items with no stock count as low) |
| GET | `/api/v1/inventory/stock-summary` | -> totals, stock value, low-stock and expiring counts, plus value by category (chart-ready) |
| GET | `/api/v1/inventory/suppliers` |  |
| POST | `/api/v1/inventory/suppliers` | (ADMIN) - suppliers are kept per farm. |
| PUT | `/api/v1/inventory/suppliers/{supplier_id}` | (ADMIN) |
| DELETE | `/api/v1/inventory/suppliers/{supplier_id}` | (ADMIN) - soft delete; purchase history keeps pointing at the supplier. |
| GET | `/api/v1/inventory/transactions` |  |
| POST | `/api/v1/inventory/transactions` |  |

## J. Expenses, revenue and financial reporting

| Method | URL | Summary |
|---|---|---|
| GET | `/api/v1/expense-categories` | - with the flags that decide where a cost must be recorded. |
| GET | `/api/v1/expenses` | (OWNER, ADMIN) |
| POST | `/api/v1/expenses` | (ADMIN)  farm_id, category (code) or category_id, expense_description, amount, payment_date required; payment_method, reference_number, cycle_id, bloc |
| GET | `/api/v1/expenses/{expense_id}` |  |
| PUT | `/api/v1/expenses/{expense_id}` | (ADMIN) - all fields except the farm. Send cycle_id: null to turn a direct cost into an overhead. |
| DELETE | `/api/v1/expenses/{expense_id}` | (ADMIN) - soft delete (kept in the audit trail). |
| GET | `/api/v1/financial/crop-profitability` | (OWNER, ADMIN) |
| GET | `/api/v1/financial/summary` | (OWNER, ADMIN) |
| GET | `/api/v1/revenue` | (OWNER, ADMIN) |
| POST | `/api/v1/revenue` | (ADMIN) - income that is NOT a crop sale: revenue_source BYPRODUCT_SALE / SERVICE_INCOME / GRANT_SUBSIDY / OTHER. |

## K. Weather

| Method | URL | Summary |
|---|---|---|
| GET | `/api/v1/crop-cycles/{cycle_id}/weather` | -> the weather this production cycle has experienced (observed, from planting to harvest end/today) plus the coming forecast total. |
| GET | `/api/v1/weather/alerts/{farm_id}` | - rule-based agricultural alerts. `basis` says whether an alert rests on an OBSERVATION or a FORECAST. |
| GET | `/api/v1/weather/current/{farm_id}` | (OWNER, ADMIN, AGRONOMIST of the farm) |
| GET | `/api/v1/weather/forecast/{farm_id}` | -> daily FORECAST: min/max temperature, rain probability and expected rain (mm), humidity, wind, description. |
| GET | `/api/v1/weather/history/{farm_id}` |  |
| POST | `/api/v1/weather/refresh/{farm_id}` | (AGRONOMIST) |

## L. Pest and disease, scouting, treatments

| Method | URL | Summary |
|---|---|---|
| PUT | `/api/v1/advisories/{advisory_id}` | (OWNER). Editing content clears the verification unless `verified: true` is sent. |
| GET | `/api/v1/crops/{crop_id}/advisories` | (stage_id also returns the crop-wide advisories that apply at every stage) |
| POST | `/api/v1/crops/{crop_id}/advisories` | (OWNER) - the advisory database is editable |
| GET | `/api/v1/crops/{crop_id}/diseases` |  |
| POST | `/api/v1/crops/{crop_id}/diseases` |  |
| DELETE | `/api/v1/crops/{crop_id}/diseases/{link_id}` |  |
| GET | `/api/v1/crops/{crop_id}/pests` |  |
| POST | `/api/v1/crops/{crop_id}/pests` |  |
| DELETE | `/api/v1/crops/{crop_id}/pests/{link_id}` |  |
| GET | `/api/v1/crops/{crop_id}/stage-advisories/{stage_id}` |  |
| GET | `/api/v1/diseases` |  |
| POST | `/api/v1/diseases` |  |
| GET | `/api/v1/diseases/{kid}` |  |
| PUT | `/api/v1/diseases/{kid}` |  |
| GET | `/api/v1/pesticide-products` | - the farm's register of PCPB-registered products. Starts EMPTY: enter products only by transcribing the registered label. |
| POST | `/api/v1/pesticide-products` | (OWNER) - values must be transcribed from the registered label (dose text, PHI, re-entry, PPE). label_verified=true records who checked them. |
| GET | `/api/v1/pesticide-products/{product_id}` |  |
| PUT | `/api/v1/pesticide-products/{product_id}` | (OWNER). Changing label data clears the verification unless label_verified=true is sent. |
| GET | `/api/v1/pests` |  |
| POST | `/api/v1/pests` |  |
| GET | `/api/v1/pests/{kid}` |  |
| PUT | `/api/v1/pests/{kid}` |  |
| GET | `/api/v1/scouting` |  |
| POST | `/api/v1/scouting` | (AGRONOMIST) |
| GET | `/api/v1/scouting/{scouting_id}` | -> record, the knowledge-base entry for the pest/disease, and the treatments applied in response |
| PUT | `/api/v1/scouting/{scouting_id}` | (AGRONOMIST) - correct a record or move it SUSPECTED -> CONFIRMED / RULED_OUT. Confirming records who confirmed and when. |
| GET | `/api/v1/treatments` |  |
| POST | `/api/v1/treatments` | (AGRONOMIST) |
| GET | `/api/v1/treatments/{treatment_id}` |  |

## Tasks, calendar and notifications

| Method | URL | Summary |
|---|---|---|
| GET | `/api/v1/calendar` | (default window: this month; max 366 days) |
| POST | `/api/v1/calendar/events` | (OWNER, ADMIN, AGRONOMIST) - schedule a FERTILIZER_APPLICATION, SPRAYING, IRRIGATION, SCOUTING, WEEDING, PRUNING or OTHER activity. |
| PUT | `/api/v1/calendar/events/{event_id}` | - reschedule or edit a manual event (auto-generated and task events are changed through their cycle / task). |
| DELETE | `/api/v1/calendar/events/{event_id}` | - manual events only (soft delete). |
| PATCH | `/api/v1/calendar/events/{event_id}/status` | {"status": "COMPLETED/SKIPPED/CANCELLED/SCHEDULED", "production_record_id"?} - link the production record that fulfilled the activity. |
| GET | `/api/v1/calendar/overdue` | -> SCHEDULED activities whose date has passed (oldest first) |
| GET | `/api/v1/calendar/upcoming` | -> SCHEDULED activities from today to today+days (planting, fertiliser, spraying, irrigation, scouting, expected harvest, tasks) |
| GET | `/api/v1/notifications` | - the signed-in user's notifications, newest first |
| POST | `/api/v1/notifications/read-all` |  |
| GET | `/api/v1/notifications/unread-count` | -> {"unread": n, "high_priority": n} (for the header badge) |
| PATCH | `/api/v1/notifications/{notification_id}/read` |  |
| GET | `/api/v1/tasks` |  |
| POST | `/api/v1/tasks` | (OWNER, ADMIN)  farm_id, title, assigned_to, due_date required; description, block_id, cycle_id, priority (default MEDIUM). |
| GET | `/api/v1/tasks/{task_id}` |  |
| PUT | `/api/v1/tasks/{task_id}` | (OWNER, ADMIN) - title, description, assignee, block, cycle, due date, priority. |
| DELETE | `/api/v1/tasks/{task_id}` | (OWNER, ADMIN) - soft delete; its calendar entry is removed. |
| PATCH | `/api/v1/tasks/{task_id}/status` | {"status": "IN_PROGRESS/COMPLETED/CANCELLED", "completion_notes"?} |

## M. Dashboards

| Method | URL | Summary |
|---|---|---|
| GET | `/api/v1/dashboard/crop-health` | - scouting activity, pest and disease incidences, most affected crops, severity distribution, treatments (incl. pre-harvest intervals still running). |
| GET | `/api/v1/dashboard/crop-performance` | - yield per acre per cycle, actual vs expected, change versus the previous cycle of the same crop on the same block, comparison across blocks and crop |
| GET | `/api/v1/dashboard/financial` | (OWNER, ADMIN) - production costs, operational expenses, revenue, gross and net profit, cost breakdown by category, revenue by source, profitability b |
| GET | `/api/v1/dashboard/harvest` | - total harvested kg, by crop, monthly trend (per crop), quality grades and - for owner/admin only - sales performance (revenue, receivables, price pe |
| GET | `/api/v1/dashboard/inventory` | (OWNER, ADMIN) - item count, stock value, low-stock and expiring items, consumption and purchase trends, value by category, top consumed items. |
| GET | `/api/v1/dashboard/overview` | - farm overview: active farms, acreage under production, active cycles, crops cultivated, harvest for the period, items needing attention |
| GET | `/api/v1/dashboard/production` | - activities completed/pending, by type and month, harvest by crop and by block, growth-stage distribution of open cycles, yield per acre, actual vs e |
| GET | `/api/v1/dashboard/weather` | - per farm: latest observed conditions, today's forecast, rain expected over 7 days, active alerts by severity, last 30 days of rainfall. Cached data  |

## N. Reports

| Method | URL | Summary |
|---|---|---|
| GET | `/api/v1/reports` | -> the reports available to you, their formats and filters |
| GET | `/api/v1/reports/crop-performance` | - Yield per acre, actual vs expected, change vs previous cycle, block comparison. |
| GET | `/api/v1/reports/expenses` | - Direct and overhead expenses with totals by category. |
| GET | `/api/v1/reports/farm-summary` | - One-page summary: farms, production, harvest, finances, inventory, crop health. |
| GET | `/api/v1/reports/harvest` | - Harvest sessions with grades, rejects, sales position and labour; summary by crop. |
| GET | `/api/v1/reports/inventory` | - Stock on hand and value (type=stock, default) or stock movements in the period (type=movements). |
| GET | `/api/v1/reports/production` | - Production records with labour, equipment, other and input costs; summary by activity. |
| GET | `/api/v1/reports/profitability` | - Cycle and crop profitability (gross), cost breakdown, and the profit and loss for the period (net). |
| GET | `/api/v1/reports/revenue` | - Crop sales and other income with totals by source. |

## File attachments

| Method | URL | Summary |
|---|---|---|
| GET | `/api/v1/files` |  |
| POST | `/api/v1/files` | multipart/form-data: entity_type, entity_id, file   (max MAX_UPLOAD_MB; jpg/png/webp, PDF for production records) |
| GET | `/api/v1/files/{file_id}` | -> the file itself (requires access to the farm the record belongs to). |
| DELETE | `/api/v1/files/{file_id}` | - the uploader, or the OWNER/ADMIN of the farm. The record keeps existing; the file is hidden (soft delete). |
