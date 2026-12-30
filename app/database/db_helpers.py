"""Thin, safe helpers over PyMySQL. All values are bound parameters; identifiers are validated against a strict pattern."""
import re
import uuid
from contextlib import contextmanager

from flask import g, request, current_app

from app.database.connection import get_db
from app.utils.responses import BadRequest

_IDENT = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


def new_uuid():
    return str(uuid.uuid4())


def _ident(name):
    if not isinstance(name, str) or not _IDENT.match(name):
        raise ValueError(f"Unsafe SQL identifier: {name!r}")
    return name


# ------------------------------------------------------------------ queries
def fetch_one(sql, params=None):
    with get_db().cursor() as cur:
        cur.execute(sql, params or ())
        return cur.fetchone()


def fetch_all(sql, params=None):
    with get_db().cursor() as cur:
        cur.execute(sql, params or ())
        return list(cur.fetchall())


def execute(sql, params=None):
    """Run INSERT/UPDATE/DELETE. Returns affected row count."""
    with get_db().cursor() as cur:
        cur.execute(sql, params or ())
        return cur.rowcount


def execute_many(sql, seq_params):
    with get_db().cursor() as cur:
        cur.executemany(sql, seq_params)
        return cur.rowcount


# ------------------------------------------------------------------ transactions
@contextmanager
def transaction():
    """All statements inside the block commit together or roll back together.

        with transaction():
            row = fetch_one("SELECT ... FOR UPDATE", ...)
            execute("UPDATE ...")
            execute("INSERT ...")

    Nested use joins the outer transaction (the outermost block commits/rolls back).
    """
    db = get_db()
    depth = g.get("tx_depth", 0)
    if depth > 0:
        g.tx_depth = depth + 1
        try:
            yield db
        finally:
            g.tx_depth -= 1
        return
    db.begin()
    g.tx_depth = 1
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        g.tx_depth = 0


# ------------------------------------------------------------------ simple CRUD builders
def insert_row(table, data):
    """INSERT a dict; generates a UUID for `<id_col>` if you pass it as None. Returns the dict that was inserted."""
    _ident(table)
    cols = [_ident(c) for c in data]
    sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})"
    execute(sql, [data[c] for c in cols])
    return data


def update_row(table, pk_col, pk_value, data, extra_where=None, extra_params=()):
    """UPDATE the given columns of one row. Returns affected rows (0 = nothing matched)."""
    _ident(table), _ident(pk_col)
    if not data:
        return 0
    sets = ", ".join(f"{_ident(c)} = %s" for c in data)
    sql = f"UPDATE {table} SET {sets} WHERE {pk_col} = %s"
    params = list(data.values()) + [pk_value]
    if extra_where:
        sql += f" AND ({extra_where})"
        params += list(extra_params)
    return execute(sql, params)


def soft_delete(table, pk_col, pk_value, user_id=None, has_deleted_by=True):
    """Mark a row deleted (historical records are preserved)."""
    _ident(table), _ident(pk_col)
    if has_deleted_by:
        return execute(f"UPDATE {table} SET deleted_at = NOW(), deleted_by = %s WHERE {pk_col} = %s AND deleted_at IS NULL", (user_id, pk_value))
    return execute(f"UPDATE {table} SET deleted_at = NOW() WHERE {pk_col} = %s AND deleted_at IS NULL", (pk_value,))


def db_now():
    """Current Africa/Nairobi time as a naive datetime (matches DATETIME columns written by NOW())."""
    row = fetch_one("SELECT NOW() AS n")
    return row["n"]


# ------------------------------------------------------------------ pagination / sorting
def get_pagination_args():
    cfg = current_app.config
    try:
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", cfg["DEFAULT_PAGE_SIZE"]))
    except ValueError:
        raise BadRequest("page and per_page must be integers")
    if page < 1 or per_page < 1:
        raise BadRequest("page and per_page must be positive")
    return page, min(per_page, cfg["MAX_PAGE_SIZE"])


def build_order_by(allowed, default, default_dir="asc"):
    """`allowed` maps public sort names -> SQL column expressions (whitelist). ?sort_by=name&sort_dir=desc"""
    key = request.args.get("sort_by", default)
    if key not in allowed:
        raise BadRequest(f"sort_by must be one of: {', '.join(sorted(allowed))}")
    direction = request.args.get("sort_dir", default_dir).lower()
    if direction not in ("asc", "desc"):
        raise BadRequest("sort_dir must be asc or desc")
    return f"{allowed[key]} {direction.upper()}"


def paginate(select_sql, params, allowed_sorts, default_sort, tiebreaker=None, default_dir="asc"):
    """Run a SELECT with pagination + whitelisted sorting. `select_sql` must not contain ORDER BY / LIMIT.
    Returns (items, meta) where meta is ready for the response envelope."""
    page, per_page = get_pagination_args()
    order = build_order_by(allowed_sorts, default_sort, default_dir)
    if tiebreaker:
        order += f", {tiebreaker}"
    total = fetch_one(f"SELECT COUNT(*) AS n FROM ({select_sql}) AS _count_q", params)["n"]
    items = fetch_all(f"{select_sql} ORDER BY {order} LIMIT %s OFFSET %s", list(params) + [per_page, (page - 1) * per_page])
    meta = {"page": page, "per_page": per_page, "total": total, "total_pages": (total + per_page - 1) // per_page}
    return items, meta


def in_clause(values):
    """Return ('%s,%s,%s', list) for an IN (...) list; empty list -> ('NULL', []) so it matches nothing."""
    values = list(values)
    if not values:
        return "NULL", []
    return ",".join(["%s"] * len(values)), values


def like_pattern(text):
    """Escape %, _ and \\ so user text is matched literally inside LIKE, then wrap with wildcards."""
    esc = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{esc}%"
