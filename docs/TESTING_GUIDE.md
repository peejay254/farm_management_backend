# Testing guide (Phase 4)

Three layers: **automated tests** (139, run against a real MySQL database), the **Postman/Insomnia collection** for manual and exploratory testing, and **database integrity tests** in SQL.

## 1. Automated tests
```bash
export TEST_ADMIN_USER=root            # an account that may CREATE DATABASE / CREATE USER (used through the mysql CLI)
export TEST_ADMIN_PASSWORD=...         # omit if root uses the socket
pytest -q                              # ~2.5 minutes; builds and drops the throw-away database farm_management_test
pytest -q tests/test_batch3.py -k oversell     # run a subset
```
The suite never touches your real database. Weather tests use a fake provider, so they need no internet.

| File | Tests | Covers |
|---|---|---|
| `test_phase2.py`, `test_config_cli_ratelimit.py` | 35 | login, lockout, token expiry/tampering, refresh rotation and reuse detection, logout, forced password change, rate limiting, RBAC and farm scoping, transactions, MySQL error translation, validators, uploads, unsafe configuration, CLI |
| `test_batch1.py` | 21 | password reset, profile, users (owner only), farms, farm-user assignment, blocks |
| `test_batch2.py` | 19 | crops, cycles, status moves, stage logs, observations, production records and the approval workflow, stock issue on approval, uploads, inventory service |
| `test_batch3.py` | 18 | inventory ledger, concurrency, returns, adjustments, transfers, alerts, harvests, sales and the over-selling trigger, expenses (double-counting guards), revenue, financial numbers |
| `test_batch4.py` | 24 | weather cache/outage/alerts, knowledge base, scouting, treatments and the pre-harvest-interval guard, tasks, calendar, notifications, scheduled jobs |
| `test_batch5.py` | 18 | seasons, all eight dashboards (numbers checked against a known scenario), all eight reports in JSON/CSV/XLSX/PDF, formula-injection safety, export limits and audit |
| `tests/db_integrity_tests.sql` | SQL | database-level rules without the API (see section 4) |

## 2. Postman / Insomnia
1. Create the first owner: `flask --app run create-owner` (the collection assumes username `jane`, password `Str0ng!Passw0rd`; edit the first request otherwise).
2. Start the API (`python run.py`) and import `postman/FMS.postman_collection.json` (Insomnia imports Postman collections too). Set the collection variable `base_url` (default `http://127.0.0.1:5000`).
3. Open the **Collection Runner** and run the whole collection top to bottom on an **empty database**. Each request has a status-code test and stores tokens and ids in collection variables (`owner_token`, `admin_token`, `agro_token`, `farm_id`, `cycle_id`, ...). Re-running needs a fresh database (usernames and codes are unique).
4. Dates in the requests are relative to the day the collection was generated. If you run it much later, edit the planting/activity dates (planting is limited to the last 3 years; activities cannot be in the future).
5. Two requests need a file you choose: "Upload photo to a stage log" (pick a jpg/png) and the three report downloads (use *Send and Download*).

### Where each Phase 4 sample request is
| Phase 4 item | Request in the collection |
|---|---|
| Log in as owner | B1 - Authentication / *Login as owner* |
| Create an admin / agronomist account | B1 - User management / *Create admin*, *Create agronomist* |
| Create a farm / farm block | B1 - Farms / *Create farm*; Farm blocks / *Create block* |
| Register a crop | B2 - Crop catalogue / *Create crop* (+ *Create variety*, *Create growth stage*) |
| Create a production cycle | B2 - Production cycles / *Create production cycle* |
| Record fertilizer application | B5 - Phase 4 end-to-end / *Record a fertilizer application using stock* (+ approve, check balance) |
| Record pesticide application | B5 - Phase 4 end-to-end / *Record a pesticide application using stock*, *Record the chemical treatment for that spraying* |
| Record harvesting | B3 - Harvests and sales / *Record harvest* |
| Add inventory / issue inventory | B3 - Inventory set-up / *Create item with opening stock*; Stock movements / *Stock received*, *Issue stock* |
| Record farm expenses | B3 - Expenses and revenue / *Record direct expense*, *Record overhead expense* |
| Record crop sales | B3 - Harvests and sales / *Record sale*, *Record a payment* |
| Retrieve dashboard analytics | B5 - Dashboards (eight requests) |
| Generate financial reports | B5 - Reports / *Profitability report*, *Revenue report*, *Expenses report* and the three downloads |

