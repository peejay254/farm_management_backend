"""Role-based access control + farm-level data scoping. Enforced on the API, never only in the frontend.

Two levels:
  1. System permission  (users.create ...)      -> @permission_required("users.create"), based on users.role_id
  2. Farm permission    (inventory.issue ...)   -> require_farm_permission(farm_id, "inventory.issue")
     Role on a farm:  owner of the farm -> OWNER;  otherwise the role stored in farm_users (status ACTIVE).
     A user with no link to a farm has NO access to it (403), whatever their role.

Typical record-level endpoint:
    farm_id = require_entity_permission("harvest", harvest_id, "harvest.update")
Typical list endpoint:
    clause, params = farm_scope_sql("c.farm_id", "cycles.view")      # -> "c.farm_id IN (%s,%s)"
"""
from functools import wraps

from flask import g, request

from app.database.db_helpers import fetch_all, fetch_one, in_clause, _ident
from app.models.database_models import FARM_SCOPED_ENTITIES, OWNER
from app.utils.responses import Forbidden, NotFound, BadRequest
from app.utils.validators import validate_uuid_arg


# ------------------------------------------------------------------ role / permission lookups (cached per request)
def _roles():
    if "_roles" not in g:
        g._roles = {r["role_id"]: r["role_name"] for r in fetch_all("SELECT role_id, role_name FROM roles")}
    return g._roles


def role_name(role_id):
    return _roles().get(role_id)


def role_id_by_name(name):
    for rid, n in _roles().items():
        if n == name:
            return rid
    raise RuntimeError(f"Role {name} is not seeded")


def permissions_for_role(role_id):
    cache = g.setdefault("_perms", {})
    if role_id not in cache:
        rows = fetch_all("SELECT p.permission_name FROM role_permissions rp JOIN permissions p ON p.permission_id = rp.permission_id "
                         "WHERE rp.role_id = %s", (role_id,))
        cache[role_id] = {r["permission_name"] for r in rows}
    return cache[role_id]


# ------------------------------------------------------------------ system-level checks
def has_system_permission(permission):
    return permission in permissions_for_role(g.current_user["role_id"])


def permission_required(*permissions, any_of=False):
    """Decorator: the user's SYSTEM role must hold all (or any_of) the permissions. Use after @jwt_required."""
    def decorator(f):
        @wraps(f)
        def wrapper(*a, **kw):
            held = permissions_for_role(g.current_user["role_id"])
            ok = any(p in held for p in permissions) if any_of else all(p in held for p in permissions)
            if not ok:
                raise Forbidden("You do not have permission to perform this action")
            return f(*a, **kw)
        return wrapper
    return decorator


def roles_required(*names):
    def decorator(f):
        @wraps(f)
        def wrapper(*a, **kw):
            if g.current_user["role_name"] not in names:
                raise Forbidden("Your role is not allowed to perform this action")
            return f(*a, **kw)
        return wrapper
    return decorator


# ------------------------------------------------------------------ farm access
def user_farm_roles():
    """{farm_id: role_id} for every farm the current user may touch."""
    if "_farm_roles" in g:
        return g._farm_roles
    uid = g.current_user["user_id"]
    result = {}
    for r in fetch_all("SELECT fu.farm_id, fu.role_id FROM farm_users fu JOIN farms f ON f.farm_id = fu.farm_id "
                       "WHERE fu.user_id = %s AND fu.status = 'ACTIVE' AND f.deleted_at IS NULL AND f.status = 'ACTIVE'", (uid,)):
        result[r["farm_id"]] = r["role_id"]
    owner_rid = role_id_by_name(OWNER)
    for r in fetch_all("SELECT farm_id FROM farms WHERE owner_user_id = %s AND deleted_at IS NULL", (uid,)):
        result[r["farm_id"]] = owner_rid                 # ownership always wins
    g._farm_roles = result
    return result


def accessible_farm_ids():
    return list(user_farm_roles().keys())


def farm_permissions(farm_id):
    rid = user_farm_roles().get(farm_id)
    return permissions_for_role(rid) if rid else set()


def farm_role_name(farm_id):
    rid = user_farm_roles().get(farm_id)
    return role_name(rid) if rid else None


def require_farm_permission(farm_id, permission):
    """Raise 403 unless the user has `permission` on this farm. Returns the user's role name on that farm."""
    farm_id = validate_uuid_arg(farm_id, "farm_id")
    rid = user_farm_roles().get(farm_id)
    if rid is None:
        raise Forbidden("You do not have access to this farm")
    if permission not in permissions_for_role(rid):
        raise Forbidden("Your role on this farm is not permitted to perform this action")
    return role_name(rid)


def farm_scope(permission):
    """Farm ids on which the user holds `permission`."""
    return [fid for fid, rid in user_farm_roles().items() if permission in permissions_for_role(rid)]


def farm_scope_sql(column, permission):
    """SQL fragment limiting rows to the user's permitted farms, e.g. ('c.farm_id IN (%s,%s)', [id1, id2])."""
    _ident(column.replace(".", "_"))
    marks, params = in_clause(farm_scope(permission))
    return f"{column} IN ({marks})", params


def requested_farm_scope(permission, arg="farm_id"):
    """Farm ids a LIST endpoint may read: the permitted farms, narrowed by an optional ?farm_id= filter.
    Asking for a farm outside the scope is an explicit 403 (not a silently empty list)."""
    allowed = farm_scope(permission)
    if not allowed and not has_system_permission(permission):
        raise Forbidden("Your role does not have access to this resource")       # e.g. an agronomist asking for inventory
    wanted = request.args.get(arg)
    if wanted:
        wanted = validate_uuid_arg(wanted, arg)
        if wanted not in allowed:
            raise Forbidden("You do not have access to this farm")
        return [wanted]
    return allowed


def resolve_farm_id(entity, entity_id, include_deleted=False):
    """Look up which farm a record belongs to (404 if it does not exist). entity: key of FARM_SCOPED_ENTITIES."""
    if entity not in FARM_SCOPED_ENTITIES:
        raise BadRequest("Unknown entity")
    table, pk, farm_col, soft = FARM_SCOPED_ENTITIES[entity]
    entity_id = validate_uuid_arg(entity_id, entity + "_id")
    sql = f"SELECT {farm_col} AS farm_id FROM {table} WHERE {pk} = %s"
    if soft and not include_deleted:
        sql += " AND deleted_at IS NULL"
    row = fetch_one(sql, (entity_id,))
    if not row:
        raise NotFound(f"{entity.replace('_', ' ').capitalize()} not found")
    return row["farm_id"]


def require_entity_permission(entity, entity_id, permission):
    """Authorise against the farm that OWNS the record. Records on farms the user cannot access return 403
    (the check happens after the existence lookup; ids are unguessable UUIDs, so this does not enable enumeration)."""
    farm_id = resolve_farm_id(entity, entity_id)
    require_farm_permission(farm_id, permission)
    return farm_id
