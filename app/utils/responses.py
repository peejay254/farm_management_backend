"""Standard JSON envelope and centralised error handling.

Success: {"success": true,  "message": "...", "data": ..., "meta": {...optional}}
Failure: {"success": false, "message": "...", "errors": [...]}
"""
import re
import logging
from decimal import Decimal
from datetime import date, datetime, timedelta

import pymysql
from flask import jsonify
from flask.json.provider import DefaultJSONProvider
from werkzeug.exceptions import HTTPException

log = logging.getLogger("fms")


# ------------------------------------------------------------------ JSON encoding
def _json_default(o):
    if isinstance(o, Decimal):
        return float(o)                       # DECIMAL(14,2/3) fits a float exactly enough for display; maths stay in SQL/Decimal
    if isinstance(o, (datetime, date)):
        return o.isoformat()
    if isinstance(o, timedelta):
        return o.total_seconds()
    if isinstance(o, (set, frozenset)):
        return sorted(o)
    if isinstance(o, bytes):
        return o.decode("utf-8", "replace")
    return DefaultJSONProvider.default(o)


class FMSJSONProvider(DefaultJSONProvider):
    default = staticmethod(_json_default)
    ensure_ascii = False
    sort_keys = False


# ------------------------------------------------------------------ envelope helpers
def success(data=None, message="Request successful", status=200, meta=None):
    body = {"success": True, "message": message, "data": data}
    if meta is not None:
        body["meta"] = meta
    return jsonify(body), status


def created(data=None, message="Record created successfully"):
    return success(data, message, 201)


def error(message, status=400, errors=None):
    return jsonify({"success": False, "message": message, "errors": errors or []}), status


# ------------------------------------------------------------------ exceptions
class APIError(Exception):
    status_code = 400
    default_message = "Invalid request"

    def __init__(self, message=None, errors=None, status_code=None):
        super().__init__(message or self.default_message)
        self.message = message or self.default_message
        self.errors = errors or []
        if status_code:
            self.status_code = status_code


class BadRequest(APIError):
    status_code, default_message = 400, "Invalid request"


class Unauthorized(APIError):
    status_code, default_message = 401, "Authentication required"


class Forbidden(APIError):
    status_code, default_message = 403, "Permission denied"


class NotFound(APIError):
    status_code, default_message = 404, "Record not found"


class Conflict(APIError):
    status_code, default_message = 409, "Conflict with existing data"


class ValidationError(APIError):
    status_code, default_message = 422, "Validation failed"


# ------------------------------------------------------------------ MySQL error translation
# Friendly text for database-level business rules (see schema.sql). Keys are constraint / trigger names.
CONSTRAINT_MESSAGES = {
    "ck_item_qty": "Insufficient stock: this would make the inventory balance negative",
    "ck_it_qty": "Transaction quantity must be greater than zero",
    "ck_it_sign": "Transaction quantity direction does not match the transaction type",
    "ck_it_adjust": "A stock adjustment needs an approver and a reason",
    "ck_it_transfer": "A stock transfer needs a destination farm",
    "ck_hr_grades": "Grade A + B + C + rejected quantities cannot exceed the quantity harvested",
    "ck_hr_qty": "Harvest quantity must be greater than zero",
    "ck_hs_qty": "Sale quantity must be greater than zero",
    "ck_fe_type": "DIRECT expenses require a production cycle; OVERHEAD expenses must not have one",
    "ck_fe_amount": "Expense amount must be greater than zero",
    "ck_rev_crop": "A crop-sale revenue entry must be linked to a sale, harvest and production cycle",
    "ck_scout_conf": "A confirmed finding needs the confirming user and time",
    "ck_scout_plants": "Affected plants cannot exceed plants inspected",
    "ck_cycle_dates": "Expected harvest date cannot be before planting date",
    "ck_cycle_area": "Planted area must be greater than zero",
    "fk_cycle_block_farm": "The block does not belong to the selected farm",
    "fk_hr_cycle_crop": "The harvest crop does not match the production cycle's crop",
    "fk_hs_harvest": "The sale unit does not match the harvest unit",
}


def _constraint_name(msg):
    m = re.search(r"[Cc]onstraint [`']?(?:[\w]+\.)?`?([a-z0-9_]+)`?['`]? ", msg or "")
    return m.group(1) if m else None


def translate_mysql_error(e):
    """Map a PyMySQL error to (status, message). Never exposes SQL text or credentials."""
    code = e.args[0] if e.args and isinstance(e.args[0], int) else None
    msg = e.args[1] if len(e.args) > 1 else str(e)
    cname = _constraint_name(msg)
    if code == 1062:
        return 409, "A record with the same unique value already exists"
    if code in (1451,):
        return 409, "This record is in use by other records and cannot be changed or removed"
    if code in (1452,):
        return 422, CONSTRAINT_MESSAGES.get(cname, "A referenced record does not exist or belongs to a different farm/crop")
    if code in (3819, 4025):
        return 422, CONSTRAINT_MESSAGES.get(cname, "The data violates a business rule")
    if code == 1644:                          # SIGNAL from our own triggers: message text is ours and safe to show
        return 422, msg
    if code in (1406, 1264, 1265, 1366, 1292, 1048):
        return 422, "One or more values are invalid or too long"
    return None, None


def register_error_handlers(app):
    @app.errorhandler(APIError)
    def _api_error(e):
        return error(e.message, e.status_code, e.errors)

    @app.errorhandler(HTTPException)
    def _http_error(e):
        names = {400: "Invalid request", 401: "Authentication required", 403: "Permission denied", 404: "Resource not found",
                 405: "Method not allowed", 413: "Uploaded data is too large", 415: "Unsupported media type",
                 429: "Too many requests. Please slow down and try again later"}
        return error(names.get(e.code, e.name), e.code or 500)

    @app.errorhandler(pymysql.err.MySQLError)
    def _mysql_error(e):
        status, message = translate_mysql_error(e)
        if status:
            return error(message, status)
        if isinstance(e, (pymysql.err.OperationalError, pymysql.err.InterfaceError)) and e.args and e.args[0] in (2003, 2006, 2013, 1045, 1049):
            log.error("Database unavailable: %s", e.args)
            return error("Service temporarily unavailable", 503)
        log.exception("Unhandled database error")
        return error("Internal server error", 500)

    @app.errorhandler(Exception)
    def _unhandled(e):
        log.exception("Unhandled exception")
        return error("Internal server error", 500)
