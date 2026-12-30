# Assumptions, defaults and open points

Where the specification left something open, a configurable default was chosen. Nothing agronomic was invented: starter content is flagged as unverified.

## Business rules
| Topic | Decision | Where to change it |
|---|---|---|
| Currency, units, time | KES, metric units, Africa/Nairobi (UTC+3, no DST). Python date checks use Nairobi time too | `farms.currency`; `app/utils/timeutil.py` |
| Financial year | Kenyan government FY: 1 July - 30 June (`financial_year=2026` = Jul 2026 - Jun 2027) | setting `financial_year_start_month` |
| Roles | Owner = oversight + user/farm/system management + stock adjustments + knowledge-base editing; Admin = inventory, suppliers, sales, expenses, approvals; Agronomist = crop work. Owner cannot edit others' operational records | `role_permissions` (see `RBAC_MATRIX.md`) |
| Who plans cycles | ADMIN and AGRONOMIST (the specification did not say) | `cycles.create / cycles.update` |
| Who records sales | ADMIN | `sales.create` |
| Stock adjustments | Only holders of `inventory.adjust` (OWNER by default) | `role_permissions` |
| Costing | Weighted-average cost; purchases are inventory (asset), cost arises when stock is used on an **approved** production record | `ACCOUNTING_MODEL.md` |
| Gross vs net profit | Gross = revenue - direct cycle costs; net = gross - farm overheads (period costs). Cycle-level net needs `allocate_overheads=true` (planted-area share) | `finance_service.py` |
| Revenue recognition | When the sale is recorded (accrual); cash tracked as `amount_received` | |
| Role per farm | `farm_users.role_id` always equals the user's system role | `users` API |
| Suppliers | Kept per farm | schema |
| Inventory expiry | Item-level earliest expiry (an approximation); exact per-batch tracking would need an `inventory_batches` table | schema |
| Harvest units | Non-weight units (CRATE, BAG...) need the weight in kg so yield and cost per kg are comparable | `harvest_routes.py` |
| Activity dates | Cannot be in the future; land preparation may be up to 180 days before planting | `production_routes.py` |
| Block capacity | Open cycles on a block cannot exceed the block's acreage; blocks cannot exceed the farm's declared acreage (when declared) | |

## Agronomy and weather (review before field use)
* The 22 pests, 28 diseases, 130 crop-stage links and 12 advisories are **starter content** (general IPM guidance). They carry no pesticide rates or product names and are marked `verified: false` until an agronomist reviews them. Growth-stage day ranges are left empty (they depend on variety and altitude). Risk levels are indicative.
* The pesticide product register starts **empty**. Dose, water volume, pre-harvest interval and PPE must be transcribed from the PCPB-registered label; the system never supplies them.
* Weather alert thresholds (25 mm heavy rain, 32 C heat, 5 C cold, 40 km/h wind, 5 mm dry week, 60% rain probability for the spray warning, 3 wet days for disease pressure, 3 uses of one active ingredient for the resistance warning) are **sensible defaults, not agronomic facts**; all are settings.
* Weather comes from Open-Meteo (no key). Values are model analysis for the farm's GPS point, not a weather-station measurement. The live connection could not be exercised in the build environment; test it once after deployment.

## Technical
* One PyMySQL connection per request (simple, as in the reference app). Add `DBUtils.PooledDB` in `app/database/connection.py` if load requires pooling.
* Money and quantities are DECIMAL in MySQL and calculated in SQL/`Decimal`; JSON responses carry them as numbers for chart libraries.
* Rate limiting uses in-memory storage by default: with several gunicorn workers set `RATELIMIT_STORAGE_URI=redis://...`.
* In-app notifications are implemented; e-mail is implemented for password reset (SMTP); SMS and WhatsApp are not wired (the delivery table is ready for them).
* Record ids are UUID strings (the specification's sample showed integers).
* The React frontend is out of scope for this phase; CORS is allow-listed through `CORS_ORIGINS`.
