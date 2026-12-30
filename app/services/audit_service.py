"""Audit trail: who did what, to which record, with before/after values. Call inside the same transaction as the change."""
import json

from flask import g, request, has_request_context

from app.database.db_helpers import execute

_SENSITIVE = {"password", "password_hash", "current_password", "new_password", "token", "token_hash",
              "access_token", "refresh_token", "reset_token"}


def _clean(value):
    if value is None:
        return None
    if isinstance(value, dict):
        value = {k: ("***" if k in _SENSITIVE else v) for k, v in value.items()}
    return json.dumps(value, default=str)


def log_audit(action, module_name, record_id=None, previous=None, new=None, farm_id=None, user_id=None):
    """action: CREATE UPDATE DELETE RESTORE APPROVE REJECT LOGIN LOGOUT LOGIN_FAILED PASSWORD_CHANGE PASSWORD_RESET
    STOCK_ADJUSTMENT ROLE_CHANGE STATUS_CHANGE EXPORT"""
    if user_id is None and "current_user" in g:
        user_id = g.current_user["user_id"]
    ip = ua = None
    if has_request_context():
        ip = request.remote_addr
        ua = (request.headers.get("User-Agent") or "")[:255] or None
    execute(
        "INSERT INTO audit_logs (user_id, farm_id, action, module_name, record_id, previous_values, new_values, ip_address, user_agent) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (user_id, farm_id, action, module_name, str(record_id) if record_id else None, _clean(previous), _clean(new), ip, ua),
    )
