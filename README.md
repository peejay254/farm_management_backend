# Farm Management System (FMS) - Backend

A secure, modular REST API for managing farms in Kenya: farms and blocks, crop production cycles, production records with approval, harvests and sales, inventory with an immutable stock ledger, expenses, revenue and profit reporting, weather monitoring, pest and disease management, tasks, a farm calendar, notifications, dashboards and exportable reports.

**Stack:** Python 3.10+ - Flask - PyMySQL (plain SQL, no ORM) - MySQL 8.0.16+ - JWT - JSON. Kenya defaults: KES, metric units, Africa/Nairobi, 47 counties, Kenyan financial year.
**Status:** all five phases complete (database, backend foundation, 171 API endpoints, tests, documentation). The React frontend is a later phase and will use this API unchanged.

---

## 1. What is in the box
```
run.py                          entry point (gunicorn run:app in production);  gunicorn.conf.py
app/__init__.py                 application factory, CORS, security headers
app/config.py                   environment configuration with fail-fast validation
app/database/                   PyMySQL connection per request; helpers: queries, transaction(), pagination
app/middleware/                 JWT authentication; RBAC + farm-level scoping
app/routes/                     auth, user, farm, block, crop, production, harvest, inventory, finance, weather,
                                pest_disease, task (tasks+calendar), notification, dashboard, report, upload, health
app/services/                   audit, user, notification, inventory (stock ledger), cycle, finance (profit maths),
                                weather (provider + cache + alert rules), crop_health, alert, dashboard, report
app/utils/                      responses (JSON envelope + errors), validators, file_uploads, timeutil, formatting
app/cli.py                      flask commands: create-owner, purge-expired-tokens, generate-alerts, refresh-weather
database/schema.sql             50 tables, 10 reporting views, 2 triggers          database/seed_data.sql   reference data
database/CHANGELOG.md           schema versions (current 1.3.0)
tests/                          139 automated tests + db_integrity_tests.sql
postman/FMS.postman_collection.json   218 requests with status tests (Postman / Insomnia)
scripts/                        backup_db.sh, restore_db.sh          deploy/   nginx, systemd, cron examples
docs/                           see section 12
```

## 2. Requirements
* Python 3.10 or newer
* MySQL **8.0.16 or newer** (MariaDB is not supported) and the `mysql` command-line client
* Internet access from the server for weather (Open-Meteo) and, optionally, SMTP for password-reset e-mail

## 3. Installation
```bash
git clone <your repository> fms && cd fms           # or unzip the package
python3 -m venv venv
source venv/bin/activate                            # Windows: venv\Scripts\activate
pip install -r requirements.txt                     # Flask, PyMySQL, PyJWT, Flask-Cors, Flask-Limiter, openpyxl, reportlab, ...
```

## 4. Database
Run the scripts with the **mysql command-line client** (the schema contains triggers that use `DELIMITER`):
```bash
mysql -u root -p < database/schema.sql                              # creates database farm_management
mysql -u root -p farm_management < database/seed_data.sql           # roles, permissions, counties, units, 7 crops, stages, pests, diseases, advisories, settings
```
Create a least-privilege account for the application (it never needs DDL rights):
```sql
CREATE USER 'fms_app'@'127.0.0.1' IDENTIFIED BY 'a-strong-password';
GRANT SELECT, INSERT, UPDATE, DELETE ON farm_management.* TO 'fms_app'@'127.0.0.1';
```
`schema.sql` never drops anything. To start over run `DROP DATABASE farm_management;` yourself. Design, ERD and table descriptions: `docs/DATABASE_DESIGN.md`, `docs/ERD.md`, `docs/ERD_full.png`.

