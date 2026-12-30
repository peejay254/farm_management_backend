"""User-management rules shared by the user and farm routes."""
import secrets
import string

from flask import g

from app.database.db_helpers import fetch_one
from app.middleware.permissions import role_id_by_name
from app.utils.responses import Forbidden, NotFound
from app.utils.validators import validate_uuid_arg

_SYMBOLS = "!@#$%&*?"


def generate_temp_password(length=14):
    """Random password that satisfies the password policy."""
    alphabet = string.ascii_letters + string.digits + _SYMBOLS
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(length))
        if (any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw)
                and any(c in _SYMBOLS for c in pw)):
            return pw


# A user is "managed" by an owner if the owner created the account or the user works on one of the owner's farms.
MANAGED_SQL = ("(u.created_by = %s OR EXISTS (SELECT 1 FROM farm_users fu JOIN farms f ON f.farm_id = fu.farm_id "
               "WHERE fu.user_id = u.user_id AND f.owner_user_id = %s))")


def managed_params():
    uid = g.current_user["user_id"]
    return [uid, uid]


def get_managed_user(user_id, allow_self=False):
    """Fetch a non-owner user the signed-in owner manages. Unknown or out-of-scope ids -> 404 (no existence leak)."""
    uid = validate_uuid_arg(user_id, "user_id")
    if uid == g.current_user["user_id"] and not allow_self:
        raise Forbidden("You cannot perform this action on your own account")
    row = fetch_one(
        "SELECT u.user_id, u.full_name, u.username, u.email, u.phone_number, u.profile_photo, u.role_id, r.role_name, "
        "       u.account_status, u.must_change_password, u.last_login, u.created_at, u.created_by "
        f"  FROM users u JOIN roles r ON r.role_id = u.role_id WHERE u.user_id = %s AND u.deleted_at IS NULL "
        f"   AND r.role_name <> 'OWNER' AND {MANAGED_SQL}", [uid] + managed_params())
    if not row:
        raise NotFound("User not found")
    return row


def present_user(u):
    return {"user_id": u["user_id"], "full_name": u["full_name"], "username": u["username"], "email": u["email"],
            "phone_number": u["phone_number"], "profile_photo": u["profile_photo"], "role": u["role_name"],
            "account_status": u["account_status"], "must_change_password": bool(u["must_change_password"]),
            "last_login": u["last_login"], "created_at": u["created_at"]}


def role_id_for(role_name):
    return role_id_by_name(role_name)
