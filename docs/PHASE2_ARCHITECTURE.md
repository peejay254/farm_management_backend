# Phase 2 - Backend foundation

## Request lifecycle
```
HTTP request
  -> Flask-CORS (allow-listed origins only) -> Flask-Limiter (auth endpoints)
  -> @jwt_required         verifies signature/expiry/type, checks blocklist, re-loads the user from MySQL (status, role)
  -> @permission_required  system-level permission  (e.g. users.create)           [middleware/permissions.py]
  -> require_farm_permission / require_entity_permission / farm_scope_sql
                           farm-level permission and data scoping                  [middleware/permissions.py]
  -> validate(body, schema)  whitelist + type + range validation                   [utils/validators.py]
  -> with transaction():   fetch_one / execute (parameterised SQL) + log_audit     [database/db_helpers.py]
  -> success(...) / created(...) JSON envelope; any exception -> central handler  [utils/responses.py]
```

## Authentication
| Item | Behaviour |
|---|---|
| Access token | JWT HS256, 30 min (configurable), claims: sub, jti, type=access, iss |
| Refresh token | JWT, 7 days, **stored hashed** in `refresh_tokens`; rotated on every use; replaying an old one revokes all sessions of the user |
| Logout | access token jti goes to `token_blocklist` until it expires; refresh token(s) revoked |
| Passwords | Werkzeug (scrypt) hash; policy: >= 8 chars, upper, lower, digit, no username/email name |
| Lockout | 5 failed logins -> locked 15 min (configurable); every attempt audited |
| Enumeration | unknown user and wrong password return the identical 401 and burn the same hashing time |
| Forced change | owner-created / reset accounts have `must_change_password=1`: only profile, change-password, logout work until changed |
| Rate limiting | `/auth/login` and `/auth/refresh`: 10/min per IP (configurable; use Redis storage with several workers) |
| Algorithm confusion | only HS256 accepted; `alg: none` and wrong-key tokens are rejected (tested) |

## Authorisation model
* **System role** `users.role_id` decides global actions (create users, settings).
* **Farm role**: owner of the farm -> OWNER; otherwise `farm_users.role_id` (ACTIVE assignments on ACTIVE farms). No link = no access (403).
* **Role rule (decision 1)**: `farm_users.role_id` must equal the user's system role. The API (Phase 3, `POST /farms/{id}/users`) rejects a mismatch; only the owner may assign.
* Record endpoints authorise against the farm the **record** belongs to (`resolve_farm_id`), never a client-supplied farm id.
* List endpoints are filtered with `requested_farm_scope()` / `farm_scope_sql()`; asking for a farm outside the scope is an explicit 403, and a role that does not hold the permission at all (e.g. an agronomist asking for inventory) gets 403 rather than an empty list.
* The full matrix is in `RBAC_MATRIX.md`.

## Error handling
All errors use `{"success": false, "message": "...", "errors": [...]}`.
MySQL errors are translated: duplicate key -> 409, FK/CHECK/trigger violation -> 422 with a friendly message (e.g. "Insufficient stock..."), DB down -> 503, anything else -> generic 500 (details only in the server log).

## Transactions
`transaction()` is a context manager: all statements commit together or roll back together; nested use joins the outer transaction; a connection closed mid-transaction is rolled back. Inventory movements (Phase 3) will use `SELECT ... FOR UPDATE` inside it.

## Notes
* One PyMySQL connection per request (simple, matches the reference app). For heavy load add `DBUtils.PooledDB` inside `connection.py` without touching the callers.
* Decimals are sent to JSON as numbers (floats) for React chart libraries; all money arithmetic stays in SQL / `Decimal`.
* `TRUST_PROXY=true` is required behind nginx/ELB so rate limiting and audit logs see the real client IP; leave it false otherwise (headers could be spoofed).