## 5. Configuration
```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"      # run twice: SECRET_KEY and JWT_SECRET_KEY (different values)
```
| Variable | Default | Meaning |
|---|---|---|
| `FLASK_ENV` | production | `development` / `production` |
| `SECRET_KEY`, `JWT_SECRET_KEY` | (required) | 32+ random characters each, different from each other. In production the app **refuses to start** otherwise |
| `JWT_ACCESS_TTL_MINUTES`, `JWT_REFRESH_TTL_DAYS` | 30, 7 | token lifetimes |
| `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` | localhost, 3306, -, -, farm_management | database account |
| `CORS_ORIGINS` | (required in production) | comma-separated frontend origins |
| `TRUST_PROXY` | false | true only behind your own reverse proxy (real client IP for rate limiting and audit) |
| `UPLOAD_FOLDER`, `MAX_UPLOAD_MB`, `ALLOWED_UPLOAD_EXT` | uploads, 5, jpg,jpeg,png,webp,pdf | file uploads |
| `PASSWORD_MIN_LENGTH`, `LOGIN_MAX_ATTEMPTS`, `LOGIN_LOCK_MINUTES` | 8, 5, 15 | password policy and lockout |
| `RATELIMIT_ENABLED`, `RATELIMIT_STORAGE_URI`, `AUTH_RATE_LIMIT` | true, memory://, 10 per minute | login/refresh/reset rate limit (use `redis://...` with several workers) |
| `MAX_REPORT_ROWS`, `DEFAULT_PAGE_SIZE`, `MAX_PAGE_SIZE` | 50000, 20, 100 | limits |
| `MAIL_HOST`, `MAIL_PORT`, `MAIL_USER`, `MAIL_PASSWORD`, `MAIL_FROM`, `MAIL_USE_TLS`, `FRONTEND_RESET_URL`, `PASSWORD_RESET_TTL_MINUTES` | empty / 587 / ... | SMTP for password-reset e-mail (nothing is sent without `MAIL_HOST`) |
| `WEATHER_PROVIDER` | open-meteo | weather source (no API key needed) |

Business settings (alert thresholds, expiry warning days, financial year start...) live in the `system_settings` table; see `docs/ASSUMPTIONS.md`.

## 6. Run
There is **no public registration**. Create the first owner from the command line, then start the server:
```bash
flask --app run create-owner                # prompts for name, username, e-mail, password
python run.py                               # development server on http://127.0.0.1:5000
gunicorn -c gunicorn.conf.py run:app        # production (behind nginx - see deploy/)
curl http://127.0.0.1:5000/api/v1/health    # {"success": true, ... "database": "ok"}
```
The owner then signs in, creates ADMIN and AGRONOMIST users (`POST /users`), creates farms and blocks, and assigns users to farms.

## 7. Using the API
* **Base URL** `/api/v1`. All bodies and responses are JSON (file uploads are multipart; exports are files).
* **Authentication:** `POST /auth/login` -> `access_token` (30 min) + `refresh_token` (7 days). Send `Authorization: Bearer <access_token>`. When it expires call `POST /auth/refresh` (the refresh token rotates; reusing an old one revokes the session). `POST /auth/logout` revokes the tokens. Accounts created by the owner must change their temporary password at first login.
* **Response envelope**
  ```json
  {"success": true,  "message": "Production record approved", "data": {...}, "meta": {"page": 1, "per_page": 20, "total": 57, "total_pages": 3}}
  {"success": false, "message": "Validation failed", "errors": [{"field": "quantity_harvested", "message": "Must be greater than 0"}]}
  ```
* **Status codes:** 200 OK - 201 created - 400 invalid request - 401 not authenticated - 403 not permitted - 404 not found - 409 conflict (duplicate / wrong state) - 422 validation or business rule - 429 rate limited - 500 server error (details only in the server log) - 502/503 weather provider or database unavailable.
* **Lists:** `?page=&per_page=` (max 100), `?sort_by=&sort_dir=asc|desc` (whitelisted columns), plus endpoint-specific filters. Date-based lists default to newest first.
* **Ids** are UUID strings (crops, pests, diseases... use small integers).
* **Complete reference:** `docs/ENDPOINTS.md` (all 171 endpoints, generated from the code), and `docs/API_BATCH1.md` ... `API_BATCH5.md` (method, URL, who may call it, request body, **real captured response**, errors).

