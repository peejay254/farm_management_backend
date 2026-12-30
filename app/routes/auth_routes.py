"""Authentication endpoints (Phase 2 core): login, refresh, logout, profile, change-password.
forgot-password / reset-password / PUT profile are delivered with the rest of Module A in Phase 3."""
import mimetypes

from flask import Blueprint, current_app, g, request, send_file
from werkzeug.security import check_password_hash, generate_password_hash

from app.database.db_helpers import execute, fetch_one, fetch_all, transaction, in_clause
from app.extensions import limiter
from app.middleware.authentication import (jwt_required, decode_token, hash_token, issue_token_pair, load_user,
                                           revoke_access_token, revoke_all_refresh_tokens)
from app.middleware.permissions import permissions_for_role, user_farm_roles, role_name
from app.services.audit_service import log_audit
from app.utils.responses import success, Unauthorized, Forbidden, NotFound, ValidationError
from app.utils.validators import get_json_body, validate, validate_password

bp = Blueprint("auth", __name__, url_prefix="/api/v1/auth")
_auth_limit = limiter.limit(lambda: current_app.config["AUTH_RATE_LIMIT"])

PHOTO_URL = "/api/v1/auth/profile/photo"      # the signed-in user's own photo (no file id needed)
_dummy_hash = None


def _dummy():
    """Hash used to burn the same CPU time when the account does not exist (prevents user enumeration by timing)."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = generate_password_hash("not-a-real-password")
    return _dummy_hash


def public_user(u):
    return {"user_id": u["user_id"], "full_name": u["full_name"], "username": u["username"], "email": u["email"],
            "phone_number": u.get("phone_number"), "role": u["role_name"], "must_change_password": bool(u["must_change_password"])}


@bp.post("/login")
@_auth_limit
def login():
    """POST /api/v1/auth/login   (public, rate limited)   body: {"identifier": "<username or email>", "password": "..."}"""
    data = validate(get_json_body(), {
        "identifier": {"type": "str", "required": True, "max": 190},
        "password": {"type": "str", "required": True, "max": 128, "strip": False},
    })
    ident = data["identifier"]
    row = fetch_one(
        "SELECT user_id, password_hash, account_status, failed_login_attempts, (locked_until IS NOT NULL AND locked_until > NOW()) AS is_locked "
        "FROM users WHERE (username = %s OR email = %s) AND deleted_at IS NULL LIMIT 1", (ident, ident.lower()))
    if row and row["is_locked"]:
        raise Forbidden("Account temporarily locked after too many failed attempts. Try again later")

    ok = check_password_hash(row["password_hash"] if row else _dummy(), data["password"])
    if not row or not ok:
        if row:
            cfg = current_app.config
            with transaction():
                attempts = row["failed_login_attempts"] + 1
                if attempts >= cfg["LOGIN_MAX_ATTEMPTS"]:
                    execute("UPDATE users SET failed_login_attempts = 0, locked_until = NOW() + INTERVAL %s MINUTE WHERE user_id = %s",
                            (cfg["LOGIN_LOCK_MINUTES"], row["user_id"]))
                else:
                    execute("UPDATE users SET failed_login_attempts = %s WHERE user_id = %s", (attempts, row["user_id"]))
                log_audit("LOGIN_FAILED", "auth", row["user_id"], user_id=row["user_id"])
        raise Unauthorized("Invalid username/email or password")          # identical message for unknown user and wrong password

    if row["account_status"] != "ACTIVE":
        raise Forbidden("Your account is not active. Contact the farm owner")

    with transaction():
        execute("UPDATE users SET failed_login_attempts = 0, locked_until = NULL, last_login = NOW() WHERE user_id = %s", (row["user_id"],))
        tokens = issue_token_pair(row["user_id"])
        log_audit("LOGIN", "auth", row["user_id"], user_id=row["user_id"])
    user = load_user(row["user_id"])
    return success({**tokens, "user": public_user(user)}, "Login successful")


@bp.post("/refresh")
@_auth_limit
def refresh():
    """POST /api/v1/auth/refresh   body: {"refresh_token": "..."}  -> new access + refresh token (old refresh token is revoked)."""
    data = validate(get_json_body(), {"refresh_token": {"type": "str", "required": True, "max": 2000}})
    payload = decode_token(data["refresh_token"], "refresh")
    outcome, tokens = None, None
    with transaction():
        row = fetch_one("SELECT token_id, user_id, revoked_at, (expires_at > NOW()) AS still_valid FROM refresh_tokens "
                        "WHERE token_hash = %s FOR UPDATE", (hash_token(data["refresh_token"]),))
        if not row or row["user_id"] != payload["sub"]:
            outcome = "Invalid token"
        elif row["revoked_at"] is not None:
            revoke_all_refresh_tokens(row["user_id"])            # re-use of a rotated token => assume theft, kill the whole session family
            log_audit("LOGOUT", "auth", row["user_id"], new={"reason": "refresh token reuse detected"}, user_id=row["user_id"])
            outcome = "Token has been revoked"
        elif not row["still_valid"]:
            outcome = "Token has expired"
        else:
            user = load_user(row["user_id"])
            if not user or user["deleted_at"] or user["account_status"] != "ACTIVE":
                outcome = "Account is not active"
            else:
                execute("UPDATE refresh_tokens SET revoked_at = NOW() WHERE token_id = %s", (row["token_id"],))
                tokens = issue_token_pair(row["user_id"])
    if outcome:
        raise Unauthorized(outcome)
    return success(tokens, "Token refreshed")


@bp.post("/logout")
@jwt_required(allow_pending_password=True)
def logout():
    """POST /api/v1/auth/logout   Authorization: Bearer <access>   optional body: {"refresh_token": "..."}
    Revokes the access token; revokes the given refresh token (or ALL of the user's refresh tokens if none is given)."""
    body = request.get_json(silent=True) or {}
    rt = body.get("refresh_token") if isinstance(body, dict) else None
    uid = g.current_user["user_id"]
    with transaction():
        revoke_access_token(g.jwt_payload)
        if isinstance(rt, str) and rt:
            execute("UPDATE refresh_tokens SET revoked_at = NOW() WHERE token_hash = %s AND user_id = %s AND revoked_at IS NULL", (hash_token(rt), uid))
        else:
            revoke_all_refresh_tokens(uid)
        log_audit("LOGOUT", "auth", uid)
    return success(None, "Logged out successfully")


@bp.get("/profile")
@jwt_required(allow_pending_password=True)
def profile():
    """GET /api/v1/auth/profile  -> the signed-in user, their system permissions and the farms they can access."""
    u = g.current_user
    farm_roles = user_farm_roles()
    farms = []
    if farm_roles:
        marks, params = in_clause(farm_roles.keys())
        for f in fetch_all(f"SELECT farm_id, farm_name, farm_code FROM farms WHERE farm_id IN ({marks}) ORDER BY farm_name", params):
            f["role"] = role_name(farm_roles[f["farm_id"]])
            farms.append(f)
    data = public_user(u)
    data.update({"profile_photo": u["profile_photo"], "profile_photo_url": PHOTO_URL if u["profile_photo"] else None, "last_login": u["last_login"], "account_status": u["account_status"],
                 "permissions": sorted(permissions_for_role(u["role_id"])), "farms": farms})
    return success(data, "Profile retrieved")


@bp.put("/change-password")
@jwt_required(allow_pending_password=True)
def change_password():
    """PUT /api/v1/auth/change-password  body: {"current_password": "...", "new_password": "..."}
    Revokes every existing session and returns a fresh token pair."""
    data = validate(get_json_body(), {
        "current_password": {"type": "str", "required": True, "max": 128, "strip": False},
        "new_password": {"type": "str", "required": True, "max": 128, "strip": False},
    })
    u = g.current_user
    row = fetch_one("SELECT password_hash FROM users WHERE user_id = %s", (u["user_id"],))
    if not check_password_hash(row["password_hash"], data["current_password"]):
        raise ValidationError("Current password is incorrect", [{"field": "current_password", "message": "Incorrect password"}])
    if data["new_password"] == data["current_password"]:
        raise ValidationError("New password must be different", [{"field": "new_password", "message": "Choose a different password"}])
    validate_password(data["new_password"], u["username"], u["email"])
    with transaction():
        execute("UPDATE users SET password_hash = %s, must_change_password = 0 WHERE user_id = %s",
                (generate_password_hash(data["new_password"]), u["user_id"]))
        revoke_all_refresh_tokens(u["user_id"])
        revoke_access_token(g.jwt_payload)
        tokens = issue_token_pair(u["user_id"])
        log_audit("PASSWORD_CHANGE", "auth", u["user_id"])
    return success(tokens, "Password changed successfully")


# =====================================================================  Batch 1 additions
import hashlib
import secrets

from app.services.notification_service import deliver_password_reset
from app.utils.file_uploads import register_file, safe_path, save_upload
from app.utils.responses import BadRequest, Conflict


@bp.post("/forgot-password")
@_auth_limit
def forgot_password():
    """POST /api/v1/auth/forgot-password  body: {"email": "..."}   (public, rate limited)
    Always answers 200 with the same text, so it cannot be used to discover which e-mails have accounts."""
    data = validate(get_json_body(), {"email": {"type": "email", "required": True, "max": 190}})
    user = fetch_one("SELECT user_id, full_name, email FROM users WHERE email = %s AND account_status = 'ACTIVE' AND deleted_at IS NULL", (data["email"],))
    if user:
        token = secrets.token_urlsafe(32)
        with transaction():
            execute("UPDATE password_reset_tokens SET used_at = NOW() WHERE user_id = %s AND used_at IS NULL", (user["user_id"],))
            execute("INSERT INTO password_reset_tokens (user_id, token_hash, expires_at, requested_ip) VALUES (%s, %s, NOW() + INTERVAL %s MINUTE, %s)",
                    (user["user_id"], hashlib.sha256(token.encode()).hexdigest(), current_app.config["PASSWORD_RESET_TTL_MINUTES"], request.remote_addr))
            log_audit("PASSWORD_RESET", "auth", user["user_id"], new={"stage": "requested"}, user_id=user["user_id"])
        deliver_password_reset(user, token)
    return success(None, "If that e-mail belongs to an active account, a reset link has been sent")


@bp.post("/reset-password")
@_auth_limit
def reset_password():
    """POST /api/v1/auth/reset-password  body: {"token": "...", "new_password": "..."}   (public, rate limited)"""
    data = validate(get_json_body(), {
        "token": {"type": "str", "required": True, "max": 200},
        "new_password": {"type": "str", "required": True, "max": 128, "strip": False}})
    th = hashlib.sha256(data["token"].encode()).hexdigest()
    bad = None
    with transaction():
        row = fetch_one(
            "SELECT t.id, t.user_id, u.username, u.email, u.account_status FROM password_reset_tokens t JOIN users u ON u.user_id = t.user_id "
            "WHERE t.token_hash = %s AND t.used_at IS NULL AND t.expires_at > NOW() AND u.deleted_at IS NULL FOR UPDATE", (th,))
        if not row or row["account_status"] != "ACTIVE":
            bad = "Invalid or expired reset token"
        else:
            validate_password(data["new_password"], row["username"], row["email"])
            execute("UPDATE password_reset_tokens SET used_at = NOW() WHERE id = %s", (row["id"],))
            execute("UPDATE users SET password_hash = %s, must_change_password = 0, failed_login_attempts = 0, locked_until = NULL WHERE user_id = %s",
                    (generate_password_hash(data["new_password"]), row["user_id"]))
            revoke_all_refresh_tokens(row["user_id"])
            log_audit("PASSWORD_RESET", "auth", row["user_id"], new={"stage": "completed"}, user_id=row["user_id"])
    if bad:
        raise BadRequest(bad)
    return success(None, "Password has been reset. You can now sign in")


@bp.put("/profile")
@jwt_required(allow_pending_password=True)
def update_profile():
    """PUT /api/v1/auth/profile  body: any of {"full_name","phone_number","email"}. Role, status and username cannot be changed here."""
    u = g.current_user
    data = validate(get_json_body(), {
        "full_name": {"type": "str", "required": True, "max": 150},
        "phone_number": {"type": "phone"},
        "email": {"type": "email", "required": True, "max": 190}}, partial=True)
    if not data:
        raise BadRequest("Nothing to update")
    if "email" in data and fetch_one("SELECT 1 AS x FROM users WHERE email = %s AND user_id <> %s", (data["email"], u["user_id"])):
        raise Conflict("That e-mail address is already in use")
    with transaction():
        execute("UPDATE users SET " + ", ".join(f"{k} = %s" for k in data) + " WHERE user_id = %s", list(data.values()) + [u["user_id"]])
        log_audit("UPDATE", "auth.profile", u["user_id"], previous={k: u.get(k) for k in data}, new=data)
    return success(public_user(load_user(u["user_id"])), "Profile updated")


@bp.post("/profile/photo")
@jwt_required(allow_pending_password=True)
def upload_profile_photo():
    """POST /api/v1/auth/profile/photo  multipart/form-data, field 'photo' (jpg/png/webp, max MAX_UPLOAD_MB).
    Replaces the previous photo. Show it with GET /api/v1/auth/profile/photo (returned as `url`)."""
    u = g.current_user
    meta = save_upload(request.files.get("photo"), "profiles")
    with transaction():
        execute("UPDATE file_attachments SET deleted_at = NOW() WHERE entity_type = 'USER_PROFILE' AND entity_id = %s AND deleted_at IS NULL", (u["user_id"],))
        row = register_file(meta, "USER_PROFILE", u["user_id"], u["user_id"])
        execute("UPDATE users SET profile_photo = %s WHERE user_id = %s", (meta["file_path"], u["user_id"]))
        log_audit("UPDATE", "auth.profile", u["user_id"], new={"profile_photo": meta["file_path"]})
    return success({"profile_photo": meta["file_path"], "file_id": row["file_id"], "url": PHOTO_URL}, "Profile photo updated")


@bp.get("/profile/photo")
@jwt_required(allow_pending_password=True)
def get_profile_photo():
    """GET /api/v1/auth/profile/photo -> the signed-in user's own photo as an image (404 if none). Needs the Authorization header like every other call,
    so the web app fetches it as a blob rather than using a plain <img src>."""
    u = g.current_user
    f = fetch_one("SELECT file_path, mime_type, original_name FROM file_attachments WHERE entity_type = 'USER_PROFILE' AND entity_id = %s AND file_path = %s AND deleted_at IS NULL "
                  "ORDER BY created_at DESC LIMIT 1", (u["user_id"], u["profile_photo"] or ""))
    if not f:
        raise NotFound("You have not uploaded a profile photo")
    resp = send_file(safe_path(f["file_path"]), mimetype=f["mime_type"] or mimetypes.guess_type(f["file_path"])[0], as_attachment=False, download_name=f["original_name"])
    resp.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    resp.headers["Cache-Control"] = "private, no-cache"
    return resp
