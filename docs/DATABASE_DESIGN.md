# Farm Management System - Phase 1: Database Design

Target: **MySQL 8.0.16+** (CHECK constraints, `DEFAULT (UUID())`, generated columns). Verified by loading `schema.sql`, `seed_data.sql` and `tests/db_integrity_tests.sql` into MySQL 8.0.

**Result:** 50 tables, 10 views, 2 triggers. The spec listed 38 tables; 12 were added and are marked ADDED below.

## 1. Architecture overview

| Principle | Decision |
|---|---|
| Keys | `CHAR(36)` UUIDs for transactional/major entities (users, farms, blocks, cycles, records, harvests, sales, inventory, expenses, scouting...). `INT` keys for catalogues and logs (crops, stages, pests, diseases, roles, categories, audit). Catalogue rows are seeded and referenced by many rows, so small integer keys keep joins and seed files simple. |
| Multi-farm security | Almost every operational table carries `farm_id`. Child tables use **composite foreign keys** such as `(cycle_id, farm_id)` and `(block_id, farm_id)`, so the database itself rejects a cycle that points at another farm's block. Every API query filters on `farm_id` from the user's `farm_users` assignments. |
| Integrity in the DB, not just Python | CHECK constraints (no negative stock, grade totals, ledger sign rules, DIRECT vs OVERHEAD expense), UNIQUE keys (one revenue row per sale), generated columns (totals, incidence %, earliest harvest date) and a trigger that stops over-selling. |
| Soft delete | `deleted_at` / `deleted_by` on operational tables. The inventory ledger is **immutable** (corrections are reversing transactions). |
| Money and units | `DECIMAL`, never FLOAT. KES default, metric units via `units_of_measure`. Harvests also store `quantity_kg` so yield and cost-per-kg are always comparable. |
| Time | DATETIME; every connection sets `time_zone='+03:00'` (Africa/Nairobi, no DST). |
| Extensibility | New crops = new rows (crops, stages, pests, links). New activity types, units and categories = rows, not `ALTER TABLE`. |

## 2. Tables and purpose

**Module 0 - Lookups** (all ADDED): `counties` (47 Kenyan counties), `units_of_measure`, `system_settings`.

**Module 1 - Users and farms**: `users`, `roles`, `permissions`, `role_permissions`, `farms`, `farm_users`, `password_reset_tokens`; ADDED `refresh_tokens` (refresh/logout/rotation), `token_blocklist` (revoked access-token JTIs).

**Module 2 - Land and crops**: `farm_blocks`, `crops`, `crop_varieties`, `crop_growth_stages`, `production_cycles`, `crop_stage_logs`; ADDED `seasons` (season / financial-year filters).

**Module 3 - Production**: `production_records`, `production_record_inputs`, `field_observations`; ADDED `activity_types` (lookup instead of a hard-coded ENUM, so new activities need no schema change; also drives cost roll-up).

**Module 4 - Harvest**: `harvest_records`, `harvest_sales`.

**Module 5 - Inventory**: `inventory_categories`, `inventory_items`, `suppliers`, `inventory_transactions`.

**Module 6 - Finance**: `expense_categories`, `farm_expenses`, `farm_revenue`.

**Module 7 - Weather**: `weather_locations`, `weather_observations` (actuals only), `weather_forecasts` (predictions only), `weather_alerts` (records whether an alert rests on an observation or a forecast).

**Module 8 - Crop health**: `pests`, `diseases`, `crop_pests`, `crop_diseases` (potential risk only), `agronomic_advisories`, `crop_scouting_records` (actual findings), `crop_treatments`; ADDED `pesticide_products` (register of registered products; empty by design).

**Module 9 - Notifications and audit**: `notifications`, `audit_logs`; ADDED `notification_deliveries` (channel per notification: in-app / email / SMS / WhatsApp).

**Extras**: ADDED `tasks`, `calendar_events`, `file_attachments`.