## 3. Negative and role-restriction tests
Every batch has a folder of requests that **must be refused** (their test asserts the 4xx status). The important ones:

| Rule | Request (expected status) | Automated test |
|---|---|---|
| Only the owner creates users / assigns roles | *Admin tries to create a user* (403) | `test_only_owner_can_manage_users` |
| Only the owner creates farms / blocks | *Agronomist tries to create a farm* (403), *Admin tries to create a block* (403) | `test_create_farm_rules`, `test_block_create_and_capacity` |
| Owner is read-only on operations | *Owner tries to create a cycle* (403), *Owner tries to record scouting* (403) | `test_owner_has_oversight_but_not_edit_rights` |
| Agronomists never touch stock or money | *Agronomist tries to view stock* (403), *...finances* (403), *Agronomist asks for stock/financial figures* (403) | `test_agronomist_permissions`, `test_inventory_dashboard`, `test_financial_dashboard` |
| Approval is an admin permission; no self-approval | *Agronomist approves a record* (403) | `test_approval_issues_stock_and_counts_costs` |
| **Negative inventory balance** | *Issue more than is in stock* (422); *Return more than was issued* (422) | `test_stock_out_never_negative_and_low_stock_notification`, `test_concurrent_issues_cannot_overdraw`, `test_return_rules` |
| **Invalid harvest quantities** | *Harvest grades above the quantity* (422), *Harvest of zero* (422), *Sell more than is available* (422) | `test_harvest_recording_rules`, `test_sales_partial_oversell_payments_and_revenue`, `test_database_trigger_blocks_oversell_even_without_the_api` |
| **Duplicates** | *Duplicate username* (409); duplicate farm code, block code, supplier, item, reference number, season (409) | `test_create_user_validation_and_conflicts`, `test_create_farm_rules`, `test_stock_in_average_cost_expiry_and_rules` |
| **Cross-farm access** | *Agronomist reads another farm* (403), *Admin lists another farm's blocks / stock* (403), *Agronomist plans a cycle on another farm* (403), *Cycle on a block of a different farm* (422) | `test_cross_farm_access_denied`, `test_cycle_list_get_update_scoping`, `test_list_scoping` |
| Food safety | *Harvest inside the interval is refused* (422) | `test_chemical_treatment_needs_label_data_and_blocks_early_harvest` |
| Double counting | *Seed purchase refused*, *Crop labour as an expense refused* (422) | `test_expense_rules_and_double_counting_guards` |
| Spreadsheet-formula injection | hostile text exported to CSV/XLSX | `test_exports_are_safe_against_spreadsheet_formulas` |

## 4. Database-level tests
`tests/db_integrity_tests.sql` talks to MySQL directly (no API) and proves the schema enforces the rules by itself: cross-farm links, crop mismatch, grade totals, over-selling trigger, negative stock, wrong-signed ledger entries, adjustment without approver, direct/overhead expense rule, duplicate revenue per sale, and the cost/profit views. Run it on a **throw-away** database:
```bash
mysql -u root -p --force farm_management_test < tests/db_integrity_tests.sql
```
Statements marked `EXPECT FAIL` must each print an error.

Handy checks on a live database:
```sql
SELECT * FROM v_inventory_reconciliation;                 -- must return 0 rows (ledger == balance)
SELECT * FROM v_cycle_cost_lines WHERE cycle_id = '...';  -- every cost in a cycle, by source
SELECT * FROM v_cycle_profitability;                      -- cost, revenue, gross profit per cycle
```

## 5. Suggested extra checks before go-live
* Run `pytest` once on the **target MySQL version** (8.0.16 or newer).
* Call `POST /weather/refresh/{farm_id}` once on a server with internet access to confirm the Open-Meteo connection (the automated tests use a simulated provider).
* Try a backup and a restore into a scratch database (`scripts/backup_db.sh`, `scripts/restore_db.sh`).
* Have an agronomist review the seeded pest, disease and advisory text before it is used in the field.
