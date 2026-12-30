"""User management (OWNER only). Public registration does not exist: the owner creates every account."""
from flask import Blueprint, g
from werkzeug.security import generate_password_hash

from app.database.db_helpers import execute, fetch_all, fetch_one, in_clause, insert_row, like_pattern, new_uuid, paginate, transaction
from app.middleware.authentication import jwt_required, revoke_all_refresh_tokens
from app.middleware.permissions import permission_required, require_farm_permission, role_id_by_name
from app.models.database_models import ACCOUNT_STATUSES, ASSIGNABLE_ROLES
from app.services.audit_service import log_audit
from app.services.user_service import MANAGED_SQL, generate_temp_password, get_managed_user, managed_params, present_user
from app.utils.responses import Conflict, created, success, BadRequest
from app.utils.validators import get_json_body, parse_enum_arg, validate, validate_password, validate_uuid_arg
from flask import request

bp = Blueprint("users", __name__, url_prefix="/api/v1/users")

CREATE_SCHEMA = {
    "full_name": {"type": "str", "required": True, "max": 150},
    "username": {"type": "username", "required": True},
    "email": {"type": "email", "required": True, "max": 190},
    "phone_number": {"type": "phone"},
    "role": {"type": "enum", "required": True, "choices": list(ASSIGNABLE_ROLES)},
    "temporary_password": {"type": "str", "max": 128, "strip": False},
    "farm_ids": {"type": "uuid_list", "max": 50},
}


@bp.post("")
@jwt_required
@permission_required("users.create")
def create_user():
    """POST /api/v1/users   (OWNER)
    Body: {"full_name","username","email","phone_number"?,"role":"ADMIN|AGRONOMIST","temporary_password"?,"farm_ids"?:[...]}
    If no temporary_password is sent one is generated and returned ONCE in the response. The user must change it at first login."""
    data = validate(get_json_body(), CREATE_SCHEMA)
    if fetch_one("SELECT 1 AS x FROM users WHERE username = %s OR email = %s", (data["username"], data["email"])):
        raise Conflict("A user with that username or e-mail already exists")
    generated = "temporary_password" not in data or not data["temporary_password"]
    password = generate_temp_password() if generated else validate_password(data["temporary_password"], data["username"], data["email"])
    farm_ids = data.get("farm_ids") or []
    for fid in farm_ids:
        require_farm_permission(fid, "farms.assign_users")        # owner may only assign to farms they own
    uid, rid = new_uuid(), role_id_by_name(data["role"])
    me = g.current_user["user_id"]
    with transaction():
        insert_row("users", {"user_id": uid, "full_name": data["full_name"], "username": data["username"], "email": data["email"],
                             "phone_number": data.get("phone_number"), "password_hash": generate_password_hash(password), "role_id": rid,
                             "account_status": "ACTIVE", "must_change_password": 1, "created_by": me})
        for fid in farm_ids:
            execute("INSERT INTO farm_users (farm_id, user_id, role_id, assigned_by) VALUES (%s,%s,%s,%s)", (fid, uid, rid, me))
            log_audit("CREATE", "farm_users", uid, new={"farm_id": fid, "role": data["role"]}, farm_id=fid)
        log_audit("CREATE", "users", uid, new={"username": data["username"], "email": data["email"], "role": data["role"], "farm_ids": farm_ids})
    out = present_user(get_managed_user(uid))
    out["farm_ids"] = farm_ids
    if generated:
        out["temporary_password"] = password
        out["temporary_password_note"] = "Shown once. Share it securely; the user must change it at first login."
    return created(out, "User created successfully")


@bp.get("")
@jwt_required
@permission_required("users.view")
def list_users():
    """GET /api/v1/users?role=&status=&farm_id=&q=&page=&per_page=&sort_by=full_name|username|created_at|last_login|status&sort_dir="""
    where, params = ["u.deleted_at IS NULL", "r.role_name <> 'OWNER'", "u.user_id <> %s", MANAGED_SQL], [g.current_user["user_id"]] + managed_params()
    if request.args.get("role"):
        where.append("r.role_name = %s"); params.append(parse_enum_arg("role", ASSIGNABLE_ROLES))
    if request.args.get("status"):
        where.append("u.account_status = %s"); params.append(parse_enum_arg("status", ACCOUNT_STATUSES))
    if request.args.get("farm_id"):
        fid = validate_uuid_arg(request.args["farm_id"], "farm_id")
        require_farm_permission(fid, "users.view")
        where.append("EXISTS (SELECT 1 FROM farm_users x WHERE x.user_id = u.user_id AND x.farm_id = %s AND x.status = 'ACTIVE')"); params.append(fid)
    if request.args.get("q"):
        like = like_pattern(request.args["q"][:100])
        where.append("(u.full_name LIKE %s OR u.username LIKE %s OR u.email LIKE %s)"); params += [like, like, like]
    sql = ("SELECT u.user_id, u.full_name, u.username, u.email, u.phone_number, r.role_name AS role, u.account_status, u.last_login, u.created_at, "
           "(SELECT COUNT(*) FROM farm_users fx WHERE fx.user_id = u.user_id AND fx.status = 'ACTIVE') AS farms_count "
           "FROM users u JOIN roles r ON r.role_id = u.role_id WHERE " + " AND ".join(where))
    items, meta = paginate(sql, params, {"full_name": "u.full_name", "username": "u.username", "created_at": "u.created_at",
                                         "last_login": "u.last_login", "status": "u.account_status"}, "full_name", "u.user_id")
    return success(items, "Users retrieved", meta=meta)


