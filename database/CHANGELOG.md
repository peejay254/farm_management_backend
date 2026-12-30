# Database changelog

Batch 5 (dashboards, reports, seasons endpoints) needed **no** schema or seed change: the database is at schema_version 1.3.0.

## 1.3.0 (Phase 3, Batch 4) - seed data only
* `calendar.manage` granted to AGRONOMIST (they schedule spraying, scouting, irrigation).
* New configurable settings: weather_low_temp_c, weather_strong_wind_kmh, weather_dry_spell_mm, weather_spray_rain_prob, weather_cache_minutes, resistance_warning_after.
* Existing 1.2.x databases: insert the role_permissions row and the settings rows (or re-seed).

## 1.2.0 (Phase 3, Batch 3)
* `inventory_transactions.created_at` is now `DATETIME(6)` (microseconds) so ledger entries made in the same second keep their order.
  Existing databases: `ALTER TABLE inventory_transactions MODIFY created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6);`
* `harvest.update` granted to AGRONOMIST (own records) and ADMIN (corrections); `revenue.create` granted to ADMIN (non-sale income).
* `schema_version` = 1.2.0. Existing 1.1.0 databases: insert the three role_permissions rows (or re-seed).

## 1.1.0 (Phase 3, Batch 2)
* `production_records.review_comment VARCHAR(500)` added: the reviewer's reason when a record is rejected (and optional note on approval).
* Seed: `cycles.create`, `cycles.update` granted to ADMIN and AGRONOMIST (the owner keeps read-only oversight of operations);
  `production.delete` granted to ADMIN. `schema_version` setting = 1.1.0.
* Existing 1.0.0 databases: `ALTER TABLE production_records ADD COLUMN review_comment VARCHAR(500) NULL AFTER reviewed_at;`
  and insert the three role_permissions rows (or re-seed an empty database).

## 1.0.0 (Phase 1)
Initial schema: 50 tables, 10 views, 2 triggers.