**Views** (single source of truth for the financial maths): `v_cycle_cost_lines`, `v_cycle_cost_by_category`, `v_cycle_cost_summary`, `v_farm_overheads`, `v_cycle_harvest_summary`, `v_cycle_revenue_summary`, `v_cycle_profitability`, `v_harvest_sales_balance`, `v_inventory_status`, `v_inventory_reconciliation` (integrity check - must return 0 rows).

## 3. Important relationships

- `users` 1-* `farms` via `owner_user_id`. A farm always has an owner.
- `farms` *-* `users` through `farm_users` (a farm has many users; a user can work on many farms). `farm_users.role_id` is the role **on that farm**; `users.role_id` is the system role.
- `farms` 1-* `farm_blocks` 1-* `production_cycles` (a block keeps all historical cycles). A cycle also points to `crops`, `crop_varieties`, optionally a `season` and `weather_location`.
- `production_cycles` 1-* `production_records` 1-* `production_record_inputs` *-1 `inventory_items`.
- `production_cycles` 1-* `harvest_records` 1-* `harvest_sales` 1-1 `farm_revenue` (via unique `sale_id`).
- `inventory_items` 1-* `inventory_transactions` (immutable ledger). `SUM(quantity_delta)` must equal `current_quantity`.
- `crops` 1-* `crop_growth_stages`; `crop_pests` / `crop_diseases` link crops (and optionally a stage of that same crop) to knowledge-base entries.
- `crop_scouting_records` *-1 `pests` or `diseases` (never both) and 1-* `crop_treatments`.
- Cycle-weather link: `production_cycles.weather_location_id`; cycle weather history is the observations of that location between planting and harvest dates.

Diagrams: `docs/ERD.md` (Mermaid, per module) and `docs/ERD_full.svg` / `.png` (whole schema).

## 4. How the spec's four pest/disease concepts are kept apart

| Concept | Where it lives |
|---|---|
| Potential risk | `crop_pests`, `crop_diseases` (+ `agronomic_advisories`). Never implies presence. |
| Actual field observation | `crop_scouting_records` with `finding_status = SUSPECTED`; `field_observations` |
| Confirmed incidence | `crop_scouting_records.finding_status = CONFIRMED` (requires `confirmed_by` and `confirmed_at`, enforced by CHECK) |
| Recommended control | Knowledge-base `control_methods`, `agronomic_advisories.recommended_action`, `crop_scouting_records.recommended_action` |
| What was actually applied | `crop_treatments` (+ generated `earliest_harvest_date` from the pre-harvest interval) |

A clean scouting round is stored as `finding_type = NONE_OBSERVED`.

## 5. Agronomic content: honesty notes

- Seeded: 7 crops, 43 growth stages (names/order only), 22 pests, 28 diseases, 130 potential-risk links, 12 advisories. All carry **no pesticide rates or product names**. Control text points to IPM practice and to PCPB-registered products and the label.
- **Day ranges for growth stages are left NULL** (they vary by variety and altitude). Fill them per variety.
- Risk levels in `crop_pests` / `crop_diseases` are **indicative starter ratings**. `verified_by` / `verified_at` are NULL until an agronomist reviews each entry, and advisories say so in `source_reference`. Please have a Kenyan agronomist review them (KALRO, KEPHIS, PCPB) before field use.
- `pesticide_products` is intentionally empty: add products only by transcribing the registered label.

## 6. Design review (gaps, duplication, integrity, scalability)

**Gaps found and fixed**
1. No way to log out or refresh tokens safely: added `refresh_tokens`, `token_blocklist`.
2. Lockout and forced password change after owner-created accounts: added `users.failed_login_attempts`, `locked_until`, `must_change_password`.
3. Seasons / financial year filters had no table: added `seasons` (+ settings `financial_year_start_month = 7`).
4. A scouting round with no findings could not be recorded: added `NONE_OBSERVED` and finding status.
5. Pre-harvest interval was a number only: added generated `earliest_harvest_date`.
6. Uploads: spec stores a path per record; added `file_attachments` for multiple files and metadata (hash, MIME, size) while keeping the spec's `photograph` column for the primary image.
7. Notifications for future SMS/email/WhatsApp: added `notification_deliveries`.
8. Sales had no payment tracking: added `amount_received`.