| Group | What it does | Docs |
|---|---|---|
| Authentication, users, farms, blocks | login, refresh, logout, password reset, profile, owner-created users, role/status, farms, assignments, blocks | `API_BATCH1.md` |
| Crops, cycles, production | crop catalogue, varieties, stages, seasons, production cycles, stage logs, observations, production records with draft -> submit -> approve/reject, uploads | `API_BATCH2.md` |
| Harvest, inventory, finance | harvests and sales, stock ledger (in/out/return/adjust/transfer), alerts, expenses, revenue, financial summary, crop profitability | `API_BATCH3.md` |
| Weather, crop health, tasks | weather cache and alerts, pest and disease knowledge base, scouting, treatments, tasks, calendar, notifications | `API_BATCH4.md` |
| Dashboards and reports | eight dashboards, eight reports in JSON/CSV/XLSX/PDF | `API_BATCH5.md` |

## 8. Roles (enforced on the server, never only in the UI)
| | OWNER | ADMIN | AGRONOMIST |
|---|---|---|---|
| Users | manage | - | - |
| Farms, blocks, seasons | manage | read | read |
| Crop catalogue, pest/disease knowledge base | manage | read | read |
| Production cycles | read | plan | plan |
| Production records | read | edit any, **approve/reject** | create, edit own drafts |
| Harvests | read | correct, record sales | record, edit own |
| Inventory, suppliers | read, stock adjustments | manage, receive, issue | - |
| Expenses, revenue, financial reports | read | record, read | - |
| Scouting, treatments | read | read | record, confirm |
| Tasks, calendar | manage | manage | own tasks, schedule |
| Dashboards | all | all | operational only |
| Reports and exports | all | all | - |
Every protected endpoint checks identity, role **and farm assignment**; users can only reach farms they own or are assigned to. The full permission list is `docs/RBAC_MATRIX.md`; change behaviour by editing `role_permissions`, not code.

## 9. Money, stock and safety rules built in
* Stock purchases are inventory, not expenses; cost arises when stock is used on an **approved** production record (weighted-average cost). Seed/fertilizer/chemical purchases and crop labour cannot be entered as expenses (no double counting). Gross profit = revenue - direct costs; net profit = gross - overheads. See `docs/ACCOUNTING_MODEL.md`.
* Negative stock is impossible (API, row lock and database CHECK); the ledger is immutable and `v_inventory_reconciliation` must always be empty. Harvest sales cannot exceed the saleable quantity (API and database trigger).
* Chemical treatments need label data and a pre-harvest interval; a harvest inside the interval is refused. Potential pests/diseases (knowledge base) are never presented as findings; scouting findings are suspected until confirmed.
* Weather observations and forecasts are separate and labelled; nothing is invented when the provider is down.

## 10. Scheduled jobs
```
flask --app run refresh-weather          every 6 hours   weather for all active farms + alerts
flask --app run generate-alerts          daily 06:00     low stock, expiring inputs, overdue tasks, harvest reminders
flask --app run purge-expired-tokens     daily           revoked/expired token cleanup
scripts/backup_db.sh                     daily           database + uploads backup (14-day retention)
```
Ready-made lines: `deploy/crontab.example`.

## 11. Testing
```bash
export TEST_ADMIN_USER=root TEST_ADMIN_PASSWORD=...     # account that may CREATE DATABASE / USER
pytest -q                                               # 139 tests, ~2.5 minutes, throw-away database
```
Postman/Insomnia: import `postman/FMS.postman_collection.json` and run it top to bottom on an empty database. Full guide with the Phase 4 sample requests, role-restriction, negative-inventory, invalid-harvest, duplicate and cross-farm tests: `docs/TESTING_GUIDE.md`.

## 12. Documentation
| File | Content |
|---|---|
| `docs/ENDPOINTS.md` | all 171 endpoints (generated) |
| `docs/API_BATCH1..5.md` | per-endpoint reference with real examples |
| `docs/DATABASE_DESIGN.md`, `ERD.md`, `ERD_full.png/svg` | schema design, relationships, review, ERD |
| `docs/ACCOUNTING_MODEL.md` | how costs, revenue and profit are computed without double counting |
| `docs/PHASE2_ARCHITECTURE.md` | request lifecycle, authentication, authorisation, error handling, transactions |
| `docs/RBAC_MATRIX.md` | every permission per role |
| `docs/TESTING_GUIDE.md` | testing instructions |
| `docs/ASSUMPTIONS.md` | assumptions, configurable defaults and items to review |
| `database/CHANGELOG.md` | schema versions and upgrade statements |