@bp.get("/<user_id>")
@jwt_required
@permission_required("users.view")
def get_user(user_id):
    """GET /api/v1/users/{user_id}  -> user + farm assignments (only on farms the owner owns)"""
    u = get_managed_user(user_id)
    out = present_user(u)
    out["farms"] = fetch_all(
        "SELECT f.farm_id, f.farm_name, f.farm_code, fu.status, r.role_name AS role, fu.assigned_at FROM farm_users fu "
        "JOIN farms f ON f.farm_id = fu.farm_id JOIN roles r ON r.role_id = fu.role_id "
        "WHERE fu.user_id = %s AND f.owner_user_id = %s AND f.deleted_at IS NULL ORDER BY f.farm_name", (u["user_id"], g.current_user["user_id"]))
    return success(out, "User retrieved")


@bp.put("/<user_id>")
@jwt_required
@permission_required("users.update")
def update_user(user_id):
    """PUT /api/v1/users/{user_id}  body: any of full_name, email, phone_number  (role / status / password have their own endpoints)"""
    u = get_managed_user(user_id)
    data = validate(get_json_body(), {"full_name": {"type": "str", "required": True, "max": 150},
                                      "email": {"type": "email", "required": True, "max": 190}, "phone_number": {"type": "phone"}}, partial=True)
    if not data:
        raise BadRequest("Nothing to update")
    if "email" in data and fetch_one("SELECT 1 AS x FROM users WHERE email = %s AND user_id <> %s", (data["email"], u["user_id"])):
        raise Conflict("That e-mail address is already in use")
    with transaction():
        execute("UPDATE users SET " + ", ".join(f"{k} = %s" for k in data) + " WHERE user_id = %s", list(data.values()) + [u["user_id"]])
        log_audit("UPDATE", "users", u["user_id"], previous={k: u[k] for k in data}, new=data)
    return success(present_user(get_managed_user(user_id)), "User updated")


@bp.patch("/<user_id>/status")
@jwt_required
@permission_required("users.change_status")
def change_status(user_id):
    """PATCH /api/v1/users/{user_id}/status  body: {"status": "ACTIVE|INACTIVE|SUSPENDED", "reason"?: "..."}
    Takes effect immediately: a deactivated user's existing tokens stop working on their next request."""
    u = get_managed_user(user_id)
    data = validate(get_json_body(), {"status": {"type": "enum", "required": True, "choices": ["ACTIVE", "INACTIVE", "SUSPENDED"]},
                                      "reason": {"type": "str", "max": 255}})
    with transaction():
        execute("UPDATE users SET account_status = %s, failed_login_attempts = 0, locked_until = NULL WHERE user_id = %s", (data["status"], u["user_id"]))
        if data["status"] != "ACTIVE":
            revoke_all_refresh_tokens(u["user_id"])
        log_audit("STATUS_CHANGE", "users", u["user_id"], previous={"account_status": u["account_status"]},
                  new={"account_status": data["status"], "reason": data.get("reason")})
    return success(present_user(get_managed_user(user_id)), f"User status set to {data['status']}")


@bp.put("/<user_id>/role")
@jwt_required
@permission_required("users.assign_role")
def change_role(user_id):
    """PUT /api/v1/users/{user_id}/role  body: {"role": "ADMIN|AGRONOMIST"}
    Keeps the role rule: the user's role on every one of the owner's farms is updated to match."""
    u = get_managed_user(user_id)
    data = validate(get_json_body(), {"role": {"type": "enum", "required": True, "choices": list(ASSIGNABLE_ROLES)}})
    if data["role"] != u["role_name"]:
        rid = role_id_by_name(data["role"])
        with transaction():
            execute("UPDATE users SET role_id = %s WHERE user_id = %s", (rid, u["user_id"]))
            execute("UPDATE farm_users fu JOIN farms f ON f.farm_id = fu.farm_id SET fu.role_id = %s "
                    "WHERE fu.user_id = %s AND f.owner_user_id = %s", (rid, u["user_id"], g.current_user["user_id"]))
            log_audit("ROLE_CHANGE", "users", u["user_id"], previous={"role": u["role_name"]}, new={"role": data["role"]})
    return success(present_user(get_managed_user(user_id)), "User role updated")


@bp.post("/<user_id>/reset-password")
@jwt_required
@permission_required("users.reset_password")
def reset_user_password(user_id):
    """POST /api/v1/users/{user_id}/reset-password  (OWNER) -> generates a temporary password (returned once);
    the user is signed out everywhere and must change it at next login."""
    u = get_managed_user(user_id)
    password = generate_temp_password()
    with transaction():
        execute("UPDATE users SET password_hash = %s, must_change_password = 1, failed_login_attempts = 0, locked_until = NULL WHERE user_id = %s",
                (generate_password_hash(password), u["user_id"]))
        revoke_all_refresh_tokens(u["user_id"])
        log_audit("PASSWORD_RESET", "users", u["user_id"], new={"by": "owner"})
    return success({"user_id": u["user_id"], "temporary_password": password,
                    "temporary_password_note": "Shown once. The user must change it at next login."}, "Password reset")
