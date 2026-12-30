# Changelog

## 1.1 (frontend follow-ups)

* **Profile photo can be displayed.** `GET /api/v1/auth/profile/photo` streams the signed-in user's own photo. `POST /auth/profile/photo` now also returns `file_id` and `url` and replaces (soft-deletes) the previous photo. `GET /auth/profile` returns `profile_photo_url` (null when there is no photo).
* **Agronomists can choose inputs on production records.** New `GET /api/v1/inventory/lookup`: a read-only picker (ACTIVE items only; name, brand, unit, category, quantity in store, low-stock flag). It never returns costs, stock value, suppliers or movements, and the full inventory screens stay closed to agronomists. Allowed on farms where the caller has `inventory.view` or `production.create`. Stock is still only deducted when an administrator approves the record.
* Tests: 4 new (`tests/test_followups.py`), 139 in total. On MariaDB one MySQL-specific error-message test differs (`test_mysql_error_translation`); the suite is validated against MySQL 8.