## 13. Backup and restore
```bash
MYSQL_OPTS="--defaults-extra-file=$HOME/.fms-backup.cnf" BACKUP_DIR=/var/backups/fms ./scripts/backup_db.sh
MYSQL_OPTS="--defaults-extra-file=$HOME/.fms-backup.cnf" ./scripts/restore_db.sh /var/backups/fms/farm_management_<stamp>.sql.gz farm_management_restore
```
The backup is a consistent snapshot (`--single-transaction`, routines, triggers) plus a tarball of `uploads/`; the restore script refuses to overwrite the live database unless `FORCE=yes`. Test a restore into a scratch database regularly.

## 14. Production checklist
- [ ] Strong, distinct `SECRET_KEY` and `JWT_SECRET_KEY`; `.env` readable only by the service user
- [ ] `FLASK_ENV=production`, `CORS_ORIGINS` set to the real frontend, `TRUST_PROXY=true` behind nginx
- [ ] HTTPS in front (see `deploy/nginx.conf.example`); gunicorn bound to localhost (`deploy/fms.service.example`)
- [ ] MySQL application user with DML rights only; separate backup user
- [ ] `RATELIMIT_STORAGE_URI=redis://...` if running more than one worker
- [ ] Cron jobs installed (section 10); backup and restore tested
- [ ] SMTP configured if password-reset e-mail is wanted
- [ ] `uploads/` on persistent storage and included in backups
- [ ] Weather refresh tested once on the live server; seeded agronomic content reviewed by an agronomist

## 15. Security summary
Werkzeug-hashed passwords - JWT access/refresh tokens with revocation, rotation and reuse detection - login lockout and rate limiting - same answer for unknown user and wrong password - role and farm checks on the server for every endpoint - parameterised SQL only (identifiers whitelisted) - input validation with whitelisted fields - strict CORS - security headers - uploads checked by content signature with server-generated names and safe download headers - spreadsheet-formula injection neutralised in exports - audit log of every important change and every export (no secrets stored) - generic 500 errors - secrets only in the environment - production start refused on weak configuration.

## 16. Troubleshooting
| Symptom | Cause / fix |
|---|---|
| `Invalid configuration: SECRET_KEY must be ...` | fill `.env` (32+ random characters; JWT key different) |
| `syntax error near DELIMITER` when loading the schema | load with the `mysql` CLI, not a GUI or Python driver |
| `DEFAULT (UUID())` syntax error | MySQL older than 8.0.13 (8.0.16+ required) |
| 503 "Service temporarily unavailable" / health says database unavailable | wrong `DB_*` values, MySQL down, or the account lacks rights |
| 401 "Token has expired" | call `/auth/refresh`; if that fails, log in again |
| 403 "You must change your password" | new or reset account: call `/auth/change-password` |
| 403 "Account temporarily locked" | too many wrong passwords; wait `LOGIN_LOCK_MINUTES` |
| 429 on login | rate limit; use Redis storage with several workers; set `TRUST_PROXY=true` behind nginx |
| 403 "You do not have access to this farm" | the user is not assigned to the farm (owner: `POST /farms/{id}/users`) |
| 422 "Insufficient stock ..." on approval | receive stock first; the whole approval is refused and nothing changes |
| 422 "Pre-harvest interval not elapsed" | the date is inside a chemical treatment's interval; harvest on/after the stated date |
| 503 "No weather data is available yet" | farm has no GPS point or the provider could not be reached; `POST /weather/refresh/{farm_id}` |
| 422 "The report has more than N rows" | narrow with farm/crop/cycle/date filters, or raise `MAX_REPORT_ROWS` |
| Excel shows garbled characters in CSV | open via *Data > From Text/CSV* with UTF-8, or use the XLSX export |
| `flask: command not found` | activate the venv or use `python -m flask --app run ...` |
| Tests fail at set-up | `TEST_ADMIN_USER/PASSWORD` must be able to create databases and users; MySQL must be running |
