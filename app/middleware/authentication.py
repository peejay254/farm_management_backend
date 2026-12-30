"""JWT authentication: short-lived access tokens, rotating refresh tokens, logout revocation.

* Access token  : JWT, type=access,  default 30 min. Revocable through token_blocklist (jti).
* Refresh token : JWT, type=refresh, default 7 days. Its SHA-256 is stored in refresh_tokens, so it can be revoked.
                  Every refresh ROTATES the token; re-use of an already-rotated token revokes the whole session family.
The authoritative user/role/status is always re-read from MySQL, never trusted from token claims.
"""
import hashlib
import uuid
from datetime import datetime, timezone
from functools import wraps

import jwt
from flask import current_app, g, request

from app.database.db_helpers import fetch_one, execute
from app.utils.responses import Unauthorized, Forbidden

ISSUER = "fms"


def hash_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _encode(user_id, token_type, ttl):
    now = datetime.now(timezone.utc)
    payload = {"sub": user_id, "type": token_type, "jti": str(uuid.uuid4()), "iat": now, "exp": now + ttl, "iss": ISSUER}
    token = jwt.encode(payload, current_app.config["JWT_SECRET_KEY"], algorithm=current_app.config["JWT_ALGORITHM"])
    return token, payload


def decode_token(token, expected_type):
    try:
        payload = jwt.decode(token, current_app.config["JWT_SECRET_KEY"], algorithms=[current_app.config["JWT_ALGORITHM"]],
                             issuer=ISSUER, options={"require": ["exp", "iat", "sub", "jti", "type"]})
    except jwt.ExpiredSignatureError:
        raise Unauthorized("Token has expired")
    except jwt.InvalidTokenError:
        raise Unauthorized("Invalid token")
    if payload.get("type") != expected_type:
        raise Unauthorized("Invalid token type")
    return payload


def issue_token_pair(user_id):
    """Create an access + refresh token and persist the refresh token hash."""
    cfg = current_app.config
    access, _ = _encode(user_id, "access", cfg["JWT_ACCESS_TTL"])
    refresh, rp = _encode(user_id, "refresh", cfg["JWT_REFRESH_TTL"])
    execute(
        "INSERT INTO refresh_tokens (token_id, user_id, token_hash, expires_at, ip_address, user_agent) "
        "VALUES (%s, %s, %s, NOW() + INTERVAL %s SECOND, %s, %s)",
        (rp["jti"], user_id, hash_token(refresh), int(cfg["JWT_REFRESH_TTL"].total_seconds()),
         request.remote_addr, (request.headers.get("User-Agent") or "")[:255] or None),
    )
    return {"access_token": access, "refresh_token": refresh, "token_type": "Bearer",
            "expires_in": int(cfg["JWT_ACCESS_TTL"].total_seconds())}


def revoke_access_token(payload):
    """Blocklist an access token until it would have expired anyway."""
    seconds = max(int(payload["exp"] - datetime.now(timezone.utc).timestamp()), 1)
    execute("INSERT IGNORE INTO token_blocklist (jti, user_id, expires_at) VALUES (%s, %s, NOW() + INTERVAL %s SECOND)",
            (payload["jti"], payload["sub"], seconds))


def revoke_all_refresh_tokens(user_id):
    execute("UPDATE refresh_tokens SET revoked_at = NOW() WHERE user_id = %s AND revoked_at IS NULL", (user_id,))


def _bearer_token():
    header = request.headers.get("Authorization", "")
    parts = header.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise Unauthorized("Authentication required: send 'Authorization: Bearer <token>'")
    return parts[1]


def load_user(user_id):
    return fetch_one(
        "SELECT u.user_id, u.full_name, u.username, u.email, u.phone_number, u.profile_photo, u.role_id, r.role_name, "
        "       u.account_status, u.must_change_password, u.last_login, u.deleted_at "
        "  FROM users u JOIN roles r ON r.role_id = u.role_id WHERE u.user_id = %s", (user_id,))


def jwt_required(fn=None, *, allow_pending_password=False):
    """Protect an endpoint. Sets g.current_user (dict) and g.jwt_payload.
    allow_pending_password=True is only for profile / change-password / logout."""
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            payload = decode_token(_bearer_token(), "access")
            if fetch_one("SELECT 1 AS x FROM token_blocklist WHERE jti = %s", (payload["jti"],)):
                raise Unauthorized("Token has been revoked")
            user = load_user(payload["sub"])
            if not user or user["deleted_at"]:
                raise Unauthorized("Account not found")
            if user["account_status"] != "ACTIVE":
                raise Forbidden("Your account is not active. Contact the farm owner")
            if user["must_change_password"] and not allow_pending_password:
                raise Forbidden("You must change your password before using the system")
            user.pop("deleted_at", None)
            g.current_user = user
            g.jwt_payload = payload
            return f(*args, **kwargs)
        return wrapper
    return decorator(fn) if fn else decorator


def current_user():
    return g.current_user