**Data integrity decisions**
- Block, crop and farm consistency are enforced with composite FKs.
- Inventory: CHECK `current_quantity >= 0` is the backstop; the service must use `SELECT ... FOR UPDATE` inside a transaction. `ADJUSTMENT` requires an approver and a reason (CHECK).
- `harvest_sales` trigger rejects total sold above `saleable_quantity` (harvested minus rejected). Cancelled sales (`cancelled_at`) free the quantity.
- `RETURN` means stock returned to the store from the field (positive). A return to a supplier is recorded as an `ADJUSTMENT` with a reason.

**Deliberate trade-offs / things for you to confirm**
1. **Two role columns.** `users.role_id` (system role) and `farm_users.role_id` (role on a farm) can disagree. Rule proposed: they must match unless the owner explicitly assigns a different farm role. Alternatively, drop `users.role_id` and use farm roles only (then the owner needs a farm to assign roles).
2. **Suppliers are per farm** (simple access control). An owner with several farms re-enters shared suppliers. Alternative: owner-level suppliers.
3. **Inventory expiry is stored on the item** (earliest expiry) as specified, plus the expiry on each STOCK_IN. Exact batch-level tracking (FEFO) would need an `inventory_batches` table. It is easy to add later; I did not add it to avoid over-engineering.
4. **UUID `CHAR(36)`** costs more index space than `BINARY(16)` but keeps JSON/Flask code simple. Fine at farm-system scale. Note the spec's sample response shows `record_id: 101`; with UUIDs it will be a string.
5. **Overlapping cycles on one block** (intercropping, partial plots) are allowed by the DB. The API should warn if `planted_area` exceeds block acreage across active cycles.
6. **Owner "read-only on others' records"** is enforced through permissions (the OWNER role has no `production.edit_*`, `harvest.create`, `inventory.issue` etc.), not in SQL.
7. **Triggers need the `mysql` CLI** (`DELIMITER`). PyMySQL cannot run the schema file as one script; run it with the CLI as in the README.
8. **No default owner row** is seeded because it needs a password hash. Phase 2 will add a `flask create-owner` command.

**Scalability**: all list endpoints are covered by composite indexes beginning with `farm_id` and a date or status. `audit_logs` and `weather_observations` are the fastest-growing tables; both are indexed for time-range reads and can be partitioned or archived later.


## 7. Decisions confirmed at approval (applied in Phase 2)

| # | Question | Decision applied |
|---|---|---|
| 1 | `users.role_id` vs `farm_users.role_id` | Both kept. They must match; only the owner assigns. Enforced in the API, documented in `PHASE2_ARCHITECTURE.md`. |
| 2 | Suppliers per farm or per owner | Per farm (simple, strict access control). |
| 3 | Batch-level inventory expiry | Not added now; item-level expiry + expiry on each STOCK_IN as specified. |
| 4 | Admin recording sales | Allowed (`sales.create` for ADMIN and `sales.view`); agronomists record harvests only. Change in `role_permissions` if needed. |

Schema impact: none. Phase 2 required no table changes; `schema.sql` is unchanged and `seed_data.sql` only gained a `schema_version` setting.


## 8. Later additions (see database/CHANGELOG.md)

* 1.1.0: `production_records.review_comment`; cycle permissions. 1.2.0: microsecond ledger timestamps; harvest/revenue permissions. 1.3.0: `calendar.manage` for agronomists and new weather/crop-health settings.
* Application-level rules added on top of the schema: pre-harvest-interval guard on harvests, weather alert de-duplication/dismissal, and the Nairobi-time helper (`app/utils/timeutil.py`) so Python date checks agree with the database session time zone.
